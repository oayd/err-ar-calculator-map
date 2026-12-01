"""Pure-Python Elden Ring Wwise soundbank (.bnk/.wem -> .ogg) extractor (zero external tools).

Reads on demand from the user's local Elden Ring install:
  - ELDEN RING/Game/sd/sd.bhd + sd.bdt (/enus/cs_main.bnk, /cs_smain.bnk)
  - Optional ERR mod/sd/*.bnk

Resolves Wwise Play_* events via FNV-1 32-bit HIRC traversal and reconstructs
standard Vorbis OggS streams using the bundled open-source aoTuV 603 codebooks.
"""

from __future__ import annotations

import base64
import gzip
import json
import math
import os
import struct
import sys
import threading
from typing import Any, Dict, List, Optional, Tuple

import er_3d_model_extractor as e3d
import game_map_extractor as gme


# Standard Ogg CRC-32 lookup table (polynomial 0x04c11db7, MSB-first)
def _build_ogg_crc_table() -> Tuple[int, ...]:
    table = []
    for i in range(256):
        r = i << 24
        for _ in range(8):
            if r & 0x80000000:
                r = ((r << 1) ^ 0x04C11DB7) & 0xFFFFFFFF
            else:
                r = (r << 1) & 0xFFFFFFFF
        table.append(r)
    return tuple(table)


_OGG_CRC_TABLE = _build_ogg_crc_table()
_SFX_LOCK = threading.Lock()
_CODEBOOKS_CACHE: Optional["CodebookLibrary"] = None
_BANK_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}
_OGG_CACHE: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
_BUNDLED_SFX_PACK: Optional[Dict[str, Any]] = None
_BUNDLED_SFX_LOADED: bool = False
_BUNDLED_CLIP_URI_CACHE: Dict[int, str] = {}


def _ogg_crc(buf: bytes) -> int:
    crc = 0
    tbl = _OGG_CRC_TABLE
    for b in buf:
        crc = ((crc << 8) ^ tbl[((crc >> 24) ^ b) & 0xFF]) & 0xFFFFFFFF
    return crc


def _ilog(v: int) -> int:
    return int(v).bit_length() if v > 0 else 0


def _maptype1_quantvals(entries: int, dimensions: int) -> int:
    if entries <= 0 or dimensions <= 0:
        return 0
    vals = int(math.floor(entries ** (1.0 / dimensions)))
    while (vals + 1) ** dimensions <= entries:
        vals += 1
    while vals ** dimensions > entries:
        vals -= 1
    return vals


def _fnv1_32(name: str) -> int:
    h = 2166136261
    for ch in name.lower().encode("ascii", errors="ignore"):
        h = ((h * 16777619) ^ ch) & 0xFFFFFFFF
    return h


class _BitReader:
    __slots__ = ("_buf", "_byte_pos", "_bit_pos", "total_bits_read")

    def __init__(self, buf: bytes, offset: int = 0) -> None:
        self._buf = buf
        self._byte_pos = offset
        self._bit_pos = 0
        self.total_bits_read = 0

    def read(self, nbits: int) -> int:
        val = 0
        shift = 0
        rem = nbits
        buf = self._buf
        blen = len(buf)
        while rem > 0:
            if self._byte_pos >= blen:
                raise EOFError("Unexpected end of Wwise Vorbis bitstream")
            avail = 8 - self._bit_pos
            take = rem if rem < avail else avail
            mask = (1 << take) - 1
            chunk = (buf[self._byte_pos] >> self._bit_pos) & mask
            val |= chunk << shift
            self._bit_pos += take
            if self._bit_pos >= 8:
                self._bit_pos = 0
                self._byte_pos += 1
            shift += take
            rem -= take
            self.total_bits_read += take
        return val


class _OggBitStream:
    """Packs Vorbis LSB-first bits into Ogg Vorbis pages with CRC-32."""

    def __init__(self, serial: int = 1) -> None:
        self.serial = serial
        self.seq = 0
        self.granule = 0
        self._cur_byte = 0
        self._bit_pos = 0
        self._pkt_buf = bytearray()
        self.out = bytearray()

    def write(self, val: int, nbits: int) -> None:
        rem = nbits
        v = int(val)
        while rem > 0:
            avail = 8 - self._bit_pos
            take = rem if rem < avail else avail
            mask = (1 << take) - 1
            self._cur_byte |= (v & mask) << self._bit_pos
            v >>= take
            self._bit_pos += take
            if self._bit_pos >= 8:
                self._pkt_buf.append(self._cur_byte)
                self._cur_byte = 0
                self._bit_pos = 0
            rem -= take

    def write_bytes(self, b: bytes) -> None:
        if self._bit_pos == 0:
            self._pkt_buf.extend(b)
        else:
            for ch in b:
                self.write(ch, 8)

    def flush_bits(self) -> None:
        if self._bit_pos != 0:
            self._pkt_buf.append(self._cur_byte)
            self._cur_byte = 0
            self._bit_pos = 0

    def flush_page(self, next_continued: bool = False, eos: bool = False) -> None:
        self.flush_bits()
        payload = bytes(self._pkt_buf)
        self._pkt_buf.clear()
        pos = 0
        n = len(payload)
        first_chunk = True
        while True:
            rem = n - pos
            # Max ~65025 payload bytes per Ogg page (255 * 255)
            chunk_len = rem if rem <= 255 * 254 else 255 * 254
            chunk = payload[pos : pos + chunk_len]
            pos += chunk_len
            is_last_chunk = pos >= n
            segs: List[int] = []
            cpos = 0
            while cpos < len(chunk):
                sl = min(255, len(chunk) - cpos)
                segs.append(sl)
                cpos += sl
            if (len(chunk) % 255) == 0 and (not next_continued or not is_last_chunk):
                segs.append(0)
            if not segs:
                segs.append(0)
            hdr_type = 0
            if not first_chunk:
                hdr_type |= 0x01
            if self.seq == 0:
                hdr_type |= 0x02  # BOS
            if eos and is_last_chunk:
                hdr_type |= 0x04  # EOS
            hdr = bytearray(27 + len(segs))
            struct.pack_into(
                "<4sBBqIIIB",
                hdr,
                0,
                b"OggS",
                0,
                hdr_type,
                self.granule if is_last_chunk else -1,
                self.serial,
                self.seq,
                0,
                len(segs),
            )
            for idx_s, sv in enumerate(segs):
                hdr[27 + idx_s] = sv
            page = bytes(hdr) + chunk
            crc = _ogg_crc(page)
            hdr[22:26] = struct.pack("<I", crc)
            self.out.extend(hdr)
            self.out.extend(chunk)
            self.seq += 1
            first_chunk = False
            if is_last_chunk:
                break


