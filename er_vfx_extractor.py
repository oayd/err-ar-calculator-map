"""Pure-Python runtime extractor for Elden Ring bullet VFX meshes (.flver) & sprite textures (.tpf).

Reads on-demand from:
  1. ERR mod/sfx/*.ffxbnd.dcx (when present)
  2. Data0:/sfx/sfxbnd_commoneffects.ffxbnd.dcx
  3. DLC:/sfx/sfxbnd_commoneffects_dlc02.ffxbnd.dcx

Caches extracted VFX meshes & PNG/WebP data URIs locally under
%LOCALAPPDATA%\\ERR_AR_Calculator\\vfx_cache_v1 so repeat loads are instant.
Zero external DLL dependencies at runtime (aside from oo2core_*.dll via er_3d_model_extractor).
"""

from __future__ import annotations

import base64
import gzip
import io
import json
import os
import struct
import sys
import tempfile
import threading
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from PIL import Image

import er_3d_model_extractor as m3d
import game_map_extractor as gme


_VFX_LOCK = threading.Lock()
_VFX_BUNDLE_INDEX: Dict[str, Dict[str, Tuple[str, Optional[str], int, int]]] = {}
_VFX_MEM_MESHES: Dict[Tuple[str, str], Optional[Dict[str, Any]]] = {}
_VFX_MEM_TEXS: Dict[Tuple[str, str], Optional[str]] = {}
_BUNDLED_VFX_PACK: Optional[Dict[str, Any]] = None
_BUNDLED_VFX_LOADED: bool = False


def _find_bundled_vfx_pack() -> Optional[str]:
    meipass = getattr(sys, "_MEIPASS", None)
    here = os.path.dirname(os.path.abspath(__file__))
    cands = []
    if getattr(sys, "frozen", False) and meipass:
        cands.append(os.path.join(meipass, "err_vfx_pack.json.gz"))
    cands.extend([
        os.path.join(here, "err_vfx_pack.json.gz"),
        os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "err_vfx_pack.json.gz"),
    ])
    if meipass:
        cands.append(os.path.join(meipass, "err_vfx_pack.json.gz"))
    for p in cands:
        if os.path.isfile(p):
            return p
    return None