class CodebookLibrary:
    def __init__(self, gz_path: str) -> None:
        with gzip.open(gz_path, "rb") as fh:
            raw = fh.read()
        off_off = struct.unpack_from("<I", raw, len(raw) - 4)[0]
        count = (len(raw) - off_off) // 4
        offsets = list(struct.unpack_from(f"<{count}I", raw, off_off))
        self.books: List[bytes] = []
        for i in range(count - 1):
            self.books.append(raw[offsets[i] : offsets[i + 1]])
        if count > 0 and offsets[-1] < off_off:
            self.books.append(raw[offsets[-1] : off_off])
        self.count = len(self.books)

    def copy_inline(self, br: _BitReader, bw: _OggBitStream) -> None:
        cid = br.read(24)
        if cid != 0x564342:
            raise ValueError(f"Invalid inline codebook id {cid:#x}")
        dims = br.read(16)
        entries = br.read(24)
        bw.write(cid, 24)
        bw.write(dims, 16)
        bw.write(entries, 24)
        ordered = br.read(1)
        bw.write(ordered, 1)
        if ordered:
            bw.write(br.read(5), 5)
            cur = 0
            while cur < entries:
                bits = _ilog(entries - cur)
                num = br.read(bits)
                bw.write(num, bits)
                cur += num
        else:
            sparse = br.read(1)
            bw.write(sparse, 1)
            for _ in range(entries):
                present = br.read(1) if sparse else 1
                if sparse:
                    bw.write(present, 1)
                if present:
                    bw.write(br.read(5), 5)
        ltype = br.read(4)
        bw.write(ltype, 4)
        if ltype == 1:
            bw.write(br.read(32), 32)
            bw.write(br.read(32), 32)
            vlen = br.read(4)
            bw.write(vlen, 4)
            bw.write(br.read(1), 1)
            qv = _maptype1_quantvals(entries, dims)
            for _ in range(qv):
                bw.write(br.read(vlen + 1), vlen + 1)
        elif ltype != 0:
            raise ValueError(f"Unsupported codebook lookup type {ltype}")

    def rebuild(self, cb_idx: int, bw: _OggBitStream) -> None:
        if cb_idx < 0 or cb_idx >= self.count:
            raise ValueError(f"Invalid aoTuV codebook index {cb_idx}")
        br = _BitReader(self.books[cb_idx], 0)
        dims = br.read(4)
        entries = br.read(14)
        bw.write(0x564342, 24)
        bw.write(dims, 16)
        bw.write(entries, 24)
        ordered = br.read(1)
        bw.write(ordered, 1)
        if ordered:
            bw.write(br.read(5), 5)
            cur = 0
            while cur < entries:
                bits = _ilog(entries - cur)
                num = br.read(bits)
                bw.write(num, bits)
                cur += num
        else:
            clen_bits = br.read(3)
            sparse = br.read(1)
            if clen_bits == 0 or clen_bits > 5:
                raise ValueError(f"Invalid stripped codebook length width {clen_bits}")
            bw.write(sparse, 1)
            for _ in range(entries):
                if sparse:
                    present = br.read(1)
                    bw.write(present, 1)
                else:
                    present = 1
                if present:
                    bw.write(br.read(clen_bits), 5)
        ltype = br.read(1)
        bw.write(ltype, 4)
        if ltype == 1:
            bw.write(br.read(32), 32)
            bw.write(br.read(32), 32)
            vlen = br.read(4)
            bw.write(vlen, 4)
            bw.write(br.read(1), 1)
            qv = _maptype1_quantvals(entries, dims)
            for _ in range(qv):
                bw.write(br.read(vlen + 1), vlen + 1)


def _find_codebooks_path() -> Optional[str]:
    meipass = getattr(sys, "_MEIPASS", None)
    here = os.path.dirname(os.path.abspath(__file__))
    cands = []
    if getattr(sys, "frozen", False) and meipass:
        cands.append(os.path.join(meipass, "packed_codebooks_aoTuV_603.bin.gz"))
    cands.extend([
        os.path.join(here, "packed_codebooks_aoTuV_603.bin.gz"),
        os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "packed_codebooks_aoTuV_603.bin.gz"),
    ])
    if meipass:
        cands.append(os.path.join(meipass, "packed_codebooks_aoTuV_603.bin.gz"))
    for p in cands:
        if os.path.isfile(p):
            return p
    return None


def _get_codebooks() -> Optional[CodebookLibrary]:
    global _CODEBOOKS_CACHE
    with _SFX_LOCK:
        if _CODEBOOKS_CACHE is not None:
            return _CODEBOOKS_CACHE
        p = _find_codebooks_path()
        if not p:
            return None
        _CODEBOOKS_CACHE = CodebookLibrary(p)
        return _CODEBOOKS_CACHE


def wem_to_ogg(wem: bytes) -> Optional[bytes]:
    """Convert an Audiokinetic Wwise Vorbis .wem buffer into a playable Ogg Vorbis stream."""
    if not wem or len(wem) < 48:
        return None
    magic = wem[:4]
    if magic not in (b"RIFF", b"RIFX"):
        return None
    end_c = "<" if magic == b"RIFF" else ">"
    riff_size = struct.unpack_from(f"{end_c}I", wem, 4)[0] + 8
    if wem[8:12] != b"WAVE":
        return None

    fmt_off = fmt_sz = -1
    vorb_off = vorb_sz = -1
    data_off = data_sz = -1
    pos = 12
    limit = min(len(wem), riff_size)
    while pos + 8 <= limit:
        ctag = wem[pos : pos + 4]
        csz = struct.unpack_from(f"{end_c}I", wem, pos + 4)[0]
        boff = pos + 8
        if ctag == b"fmt ":
            fmt_off, fmt_sz = boff, csz
        elif ctag == b"vorb":
            vorb_off, vorb_sz = boff, csz
        elif ctag == b"data":
            data_off, data_sz = boff, csz
        pos = boff + csz

    if fmt_off < 0 or data_off < 0 or data_off + data_sz > len(wem):
        return None
    codec_id = struct.unpack_from(f"{end_c}H", wem, fmt_off)[0]
    if codec_id != 0xFFFF:
        return None

    channels = struct.unpack_from(f"{end_c}H", wem, fmt_off + 2)[0]
    sample_rate = struct.unpack_from(f"{end_c}I", wem, fmt_off + 4)[0]
    avg_bps = struct.unpack_from(f"{end_c}I", wem, fmt_off + 8)[0]

    if vorb_off < 0:
        if fmt_sz != 0x42:
            return None
        vorb_off = fmt_off + 0x18
        vorb_sz = -1

    no_granule = False
    mod_packets = False
    header_triad = False
    old_pkt_hdrs = False
    if vorb_sz in (-1, 0x2A):
        no_granule = True
        mod_sig = struct.unpack_from(f"{end_c}I", wem, vorb_off + 4)[0]
        mod_packets = mod_sig not in (0x4A, 0x4B, 0x69, 0x70)
        setup_pkt_off, first_audio_off = struct.unpack_from(f"{end_c}II", wem, vorb_off + 0x10)
        bs0_pow = wem[vorb_off + 0x28]
        bs1_pow = wem[vorb_off + 0x29]
    elif vorb_sz in (0x32, 0x34):
        setup_pkt_off, first_audio_off = struct.unpack_from(f"{end_c}II", wem, vorb_off + 0x18)
        bs0_pow = wem[vorb_off + 0x30]
        bs1_pow = wem[vorb_off + 0x31]
    elif vorb_sz in (0x28, 0x2C):
        header_triad = True
        old_pkt_hdrs = True
        setup_pkt_off, first_audio_off = struct.unpack_from(f"{end_c}II", wem, vorb_off + 0x18)
        bs0_pow = bs1_pow = 0
    else:
        return None

    cbl = _get_codebooks()
    if not header_triad and cbl is None:
        return None

    def read_pkt(off: int) -> Tuple[int, int, int, int]:
        if old_pkt_hdrs:
            psz, pgr = struct.unpack_from(f"{end_c}II", wem, off)
            return psz, pgr, off + 8, off + 8 + psz
        if no_granule:
            psz = struct.unpack_from(f"{end_c}H", wem, off)[0]
            return psz, 0, off + 2, off + 2 + psz
        psz, pgr = struct.unpack_from(f"{end_c}HI", wem, off)
        return psz, pgr, off + 6, off + 6 + psz

    os_ogg = _OggBitStream(serial=1)
    mode_blockflag: List[bool] = []
    mode_bits = 0

    if header_triad:
        poff = data_off + setup_pkt_off
        for _idx in range(2):
            psz, _pgr, pay_off, poff = read_pkt(poff)
            os_ogg.write_bytes(wem[pay_off : pay_off + psz])
            os_ogg.flush_page()
        psz, _pgr, pay_off, _ = read_pkt(poff)
        br = _BitReader(wem, pay_off)
        os_ogg.write(br.read(8), 8)
        for _ in range(6):
            os_ogg.write(br.read(8), 8)
        cb_cnt_m1 = br.read(8)
        os_ogg.write(cb_cnt_m1, 8)
        if cbl is None:
            cbl_tmp = _get_codebooks()
        for _ in range(cb_cnt_m1 + 1):
            CodebookLibrary.copy_inline(cbl or None, br, os_ogg)
        while br.total_bits_read < psz * 8:
            os_ogg.write(br.read(1), 1)
        os_ogg.flush_page()
    else:
        # 1. Identification header
        os_ogg.write(1, 8)
        os_ogg.write_bytes(b"vorbis")
        os_ogg.write(0, 32)
        os_ogg.write(channels, 8)
        os_ogg.write(sample_rate, 32)
        os_ogg.write(0, 32)
        os_ogg.write(avg_bps * 8, 32)
        os_ogg.write(0, 32)
        os_ogg.write(bs0_pow, 4)
        os_ogg.write(bs1_pow, 4)
        os_ogg.write(1, 1)
        os_ogg.flush_page()

        # 2. Comment header
        os_ogg.write(3, 8)
        os_ogg.write_bytes(b"vorbis")
        vendor = b"ERR_AR_Calc"
        os_ogg.write(len(vendor), 32)
        os_ogg.write_bytes(vendor)
        os_ogg.write(0, 32)
        os_ogg.write(1, 1)
        os_ogg.flush_page()

        # 3. Stripped setup header
        os_ogg.write(5, 8)
        os_ogg.write_bytes(b"vorbis")
        psz, _pgr, pay_off, _next_o = read_pkt(data_off + setup_pkt_off)
        br = _BitReader(wem, pay_off)
        cb_cnt_m1 = br.read(8)
        cb_cnt = cb_cnt_m1 + 1
        os_ogg.write(cb_cnt_m1, 8)
        for _ in range(cb_cnt):
            cb_id = br.read(10)
            cbl.rebuild(cb_id, os_ogg)

        os_ogg.write(0, 6)  # time count - 1
        os_ogg.write(0, 16)

        floor_cnt_m1 = br.read(6)
        floor_cnt = floor_cnt_m1 + 1
        os_ogg.write(floor_cnt_m1, 6)
        for _ in range(floor_cnt):
            os_ogg.write(1, 16)
            parts = br.read(5)
            os_ogg.write(parts, 5)
            p_classes = []
            max_cls = 0
            for _ in range(parts):
                pc = br.read(4)
                os_ogg.write(pc, 4)
                p_classes.append(pc)
                if pc > max_cls:
                    max_cls = pc
            cls_dims = []
            for _ in range(max_cls + 1):
                cd = br.read(3)
                os_ogg.write(cd, 3)
                cls_dims.append(cd + 1)
                sub = br.read(2)
                os_ogg.write(sub, 2)
                if sub != 0:
                    os_ogg.write(br.read(8), 8)
                for _k in range(1 << sub):
                    os_ogg.write(br.read(8), 8)
            os_ogg.write(br.read(2), 2)
            rbits = br.read(4)
            os_ogg.write(rbits, 4)
            for pc in p_classes:
                for _k in range(cls_dims[pc]):
                    os_ogg.write(br.read(rbits), rbits)

        res_cnt_m1 = br.read(6)
        res_cnt = res_cnt_m1 + 1
        os_ogg.write(res_cnt_m1, 6)
        for _ in range(res_cnt):
            rtype = br.read(2)
            os_ogg.write(rtype, 16)
            os_ogg.write(br.read(24), 24)
            os_ogg.write(br.read(24), 24)
            os_ogg.write(br.read(24), 24)
            rc_m1 = br.read(6)
            rc = rc_m1 + 1
            os_ogg.write(rc_m1, 6)
            os_ogg.write(br.read(8), 8)
            casc = []
            for _ in range(rc):
                low = br.read(3)
                os_ogg.write(low, 3)
                hf = br.read(1)
                os_ogg.write(hf, 1)
                high = br.read(5) if hf else 0
                if hf:
                    os_ogg.write(high, 5)
                casc.append(high * 8 + low)
            for cv in casc:
                for k in range(8):
                    if cv & (1 << k):
                        os_ogg.write(br.read(8), 8)

        map_cnt_m1 = br.read(6)
        map_cnt = map_cnt_m1 + 1
        os_ogg.write(map_cnt_m1, 6)
        for _ in range(map_cnt):
            os_ogg.write(0, 16)
            sub_flag = br.read(1)
            os_ogg.write(sub_flag, 1)
            submaps = 1
            if sub_flag:
                sm_m1 = br.read(4)
                os_ogg.write(sm_m1, 4)
                submaps = sm_m1 + 1
            sp_flag = br.read(1)
            os_ogg.write(sp_flag, 1)
            if sp_flag:
                cs_m1 = br.read(8)
                os_ogg.write(cs_m1, 8)
                ch_bits = _ilog(channels - 1)
                for _ in range(cs_m1 + 1):
                    os_ogg.write(br.read(ch_bits), ch_bits)
                    os_ogg.write(br.read(ch_bits), ch_bits)
            os_ogg.write(br.read(2), 2)
            if submaps > 1:
                for _ in range(channels):
                    os_ogg.write(br.read(4), 4)
            for _ in range(submaps):
                os_ogg.write(br.read(8), 8)
                os_ogg.write(br.read(8), 8)
                os_ogg.write(br.read(8), 8)

        mode_cnt_m1 = br.read(6)
        mode_cnt = mode_cnt_m1 + 1
        os_ogg.write(mode_cnt_m1, 6)
        mode_bits = _ilog(mode_cnt - 1)
        for _ in range(mode_cnt):
            bf = br.read(1)
            os_ogg.write(bf, 1)
            mode_blockflag.append(bf != 0)
            os_ogg.write(0, 16)
            os_ogg.write(0, 16)
            os_ogg.write(br.read(8), 8)
        os_ogg.write(1, 1)
        os_ogg.flush_page()

    # Audio packets
    prev_bf = False
    off = data_off + first_audio_off
    data_end = data_off + data_sz
    hdr_sz_base = 8 if old_pkt_hdrs else (2 if no_granule else 6)
    while off < data_end:
        psz, pgr, pay_off, next_off = read_pkt(off)
        if psz <= 0 or next_off > data_end:
            break
        os_ogg.granule = 1 if pgr == 0xFFFFFFFF else pgr
        if mod_packets and mode_blockflag:
            os_ogg.write(0, 1)  # audio packet
            b0 = wem[pay_off]
            mode_num = b0 & ((1 << mode_bits) - 1) if mode_bits > 0 else 0
            if mode_bits > 0:
                os_ogg.write(mode_num, mode_bits)
            rem_bits = b0 >> mode_bits
            if mode_num < len(mode_blockflag) and mode_blockflag[mode_num]:
                next_bf = False
                if next_off + hdr_sz_base < data_end:
                    n_psz, _n_gr, n_pay, _n_nxt = read_pkt(next_off)
                    if n_psz > 0 and n_pay < data_end:
                        n_mode = wem[n_pay] & ((1 << mode_bits) - 1) if mode_bits > 0 else 0
                        if n_mode < len(mode_blockflag):
                            next_bf = mode_blockflag[n_mode]
                os_ogg.write(1 if prev_bf else 0, 1)
                os_ogg.write(1 if next_bf else 0, 1)
            prev_bf = mode_num < len(mode_blockflag) and mode_blockflag[mode_num]
            os_ogg.write(rem_bits, 8 - mode_bits)
            os_ogg.write_bytes(wem[pay_off + 1 : pay_off + psz])
        else:
            os_ogg.write_bytes(wem[pay_off : pay_off + psz])
        off = next_off
        os_ogg.flush_page(False, off >= data_end)

    return bytes(os_ogg.out)