def _load_bundled_vfx_pack() -> Optional[Dict[str, Any]]:
    global _BUNDLED_VFX_PACK, _BUNDLED_VFX_LOADED
    with _VFX_LOCK:
        if _BUNDLED_VFX_LOADED:
            return _BUNDLED_VFX_PACK
        _BUNDLED_VFX_LOADED = True
        p = _find_bundled_vfx_pack()
        if not p:
            return None
        try:
            with gzip.open(p, "rt", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and (isinstance(data.get("meshes"), dict) or isinstance(data.get("textures"), dict)):
                _BUNDLED_VFX_PACK = {
                    "meshes": data.get("meshes") or {},
                    "textures": data.get("textures") or {},
                }
        except Exception:
            _BUNDLED_VFX_PACK = None
        return _BUNDLED_VFX_PACK


def _vfx_cache_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    d = os.path.join(base, "ERR_AR_Calculator", "vfx_cache_v1")
    os.makedirs(d, exist_ok=True)
    return d


def _decode_vfx_dds(dds: bytes) -> Optional[Image.Image]:
    """Decode VFX DDS (supports DXT1/3/5, BC4/BC7, BGRA8) and convert additive black-bg opaque sprites cleanly."""
    im = gme._decode_dds_rgba(dds)
    if im is None and dds[:4] == b"DDS ":
        try:
            import texture2ddecoder
            h, w = struct.unpack_from("<II", dds, 12)
            fourcc = dds[84:88]
            if fourcc == b"DX10":
                dxgi = struct.unpack_from("<I", dds, 128)[0]
                pix = dds[148:]
                if dxgi in (79, 80, 81) and hasattr(texture2ddecoder, "decode_bc4"):
                    raw = texture2ddecoder.decode_bc4(pix, w, h)
                    im = Image.frombytes("RGBA", (w, h), raw, "raw", "BGRA")
                elif dxgi in (82, 83, 84) and hasattr(texture2ddecoder, "decode_bc5"):
                    raw = texture2ddecoder.decode_bc5(pix, w, h)
                    im = Image.frombytes("RGBA", (w, h), raw, "raw", "BGRA")
            elif fourcc in (b"ATI1", b"BC4U") and hasattr(texture2ddecoder, "decode_bc4"):
                raw = texture2ddecoder.decode_bc4(dds[128:], w, h)
                im = Image.frombytes("RGBA", (w, h), raw, "raw", "BGRA")
        except Exception:
            im = None
    if im is None:
        return None
    if im.mode != "RGBA":
        im = im.convert("RGBA")
    if max(im.size) > 256:
        im.thumbnail((256, 256), Image.Resampling.LANCZOS)
    # Many VFX sprites have solid alpha=255 on a pure black background (intended for additive blend).
    # Setting alpha = max(R, G, B) when the alpha channel is completely opaque lets both additive and soft alpha work cleanly.
    a_ext = im.getextrema()[3]
    if a_ext[0] >= 250 and a_ext[1] >= 250:
        r_ch, g_ch, b_ch, _ = im.split()
        lum_a = Image.eval(im.convert("L"), lambda v: min(255, int(v * 1.15)))
        im = Image.merge("RGBA", (r_ch, g_ch, b_ch, lum_a))
    return im


def _compute_mesh_bounds(pos_b64: str) -> Tuple[List[float], List[float], float]:
    if not pos_b64:
        return [0.0, 0.0, 0.0], [1.0, 1.0, 1.0], 1.0
    raw = base64.b64decode(pos_b64)
    n = len(raw) // 12
    if n <= 0:
        return [0.0, 0.0, 0.0], [1.0, 1.0, 1.0], 1.0
    min_x = min_y = min_z = 1e9
    max_x = max_y = max_z = -1e9
    for (x, y, z) in struct.iter_unpack("<3f", raw):
        if x < min_x:
            min_x = x
        if x > max_x:
            max_x = x
        if y < min_y:
            min_y = y
        if y > max_y:
            max_y = y
        if z < min_z:
            min_z = z
        if z > max_z:
            max_z = z
    cx = (min_x + max_x) * 0.5
    cy = (min_y + max_y) * 0.5
    cz = (min_z + max_z) * 0.5
    sx = max(0.01, max_x - min_x)
    sy = max(0.01, max_y - min_y)
    sz = max(0.01, max_z - min_z)
    max_ext = max(sx, sy, sz, 0.05)
    return [round(cx, 4), round(cy, 4), round(cz, 4)], [round(sx, 4), round(sy, 4), round(sz, 4)], round(max_ext, 4)


def _iter_vfx_sources(game_dir: Optional[str], err_sfx_dir: Optional[str]) -> List[Tuple[str, Optional[str], Optional[str]]]:
    """Return ordered list of (source_id, fs_path_or_none, arch_and_vpath_tuple_key)."""
    sources: List[Tuple[str, Optional[str], Optional[str]]] = []
    if err_sfx_dir and os.path.isdir(err_sfx_dir):
        for fn in sorted(os.listdir(err_sfx_dir)):
            if fn.lower().endswith(".ffxbnd.dcx"):
                sources.append((f"err:{fn}", os.path.join(err_sfx_dir, fn), None))
    if game_dir:
        sources.append(("Data0:/sfx/sfxbnd_commoneffects.ffxbnd.dcx", None, "Data0|/sfx/sfxbnd_commoneffects.ffxbnd.dcx"))
        sources.append(("Data0:/sfx/sfxbnd_commoneffects_dlc02.ffxbnd.dcx", None, "Data0|/sfx/sfxbnd_commoneffects_dlc02.ffxbnd.dcx"))
        sources.append(("DLC:/sfx/sfxbnd_commoneffects_dlc02.ffxbnd.dcx", None, "DLC|/sfx/sfxbnd_commoneffects_dlc02.ffxbnd.dcx"))
    return sources


def _read_decompressed_ffxbnd(game_dir: Optional[str], fs_path: Optional[str], arch_vpath: Optional[str]) -> Optional[bytes]:
    raw_dcx: Optional[bytes] = None
    if fs_path and os.path.isfile(fs_path):
        with open(fs_path, "rb") as fh:
            raw_dcx = fh.read()
    elif arch_vpath and game_dir:
        arch, vpath = arch_vpath.split("|", 1)
        bhd_raw = m3d._get_decrypted_bhd(game_dir, arch)
        if bhd_raw:
            ent = gme._find_bhd_entries(bhd_raw, (vpath,)).get(vpath)
            if ent:
                bdt_path = os.path.join(game_dir, f"{arch}.bdt")
                if os.path.isfile(bdt_path):
                    with open(bdt_path, "rb") as fh:
                        raw_dcx = gme._read_bdt_entry(fh, ent)
    if not raw_dcx:
        return None
    if raw_dcx[:4] == b"DCX\x00":
        if not game_dir:
            return None
        oodle = m3d._get_oodle(game_dir)
        return gme._dcx_decompress(raw_dcx, oodle)
    return raw_dcx


def _scan_and_cache_from_bundles(
    game_dir: Optional[str],
    err_sfx_dir: Optional[str],
    need_meshes: Set[str],
    need_texs: Set[str],
    cache_dir: str,
) -> Tuple[Dict[str, Optional[Dict[str, Any]]], Dict[str, Optional[str]]]:
    meshes_out: Dict[str, Optional[Dict[str, Any]]] = {}
    texs_out: Dict[str, Optional[str]] = {}
    if not need_meshes and not need_texs:
        return meshes_out, texs_out

    rem_m = set(need_meshes)
    rem_t = set(need_texs)
    oodle = m3d._get_oodle(game_dir) if game_dir else None

    for _src_id, fs_path, arch_vp in _iter_vfx_sources(game_dir, err_sfx_dir):
        if not rem_m and not rem_t:
            break
        bnd_bytes = _read_decompressed_ffxbnd(game_dir, fs_path, arch_vp)
        if not bnd_bytes:
            continue
        try:
            entries = gme._parse_bnd4_entries(bnd_bytes)
        except Exception:
            continue

        # Map lowercase basename stem -> entry slice
        for name, d_off, _csz, usz in entries:
            bn = os.path.basename(name.replace("\\", "/")).lower()
            if "." not in bn:
                continue
            stem, ext = bn.rsplit(".", 1)
            if ext == "flver" and stem in rem_m:
                try:
                    raw = bnd_bytes[d_off : d_off + usz]
                    if raw[:4] == b"DCX\x00" and oodle is not None:
                        raw = gme._dcx_decompress(raw, oodle)
                    parsed = m3d.parse_flver2(raw, {}, quality="low")
                    if parsed and parsed.get("triCount", 0) > 0:
                        center, size, max_ext = _compute_mesh_bounds(parsed["posB64"])
                        m_obj = {
                            "stem": stem,
                            "vertCount": int(parsed["vertCount"]),
                            "triCount": int(parsed["triCount"]),
                            "idx32": bool(parsed["idx32"]),
                            "posB64": parsed["posB64"],
                            "nrmB64": parsed["nrmB64"],
                            "uvB64": parsed["uvB64"],
                            "idxB64": parsed["idxB64"],
                            "center": center,
                            "size": size,
                            "maxExt": max_ext,
                        }
                        meshes_out[stem] = m_obj
                        rem_m.discard(stem)
                        try:
                            with gzip.open(os.path.join(cache_dir, f"m_{stem}.json.gz"), "wt", encoding="utf-8") as cf:
                                json.dump(m_obj, cf, separators=(",", ":"))
                        except Exception:
                            pass
                except Exception:
                    pass
            elif ext == "tpf" and (rem_t and (stem in rem_t or any(stem in t or t in stem for t in rem_t))):
                try:
                    raw = bnd_bytes[d_off : d_off + usz]
                    if raw[:4] == b"DCX\x00" and oodle is not None:
                        raw = gme._dcx_decompress(raw, oodle)
                    tmap = gme._parse_tpf(raw)
                    for tname, dds_bytes in tmap.items():
                        t_stem = os.path.splitext(os.path.basename(tname.replace("\\", "/")))[0].lower()
                        matched = [req for req in list(rem_t) if req == t_stem or req == stem]
                        if not matched:
                            continue
                        im = _decode_vfx_dds(dds_bytes)
                        if im is None:
                            continue
                        buf = io.BytesIO()
                        im.save(buf, format="WEBP", quality=86, method=4)
                        uri = "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
                        for req in matched:
                            texs_out[req] = uri
                            rem_t.discard(req)
                            try:
                                with open(os.path.join(cache_dir, f"t_{req}.txt"), "w", encoding="utf-8") as tf:
                                    tf.write(uri)
                            except Exception:
                                pass
                except Exception:
                    pass

    # Write negative sentinels in memory cache only (avoid repeatedly scanning commoneffects on missing items during session)
    for m in rem_m:
        meshes_out[m] = None
    for t in rem_t:
        texs_out[t] = None
    return meshes_out, texs_out


def extract_vfx_pack(
    game_dir: Optional[str],
    mesh_stems: Sequence[str],
    tex_stems: Sequence[str],
    err_sfx_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Return WebGL2-ready extracted FLVER meshes & WebP sprite textures for the requested stems."""
    clean_m = sorted({os.path.splitext(str(s).strip().lower())[0] for s in (mesh_stems or []) if s})[:12]
    clean_t = sorted({os.path.splitext(str(s).strip().lower())[0] for s in (tex_stems or []) if s})[:16]
    bundled = _load_bundled_vfx_pack()
    has_files = bool(game_dir or (err_sfx_dir and os.path.isdir(err_sfx_dir)))
    if not bundled and not has_files:
        return {"ok": True, "hasGameFiles": False, "meshes": {}, "textures": {}}

    src_key = f"{game_dir or ''}|{err_sfx_dir or ''}"
    cache_dir = _vfx_cache_dir() if has_files else ""
    meshes: Dict[str, Any] = {}
    textures: Dict[str, str] = {}
    miss_m: Set[str] = set()
    miss_t: Set[str] = set()
    b_meshes = (bundled or {}).get("meshes") or {}
    b_texs = (bundled or {}).get("textures") or {}

    with _VFX_LOCK:
        for ms in clean_m:
            if ms in b_meshes and b_meshes[ms]:
                meshes[ms] = b_meshes[ms]
                continue
            if not has_files:
                continue
            mk = (src_key, ms)
            if mk in _VFX_MEM_MESHES:
                if _VFX_MEM_MESHES[mk]:
                    meshes[ms] = _VFX_MEM_MESHES[mk]
                continue
            cp = os.path.join(cache_dir, f"m_{ms}.json.gz")
            if os.path.isfile(cp):
                try:
                    with gzip.open(cp, "rt", encoding="utf-8") as cf:
                        obj = json.load(cf)
                    _VFX_MEM_MESHES[mk] = obj
                    meshes[ms] = obj
                    continue
                except Exception:
                    pass
            miss_m.add(ms)

        for ts in clean_t:
            if ts in b_texs and b_texs[ts]:
                textures[ts] = b_texs[ts]
                continue
            if not has_files:
                continue
            tk = (src_key, ts)
            if tk in _VFX_MEM_TEXS:
                if _VFX_MEM_TEXS[tk]:
                    textures[ts] = _VFX_MEM_TEXS[tk]
                continue
            tp = os.path.join(cache_dir, f"t_{ts}.txt")
            if os.path.isfile(tp):
                try:
                    with open(tp, "r", encoding="utf-8") as tf:
                        uri = tf.read().strip()
                    if uri.startswith("data:image/"):
                        _VFX_MEM_TEXS[tk] = uri
                        textures[ts] = uri
                        continue
                except Exception:
                    pass
            miss_t.add(ts)

    if has_files and (miss_m or miss_t):
        loaded_m, loaded_t = _scan_and_cache_from_bundles(game_dir, err_sfx_dir, miss_m, miss_t, cache_dir)
        with _VFX_LOCK:
            for ms, obj in loaded_m.items():
                _VFX_MEM_MESHES[(src_key, ms)] = obj
                if obj:
                    meshes[ms] = obj
            for ts, uri in loaded_t.items():
                _VFX_MEM_TEXS[(src_key, ts)] = uri
                if uri:
                    textures[ts] = uri

    return {
        "ok": True,
        "hasGameFiles": bool(bundled or has_files),
        "meshes": meshes,
        "textures": textures,
    }