def _parse_bnk(raw: bytes) -> Optional[Dict[str, Any]]:
    if not raw or len(raw) < 16 or raw[:4] != b"BKHD":
        return None
    pos = 0
    didx: Dict[int, Tuple[int, int]] = {}
    data_base = 0
    hirc: Dict[int, Tuple[int, bytes]] = {}
    while pos + 8 <= len(raw):
        tag = raw[pos : pos + 4]
        sz = struct.unpack_from("<I", raw, pos + 4)[0]
        bs = pos + 8
        if bs + sz > len(raw):
            break
        if tag == b"DIDX":
            for i in range(0, sz - (sz % 12), 12):
                wid, woff, wsz = struct.unpack_from("<III", raw, bs + i)
                didx[wid] = (woff, wsz)
        elif tag == b"DATA":
            data_base = bs
        elif tag == b"HIRC" and sz >= 4:
            cnt = struct.unpack_from("<I", raw, bs)[0]
            p = bs + 4
            end_h = bs + sz
            for _ in range(cnt):
                if p + 9 > end_h:
                    break
                ot = raw[p]
                osz = struct.unpack_from("<I", raw, p + 1)[0]
                oid = struct.unpack_from("<I", raw, p + 5)[0]
                if p + 5 + osz > end_h:
                    break
                hirc[oid] = (ot, raw[p + 9 : p + 5 + osz])
                p += 5 + osz
        pos = bs + sz
    return {"raw": raw, "didx": didx, "data_base": data_base, "hirc": hirc}


def _find_children_block(hirc: Dict[int, Tuple[int, bytes]], oid: int, ob: bytes) -> List[int]:
    best: List[int] = []
    n_bytes = len(ob)
    for off in range(0, n_bytes - 7):
        cnt = struct.unpack_from("<I", ob, off)[0]
        if 1 <= cnt <= 128 and off + 4 + cnt * 4 <= n_bytes:
            ok = True
            cids = []
            for i in range(cnt):
                cid = struct.unpack_from("<I", ob, off + 4 + i * 4)[0]
                if cid == oid or cid not in hirc or hirc[cid][0] not in (2, 5, 6, 9):
                    ok = False
                    break
                cids.append(cid)
            if ok and len(cids) > len(best):
                best = cids
    return best


_HIT_DIALOGUE_EVENT_ID = 0x70172D1C
_SWITCH_DEF_MAT = _fnv1_32("DeffensiveMaterial")
_SWITCH_PLAYER_SHOES = _fnv1_32("PlayerShoes")
_SWITCH_GRASS = _fnv1_32("GrassHitType")
_STONE_PAVEMENT_HASH = _fnv1_32("_001_StonePavement")

_OFF_MTRL_MAP = {
    "iron": "_000_Iron",
    "wood": "_002_Wood",
    "flesh": "_003_Flesh",
    "stone": "_004_Stone",
}
_ATK_TYPE_MAP = {
    "cut": "_0_Cut",
    "pierce": "_1_Pierce",
    "blow": "_2_Hit",
}
_DEF_MTRL_MAP = {
    "flesh": "_109_Flesh",
    "chainmail": "_144_ChainMail",
    "iron": "_106_Iron",
    "leather": "_108_LeatherArmor",
}
_MISSING_WEP_SFX_FALLBACK = {
    "21": "33",  # Torch -> Hammer
    "34": "33",  # Flail -> Hammer
    "41": "23",  # Dual Catalyst -> Straight Sword
    "43": "28",  # Whip -> Curved Sword
    "48": "30",  # Small Shield -> Axe
    "49": "30",  # Medium Shield -> Axe
}


def _parse_switch_cntr_target(ob: bytes) -> List[int]:
    """Extract preferred child IDs from a Wwise SwitchCntr (ot==6) without guessing."""
    for grp_hash, pref_hash in (
        (_SWITCH_DEF_MAT, _STONE_PAVEMENT_HASH),
        (_SWITCH_PLAYER_SHOES, 0),
        (_SWITCH_GRASS, 0),
    ):
        idx = ob.find(struct.pack("<I", grp_hash))
        if idx < 0 or idx + 13 > len(ob):
            continue
        try:
            p = idx + 4
            def_sw = struct.unpack_from("<I", ob, p)[0]
            p += 5  # ulDefaultSwitch(4) + isContinuousValidation(1)
            n_ch = struct.unpack_from("<I", ob, p)[0]
            p += 4
            if n_ch > 1024 or p + 4 * n_ch + 4 > len(ob):
                continue
            p += 4 * n_ch
            n_sw = struct.unpack_from("<I", ob, p)[0]
            p += 4
            sw_map: Dict[int, List[int]] = {}
            for _ in range(min(n_sw, 2048)):
                if p + 8 > len(ob):
                    break
                sw_id, n_it = struct.unpack_from("<II", ob, p)
                p += 8
                if n_it > 1024 or p + 4 * n_it > len(ob):
                    break
                items = list(struct.unpack_from(f"<{n_it}I", ob, p))
                p += 4 * n_it
                if items:
                    sw_map[sw_id] = items
            if pref_hash and pref_hash in sw_map:
                return sw_map[pref_hash]
            if def_sw in sw_map:
                return sw_map[def_sw]
            if sw_map:
                return next(iter(sw_map.values()))
        except Exception:
            continue
    return []


def _resolve_hit_dialogue_node(
    parsed: Dict[str, Any],
    atk_type_key: str,
    off_mtrl_key: str,
    def_mtrl_key: str,
) -> Optional[int]:
    """Resolve ER's 6-argument AkDecisionTree hit sound LayerCntr inside DialogueEvent 0x70172d1c."""
    hirc = parsed["hirc"]
    if _HIT_DIALOGUE_EVENT_ID not in hirc:
        return None
    ot, ob = hirc[_HIT_DIALOGUE_EVENT_ID]
    if ot != 15 or len(ob) < 16:
        return None
    depth = struct.unpack_from("<I", ob, 1)[0]
    if depth != 6 or 10 + 5 * depth > len(ob):
        return None
    tree_sz = struct.unpack_from("<I", ob, 5 + 5 * depth)[0]
    tree_off = 10 + 5 * depth
    if tree_off + tree_sz > len(ob) or tree_sz < 12:
        return None
    tree_raw = ob[tree_off : tree_off + tree_sz]
    n_nodes = len(tree_raw) // 12

    path_hashes = [
        _fnv1_32("_00_Normal"),
        _fnv1_32(_OFF_MTRL_MAP.get(off_mtrl_key, "_000_Iron")),
        _fnv1_32("_0_Off"),
        _fnv1_32(_ATK_TYPE_MAP.get(atk_type_key, "_0_Cut")),
        _fnv1_32("_0_Small"),
        _fnv1_32(_DEF_MTRL_MAP.get(def_mtrl_key, "_109_Flesh")),
    ]

    def search(node_idx: int, level: int) -> Optional[int]:
        if node_idx < 0 or node_idx >= n_nodes:
            return None
        if level == depth:
            _key, audio_id, _w, _p = struct.unpack_from("<IIHH", tree_raw, node_idx * 12)
            return audio_id if audio_id > 0 else None
        _key, c_idx, c_cnt, _w, _p = struct.unpack_from("<IHHHH", tree_raw, node_idx * 12)
        want = path_hashes[level]
        wildcard_ci: Optional[int] = None
        end_ci = min(n_nodes, c_idx + c_cnt)
        for ci in range(c_idx, end_ci):
            ck = struct.unpack_from("<I", tree_raw, ci * 12)[0]
            if ck == want:
                res = search(ci, level + 1)
                if res is not None:
                    return res
            elif ck == 0:
                wildcard_ci = ci
        if wildcard_ci is not None:
            return search(wildcard_ci, level + 1)
        return None

    return search(0, 0)


def _parse_node_base_props(ot: int, ob: bytes) -> Optional[Tuple[int, Dict[int, float]]]:
    """Parse Wwise v134 NodeBaseParams (DirectParentID + AkPropBundle Volume/Pitch/LPF/HPF)."""
    try:
        p = 14 if ot == 2 else 0
        if p + 2 > len(ob):
            return None
        p += 1  # bIsOverrideParentFX
        n_fx = ob[p]
        p += 1
        if n_fx > 0:
            p += 1 + n_fx * 7
        if p + 10 > len(ob):
            return None
        p += 1  # bOverrideAttachmentParams
        p += 4  # OverrideBusId
        parent_id = struct.unpack_from("<I", ob, p)[0]
        p += 5  # DirectParentID(4) + byBitVector(1)
        if p >= len(ob):
            return None
        c_props = ob[p]
        p += 1
        if c_props > 40 or p + c_props * 5 > len(ob):
            return None
        pids = list(ob[p : p + c_props])
        p += c_props
        props: Dict[int, float] = {}
        for pid in pids:
            val = struct.unpack_from("<f", ob, p)[0]
            p += 4
            if math.isfinite(val):
                props[pid] = float(val)
        return parent_id, props
    except Exception:
        return None


def _get_ancestor_mix(parsed: Dict[str, Any], oid: int) -> Dict[str, float]:
    """Accumulate Wwise Volume dB (0), Pitch cents (2), LPF (3), HPF (4) up DirectParentID chain."""
    hirc = parsed["hirc"]
    vol_db = 0.0
    pitch_cents = 0.0
    lpf = 0.0
    hpf = 0.0
    cur = oid
    seen = set()
    while cur and cur in hirc and cur not in seen:
        seen.add(cur)
        ot, ob = hirc[cur]
        info = _parse_node_base_props(ot, ob)
        if not info:
            break
        parent_id, props = info
        vol_db += props.get(0, 0.0)
        pitch_cents += props.get(2, 0.0)
        lpf += props.get(3, 0.0)
        hpf += props.get(4, 0.0)
        cur = parent_id
    return {
        "gain": round(max(0.02, min(2.0, 10.0 ** (vol_db / 20.0))), 4),
        "rate": round(max(0.25, min(4.0, 2.0 ** (pitch_cents / 1200.0))), 4),
        "lpf": round(max(0.0, min(95.0, lpf)), 1),
        "hpf": round(max(0.0, min(95.0, hpf)), 1),
    }


def _collect_node_wems(parsed: Dict[str, Any], start_oid: int, max_layers: int = 4) -> List[Tuple[bytes, Dict[str, float]]]:
    """Collect playable WEM streams and exact Wwise mix metadata for a Wwise node."""
    hirc = parsed["hirc"]
    didx = parsed["didx"]
    raw = parsed["raw"]
    data_base = parsed["data_base"]
    collected: List[Tuple[int, bytes, Dict[str, float]]] = []
    seen_sids: set = set()
    active_stack: set = set()

    def read_wem(sid: int) -> Optional[bytes]:
        if sid in seen_sids or sid not in didx:
            return None
        woff, wsz = didx[sid]
        bs = data_base + woff
        if bs < 0 or bs + wsz > len(raw):
            return None
        return raw[bs : bs + wsz]

    def walk(oid: int, depth: int) -> bool:
        if len(collected) >= max_layers or depth > 8 or oid in active_stack or oid not in hirc:
            return False
        active_stack.add(oid)
        try:
            ot, ob = hirc[oid]
            if ot == 4 and ob:
                got = False
                for i in range(ob[0]):
                    if 1 + 4 * (i + 1) <= len(ob):
                        act_id = struct.unpack_from("<I", ob, 1 + 4 * i)[0]
                        if walk(act_id, depth + 1):
                            got = True
                return got
            if ot == 3 and len(ob) >= 6:
                if ob[1] != 4:  # 4 == Play action; skip Stop/Mute/Seek/SetSwitch
                    return False
                return walk(struct.unpack_from("<I", ob, 2)[0], depth + 1)
            if ot == 2 and len(ob) >= 9:
                sid = struct.unpack_from("<I", ob, 5)[0]
                wem = read_wem(sid)
                if wem:
                    seen_sids.add(sid)
                    collected.append((sid, wem, _get_ancestor_mix(parsed, oid)))
                    return True
                return False
            if ot == 9:  # LayerCntr: play all child layers simultaneously
                got = False
                for cid in _find_children_block(hirc, oid, ob):
                    if len(collected) >= max_layers:
                        break
                    if walk(cid, depth + 1):
                        got = True
                return got
            if ot == 6:  # SwitchCntr
                targets = _parse_switch_cntr_target(ob)
                for cid in targets:
                    if walk(cid, depth + 1):
                        return True
                for cid in _find_children_block(hirc, oid, ob):
                    if walk(cid, depth + 1):
                        return True
                return False
            if ot == 5:  # RanSeqCntr: pick first valid variant
                for cid in _find_children_block(hirc, oid, ob):
                    if walk(cid, depth + 1):
                        return True
                return False
            for cid in _find_children_block(hirc, oid, ob):
                if walk(cid, depth + 1):
                    return True
            return False
        finally:
            active_stack.discard(oid)

    walk(start_oid, 0)
    return [(wem, mix) for _sid, wem, mix in collected]


def _collect_event_wems(parsed: Dict[str, Any], event_name: str, max_layers: int = 4) -> List[Tuple[bytes, Dict[str, float]]]:
    hirc = parsed["hirc"]
    if event_name.startswith("Hit:"):
        parts = event_name.split(":")
        atk_t = parts[1] if len(parts) > 1 else "cut"
        off_m = parts[2] if len(parts) > 2 else "iron"
        def_m = parts[3] if len(parts) > 3 else "flesh"
        audio_id = _resolve_hit_dialogue_node(parsed, atk_t, off_m, def_m)
        if audio_id is not None:
            return _collect_node_wems(parsed, audio_id, max_layers=max_layers)
        return []

    cand_names = [event_name]
    if event_name.startswith("Play_c10") and len(event_name) == 15:
        xx = event_name[8:10]
        sub = event_name[10:15]
        mapped_xx = _MISSING_WEP_SFX_FALLBACK.get(xx)
        if mapped_xx and sub.isdigit():
            sub_i = int(sub)
            if sub in ("60900", "63000", "63100", "65000") or (60000 <= sub_i <= 60999):
                cand_names.append(f"Play_c10{mapped_xx}{sub}")
                if 60000 <= sub_i <= 60999 and sub != "60000":
                    cand_names.append(f"Play_c10{mapped_xx}60000")

    for ev_try in cand_names:
        ev_id = _fnv1_32(ev_try)
        if ev_id in hirc and hirc[ev_id][0] == 4:
            wems = _collect_node_wems(parsed, ev_id, max_layers=max_layers)
            if wems:
                return wems
    return []


def _ensure_banks(game_dir: Optional[str], err_sd_dir: Optional[str]) -> List[Dict[str, Any]]:
    key = (str(game_dir or ""), str(err_sd_dir or ""))
    with _SFX_LOCK:
        if key in _BANK_CACHE:
            return _BANK_CACHE[key]["banks"]

    banks: List[Dict[str, Any]] = []
    if err_sd_dir and os.path.isdir(err_sd_dir):
        for fn in ("cs_smain.bnk", "cs_main.bnk"):
            fp = os.path.join(err_sd_dir, fn)
            if os.path.isfile(fp):
                with open(fp, "rb") as fh:
                    parsed = _parse_bnk(fh.read())
                if parsed:
                    banks.append(parsed)

    if game_dir and os.path.isdir(game_dir):
        bhd_p = os.path.join(game_dir, "sd", "sd.bhd")
        bdt_p = os.path.join(game_dir, "sd", "sd.bdt")
        if os.path.isfile(bhd_p) and os.path.isfile(bdt_p):
            try:
                bhd_raw = gme._decrypt_bhd5(bhd_p, e3d.DLC_RSA_PEM)
                hits = gme._find_bhd_entries(bhd_raw, ["/enus/cs_main.bnk", "/cs_smain.bnk"])
                with open(bdt_p, "rb") as bdt:
                    for bpath in ("/enus/cs_main.bnk", "/cs_smain.bnk"):
                        if bpath in hits:
                            parsed = _parse_bnk(gme._read_bdt_entry(bdt, hits[bpath]))
                            if parsed:
                                banks.append(parsed)
            except Exception:
                pass

    with _SFX_LOCK:
        _BANK_CACHE[key] = {"banks": banks}
    return banks


def resolve_hit_event_name(
    atk_type: int = 0,
    atk_mtrl: int = 255,
    wep_atk_mtrl: int = 0,
    dmg_lv: int = 1,
    def_mtrl: str = "flesh",
    atk_attr: int = 0,
) -> str:
    """Return a structured Hit:* descriptor resolved against DialogueEvent 0x70172d1c."""
    eff_type = int(atk_type)
    if eff_type == 3:
        # Standard atkType (3) defers to weapon/attack physical attribute (1=Strike, 2=Pierce)
        eff_attr = int(atk_attr)
        t_key = "blow" if eff_attr == 1 else ("pierce" if eff_attr == 2 else "cut")
    else:
        t_key = "blow" if eff_type == 1 else ("pierce" if eff_type == 2 else "cut")
    eff_mtrl = atk_mtrl if 0 <= int(atk_mtrl) <= 4 else (wep_atk_mtrl if 0 <= int(wep_atk_mtrl) <= 4 else 0)
    m_key = "wood" if eff_mtrl in (1, 2) else ("flesh" if eff_mtrl == 3 else ("stone" if eff_mtrl == 4 else "iron"))
    d_key = def_mtrl if def_mtrl in _DEF_MTRL_MAP else "flesh"
    return f"Hit:{t_key}:{m_key}:{d_key}"


def _find_bundled_sfx_pack() -> Optional[str]:
    meipass = getattr(sys, "_MEIPASS", None)
    here = os.path.dirname(os.path.abspath(__file__))
    cands = []
    if getattr(sys, "frozen", False) and meipass:
        cands.append(os.path.join(meipass, "err_sfx_pack.bin"))
    cands.extend([
        os.path.join(here, "err_sfx_pack.bin"),
        os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "err_sfx_pack.bin"),
    ])
    if meipass:
        cands.append(os.path.join(meipass, "err_sfx_pack.bin"))
    for p in cands:
        if os.path.isfile(p):
            return p
    return None


def _load_bundled_sfx_pack() -> Optional[Dict[str, Any]]:
    global _BUNDLED_SFX_PACK, _BUNDLED_SFX_LOADED
    with _SFX_LOCK:
        if _BUNDLED_SFX_LOADED:
            return _BUNDLED_SFX_PACK
        _BUNDLED_SFX_LOADED = True
        p = _find_bundled_sfx_pack()
        if not p:
            return None
        try:
            with open(p, "rb") as fh:
                raw = fh.read()
            if len(raw) < 12 or raw[:8] != b"ERSFX1\x00\x00":
                return None
            hdr_len = struct.unpack_from("<I", raw, 8)[0]
            if 12 + hdr_len > len(raw):
                return None
            hdr = json.loads(gzip.decompress(raw[12 : 12 + hdr_len]).decode("utf-8"))
            if isinstance(hdr, dict) and isinstance(hdr.get("events"), dict) and isinstance(hdr.get("clips"), list):
                _BUNDLED_SFX_PACK = {
                    "clips": hdr["clips"],
                    "events": hdr["events"],
                    "blob": memoryview(raw)[12 + hdr_len :],
                }
        except Exception:
            _BUNDLED_SFX_PACK = None
        return _BUNDLED_SFX_PACK


def _get_bundled_clip_uri(bundled: Dict[str, Any], clip_idx: int) -> str:
    with _SFX_LOCK:
        cached = _BUNDLED_CLIP_URI_CACHE.get(clip_idx)
        if cached is not None:
            return cached
        off, ln = bundled["clips"][clip_idx]
        raw_ogg = bytes(bundled["blob"][int(off) : int(off) + int(ln)])
        uri = "data:audio/ogg;base64," + base64.b64encode(raw_ogg).decode("ascii")
        _BUNDLED_CLIP_URI_CACHE[clip_idx] = uri
        return uri


def extract_sfx_pack(
    game_dir: Optional[str],
    event_names: List[str],
    err_sd_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve requested Wwise event names / Hit:* keys to base64 Ogg data URI layers and Wwise mix."""
    bundled = _load_bundled_sfx_pack()
    b_events = (bundled or {}).get("events") or {}

    cache_ns = f"{game_dir or ''}|{err_sd_dir or ''}"
    out_primary: Dict[str, str] = {}
    out_layers: Dict[str, List[str]] = {}
    out_layer_meta: Dict[str, List[Dict[str, Any]]] = {}
    unresolved: List[str] = []

    for ev in event_names or []:
        ev_s = str(ev or "").strip()
        if not ev_s or ev_s in out_layers:
            continue
        ck = (cache_ns, ev_s)
        with _SFX_LOCK:
            cached = _OGG_CACHE.get(ck)
        if cached is not None:
            if cached:
                out_primary[ev_s] = cached[0]["uri"]
                out_layers[ev_s] = [item["uri"] for item in cached]
                out_layer_meta[ev_s] = [dict(item) for item in cached]
            continue

        if bundled and ev_s in b_events:
            entries: List[Dict[str, Any]] = []
            for item in b_events[ev_s]:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    cidx, mix = int(item[0]), item[1]
                    entry = dict(mix) if isinstance(mix, dict) else {}
                    entry["uri"] = _get_bundled_clip_uri(bundled, cidx)
                    entries.append(entry)
            with _SFX_LOCK:
                _OGG_CACHE[ck] = entries
            if entries:
                out_primary[ev_s] = entries[0]["uri"]
                out_layers[ev_s] = [item["uri"] for item in entries]
                out_layer_meta[ev_s] = [dict(item) for item in entries]
            continue

        unresolved.append(ev_s)

    banks = _ensure_banks(game_dir, err_sd_dir) if unresolved else None
    if banks:
        for ev_s in unresolved:
            if ev_s in out_layers:
                continue
            ck = (cache_ns, ev_s)
            entries = []
            for parsed in banks:
                wem_items = _collect_event_wems(parsed, ev_s, max_layers=4)
                if wem_items:
                    for wem, mix in wem_items:
                        try:
                            ogg = wem_to_ogg(wem)
                            if ogg and ogg[:4] == b"OggS":
                                entry = dict(mix)
                                entry["uri"] = "data:audio/ogg;base64," + base64.b64encode(ogg).decode("ascii")
                                entries.append(entry)
                        except Exception:
                            continue
                    if entries:
                        break
            with _SFX_LOCK:
                _OGG_CACHE[ck] = entries
            if entries:
                out_primary[ev_s] = entries[0]["uri"]
                out_layers[ev_s] = [item["uri"] for item in entries]
                out_layer_meta[ev_s] = [dict(item) for item in entries]

    return {
        "ok": True,
        "hasGameFiles": bool(bundled or banks),
        "sounds": out_primary,
        "layers": out_layers,
        "layerMeta": out_layer_meta,
    }
