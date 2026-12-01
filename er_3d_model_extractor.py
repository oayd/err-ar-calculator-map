"""Pure-Python Elden Ring 3D FLVER2 mesh loader (zero external DLLs at runtime).

Reads local ELDEN RING / ERR / DLC partsbnd archives on demand:
  1. ERR mod/parts/<name> (if present)
  2. ELDEN RING/Game/Data0.bhd + Data0.bdt
  3. ELDEN RING/Game/DLC.bhd + DLC.bdt

Extracts geometry-only FLVER2 meshes (LOD2 low-poly by default, or LOD0 high-quality),
remaps vertex bone weights onto Skeleton.hkx bone indices, and returns compact
base64-encoded typed arrays for WebGL2 rendering.
"""

from __future__ import annotations

import base64
import io
import math
import os
import re
import struct
import threading
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from PIL import Image

import game_map_extractor as gme


# Standard RSA public key used by Elden Ring DLC.bhd (same family as DATA0_RSA_PEM).
DLC_RSA_PEM = """-----BEGIN RSA PUBLIC KEY-----
MIIBCwKCAQEAmYJ/5GJU4boJSvZ81BFOHYTGdBWPHnWYly3yWo01BYjGRnz8NTkz
DHUxsbjIgtG5XqsQfZstZILQ97hgSI5AaAoCGrT8sn0PeXg2i0mKwL21gRjRUdvP
Dp1Y+7hgrGwuTkjycqqsQ/qILm4NvJHvGRd7xLOJ9rs2zwYhceRVrq9XU2AXbdY4
pdCQ3+HuoaFiJ0dW0ly5qdEXjbSv2QEYe36nWCtsd6hEY9LjbBX8D1fK3D2c6C0g
NdHJGH2iEONUN6DMK9t0v2JBnwCOZQ7W+Gt7SpNNrkx8xKEM8gH9na10g9ne11Mi
O1FnLm8i4zOxVdPHQBKICkKcGS1o3C2dfwIEXw/f3w==
-----END RSA PUBLIC KEY-----"""

# Material #NN# segment masks in naked character base body fc_m_0000_l / fc_f_0000_l:
# Head/neck = #03#..#05#, Torso+upper arms+pelvis = #06#..#10#, #12#,
# Hands/forearms = #11#, #13#, Lower legs/feet = #14#..#16#.
NAKED_SLOT_TAGS: Dict[int, Set[str]] = {
    0: {"03", "04", "05"},
    1: {"06", "07", "08", "09", "10", "12"},
    2: {"11", "13"},
    3: {"14", "15", "16"},
}
_MAT_TAG_RE = re.compile(r"#(\d+)#")
_HAIR_SKIP_RE = re.compile(r"hairy", re.IGNORECASE)

_ARCHIVE_LOCK = threading.Lock()
_BHD_CACHE: Dict[Tuple[str, str], bytes] = {}
_PART_CACHE: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = {}
_MATBIN_INDEX_CACHE: Dict[str, Dict[str, Tuple[bytes, int, int]]] = {}
_MATBIN_DETAIL_CACHE: Dict[Tuple[str, str], Optional[Dict[str, Any]]] = {}
_COMMON_BODY_TPF_CACHE: Dict[str, Dict[str, bytes]] = {}
_DETAIL_URL_CACHE: Dict[Tuple[str, str, bool, str], str] = {}
_ERR_PARTS_CACHE: Dict[Tuple[str, str, str], Optional[str]] = {}


def _has_err_weapon_parts(parts_dir: str) -> bool:
    if not parts_dir or not os.path.isdir(parts_dir):
        return False
    try:
        for fn in os.listdir(parts_dir):
            fl = fn.lower()
            if fl.startswith("wp_") and fl.endswith(".partsbnd.dcx"):
                return True
    except Exception:
        return False
    return False


def detect_err_parts_dir(
    game_dir: Optional[str],
    reg_path: Optional[str] = None,
    mod_dir: Optional[str] = None,
) -> Optional[str]:
    """Locate local Elden Ring Reforged mod/parts folder containing custom weapon/armor partsbnd files."""
    ck = (str(game_dir or ""), str(reg_path or ""), str(mod_dir or ""))
    with _ARCHIVE_LOCK:
        if ck in _ERR_PARTS_CACHE:
            return _ERR_PARTS_CACHE[ck]

    found: Optional[str] = None
    direct_cands: List[str] = []
    if reg_path and os.path.isfile(reg_path):
        direct_cands.append(os.path.join(os.path.dirname(reg_path), "parts"))
    if mod_dir:
        direct_cands.append(os.path.join(mod_dir, "parts"))
        direct_cands.append(os.path.join(mod_dir, "mod", "parts"))
    if game_dir:
        direct_cands.append(os.path.join(game_dir, "ERR", "mod", "parts"))
        direct_cands.append(os.path.join(game_dir, "mod", "parts"))
        direct_cands.append(os.path.join(os.path.dirname(game_dir), "ERR", "mod", "parts"))

    for cand in direct_cands:
        if _has_err_weapon_parts(cand):
            found = cand
            break

    if found is None:
        search_roots: List[str] = []
        for drv in ("C:", "D:", "E:", "F:"):
            for sub in ("Elden Ring Modded", "EldenRingReforged", "ERR", "Games", "Mods"):
                p = os.path.join(drv + os.sep, sub)
                if os.path.isdir(p):
                    search_roots.append(p)
        user_prof = os.environ.get("USERPROFILE", "")
        if user_prof:
            for sub in ("Desktop", "Downloads", "Documents"):
                p = os.path.join(user_prof, sub)
                if os.path.isdir(p):
                    search_roots.append(p)
        if game_dir and os.path.isdir(game_dir):
            search_roots.append(game_dir)

        best_cands: List[Tuple[int, str]] = []
        kw_allow = ("elden", "reforged", "err", "mod", "convergence", "parts")
        for root in search_roots:
            base_depth = root.rstrip("\\/").count(os.sep)
            try:
                for dp, dirnames, _fns in os.walk(root):
                    depth = dp.rstrip("\\/").count(os.sep) - base_depth
                    bn = os.path.basename(dp).lower()
                    if bn == "parts" and _has_err_weapon_parts(dp):
                        pl = dp.lower()
                        score = (10 if "err" in pl or "reforged" in pl else 0) + (5 if "\\mod\\parts" in pl else 0)
                        best_cands.append((score, dp))
                        dirnames[:] = []
                        continue
                    if depth >= 7:
                        dirnames[:] = []
                        continue
                    kept = []
                    for d in dirnames:
                        dl = d.lower()
                        if any(k in dl for k in kw_allow) or (len(dl) <= 3 and dl.isdigit()):
                            kept.append(d)
                    dirnames[:] = kept
            except Exception:
                continue
        if best_cands:
            best_cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
            found = best_cands[0][1]

    with _ARCHIVE_LOCK:
        _ERR_PARTS_CACHE[ck] = found
    return found


def _stem_lower(path_str: str) -> str:
    bn = path_str.replace("\\", "/").rsplit("/", 1)[-1]
    return bn.rsplit(".", 1)[0].lower()


def _parse_hide_mask(val: Any) -> int:
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return 0
        try:
            return int(s, 16)
        except ValueError:
            try:
                return int(s)
            except ValueError:
                return 0
    return 0


def _get_common_body_tpf(game_dir: Optional[str]) -> Dict[str, bytes]:
    if not game_dir:
        return {}
    gk = os.path.normcase(os.path.abspath(game_dir))
    with _ARCHIVE_LOCK:
        cached = _COMMON_BODY_TPF_CACHE.get(gk)
    if cached is not None:
        return cached
    texs_lc: Dict[str, bytes] = {}
    try:
        bhd_raw = _get_decrypted_bhd(game_dir, "Data0")
        if bhd_raw:
            vp = "/parts/common_body.tpf.dcx"
            entries = gme._find_bhd_entries(bhd_raw, (vp,))
            ent = entries.get(vp)
            if ent:
                with open(os.path.join(game_dir, "Data0.bdt"), "rb") as fh:
                    raw_dcx = gme._read_bdt_entry(fh, ent)
                tpf_raw = gme._dcx_decompress(raw_dcx, _get_oodle(game_dir)) if raw_dcx[:4] == b"DCX\x00" else raw_dcx
                parsed = gme._parse_tpf(tpf_raw) or {}
                texs_lc = {k.lower(): v for k, v in parsed.items()}
    except Exception:
        texs_lc = {}
    with _ARCHIVE_LOCK:
        _COMMON_BODY_TPF_CACHE[gk] = texs_lc
    return texs_lc


def _get_common_body_tex_url(game_dir: Optional[str], tex_stem: str, is_normal: bool, quality: str) -> str:
    if not game_dir or not tex_stem:
        return ""
    gk = os.path.normcase(os.path.abspath(game_dir))
    ck = (gk, tex_stem.lower(), bool(is_normal), "high" if quality == "high" else "low")
    with _ARCHIVE_LOCK:
        cached = _DETAIL_URL_CACHE.get(ck)
    if cached is not None:
        return cached
    texs_lc = _get_common_body_tpf(game_dir)
    dds = texs_lc.get(tex_stem.lower())
    url = ""
    if dds:
        try:
            im = gme._decode_dds_rgba(dds)
            if im is not None:
                if is_normal:
                    im = im.convert("RGB")
                if quality != "high" and max(im.size) > 256:
                    im.thumbnail((256, 256), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                if is_normal:
                    im.save(buf, format="JPEG", quality=90 if quality == "high" else 82, subsampling=0)
                    url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
                else:
                    im.save(buf, format="WEBP", quality=90 if quality == "high" else 80, method=4)
                    url = "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        except Exception:
            url = ""
    with _ARCHIVE_LOCK:
        _DETAIL_URL_CACHE[ck] = url
    return url


def _get_matbin_index(game_dir: Optional[str]) -> Dict[str, Tuple[bytes, int, int]]:
    if not game_dir:
        return {}
    gk = os.path.normcase(os.path.abspath(game_dir))
    with _ARCHIVE_LOCK:
        cached = _MATBIN_INDEX_CACHE.get(gk)
    if cached is not None:
        return cached
    idx: Dict[str, Tuple[bytes, int, int]] = {}
    try:
        bhd_raw = _get_decrypted_bhd(game_dir, "Data0")
        if bhd_raw:
            cands = ("/material/allmaterial.matbinbnd.dcx", "/material/allmaterial_dlc01.matbinbnd.dcx")
            found = gme._find_bhd_entries(bhd_raw, cands)
            oodle = _get_oodle(game_dir) if found else None
            bdt_path = os.path.join(game_dir, "Data0.bdt")
            if found:
                with open(bdt_path, "rb") as fh:
                    for vp in cands:
                        ent = found.get(vp)
                        if not ent:
                            continue
                        raw_dcx = gme._read_bdt_entry(fh, ent)
                        mbnd = gme._dcx_decompress(raw_dcx, oodle) if raw_dcx[:4] == b"DCX\x00" else raw_dcx
                        for ename, d_off, _csz, usz in gme._parse_bnd4_entries(mbnd):
                            bn = ename.replace("\\", "/").rsplit("/", 1)[-1].lower()
                            if bn.startswith("p[") and bn.endswith(".matbin"):
                                idx[bn[:-7]] = (mbnd, d_off, usz)
    except Exception:
        idx = {}
    with _ARCHIVE_LOCK:
        _MATBIN_INDEX_CACHE[gk] = idx
    return idx


def _parse_matbin_detail(raw: bytes, common_texs: Dict[str, bytes]) -> Optional[Dict[str, Any]]:
    if len(raw) < 0x38 or raw[:4] != b"MAB\x00":
        return None
    sh_off, _src_off = struct.unpack_from("<qq", raw, 8)
    _key, p_cnt, s_cnt = struct.unpack_from("<Iii", raw, 24)
    shader = gme._read_cstr(raw, sh_off, True)
    if "detailblend" not in shader.lower():
        return None

    pos = 0x38
    sx, sy = 1.0, 1.0
    mult = 2.0
    for _ in range(p_cnt):
        if pos + 0x28 > len(raw):
            break
        name_off, val_off, _key_p, ptype = struct.unpack_from("<qqII", raw, pos)
        nm = gme._read_cstr(raw, name_off, True)
        if nm == "group_2_CommonUV-UVParam" and ptype == 9 and 0 <= val_off <= len(raw) - 8:
            fx, fy = struct.unpack_from("<2f", raw, val_off)
            if fx > 0.0 and fy > 0.0:
                sx, sy = float(fx), float(fy)
        elif nm.endswith("_color_0") and ptype == 12 and 0 <= val_off <= len(raw) - 20:
            cvals = struct.unpack_from("<5f", raw, val_off)
            mult = max(1.0, min(2.6, float(cvals[4])))
        pos += 0x28

    detail_alb = ""
    detail_nrm = ""
    for _ in range(s_cnt):
        if pos + 0x30 > len(raw):
            break
        type_off, path_off, _key_s, _u1, _u2 = struct.unpack_from("<qqIff", raw, pos)
        tn = gme._read_cstr(raw, type_off, True)
        if tn.endswith("Texture2D_1_AlbedoMap") and not detail_alb:
            tp = gme._read_cstr(raw, path_off, True)
            st = _stem_lower(tp) if tp else ""
            if st and st in common_texs:
                detail_alb = st
        elif tn.endswith("Texture2D_6_NormalMap") and not detail_nrm:
            tp = gme._read_cstr(raw, path_off, True)
            st = _stem_lower(tp) if tp else ""
            if st and st in common_texs:
                detail_nrm = st
        pos += 0x30

    if not detail_alb and not detail_nrm:
        return None
    return {
        "alb": detail_alb,
        "nrm": detail_nrm,
        "scale": [round(sx, 2), round(sy, 2)],
        "mult": round(mult, 3),
    }


def _get_matbin_detail(game_dir: Optional[str], mtd_stem: str) -> Optional[Dict[str, Any]]:
    if not game_dir or not mtd_stem:
        return None
    gk = os.path.normcase(os.path.abspath(game_dir))
    sk = mtd_stem.lower()
    ck = (gk, sk)
    with _ARCHIVE_LOCK:
        if ck in _MATBIN_DETAIL_CACHE:
            return _MATBIN_DETAIL_CACHE[ck]
    idx = _get_matbin_index(game_dir)
    ent = idx.get(sk)
    res: Optional[Dict[str, Any]] = None
    if ent is not None:
        mbnd, d_off, usz = ent
        common_texs = _get_common_body_tpf(game_dir)
        res = _parse_matbin_detail(mbnd[d_off : d_off + usz], common_texs)
    with _ARCHIVE_LOCK:
        _MATBIN_DETAIL_CACHE[ck] = res
    return res


def _get_oodle(game_dir: str):
    return gme._load_oodle(game_dir)


def _get_decrypted_bhd(game_dir: str, name: str) -> Optional[bytes]:
    cache_key = (os.path.normcase(os.path.abspath(game_dir)), name)
    with _ARCHIVE_LOCK:
        cached = _BHD_CACHE.get(cache_key)
    if cached is not None:
        return cached
    bhd_path = os.path.join(game_dir, f"{name}.bhd")
    bdt_path = os.path.join(game_dir, f"{name}.bdt")
    if not (os.path.isfile(bhd_path) and os.path.isfile(bdt_path)):
        return None
    pem = gme.DATA0_RSA_PEM if name == "Data0" else DLC_RSA_PEM
    raw = gme._decrypt_bhd5(bhd_path, pem)
    with _ARCHIVE_LOCK:
        _BHD_CACHE[cache_key] = raw
    return raw


def _read_partsbnd_bytes(game_dir: Optional[str], err_parts_dir: Optional[str], vpath: str) -> Optional[bytes]:
    """Resolve a /parts/<file>.partsbnd.dcx from ERR mod/parts, Data0, or DLC."""
    bn = os.path.basename(vpath)
    raw_dcx: Optional[bytes] = None
    if err_parts_dir:
        local_p = os.path.join(err_parts_dir, bn)
        if os.path.isfile(local_p):
            with open(local_p, "rb") as fh:
                raw_dcx = fh.read()
    if raw_dcx is None and game_dir:
        for arch in ("Data0", "DLC"):
            bhd_raw = _get_decrypted_bhd(game_dir, arch)
            if not bhd_raw:
                continue
            entries = gme._find_bhd_entries(bhd_raw, (vpath,))
            ent = entries.get(vpath)
            if ent:
                bdt_path = os.path.join(game_dir, f"{arch}.bdt")
                with open(bdt_path, "rb") as fh:
                    raw_dcx = gme._read_bdt_entry(fh, ent)
                break
    if raw_dcx is None:
        return None
    if raw_dcx[:4] == b"DCX\x00":
        if not game_dir:
            return None
        oodle = _get_oodle(game_dir)
        return gme._dcx_decompress(raw_dcx, oodle)
    return raw_dcx


def _extract_first_flver_from_bnd4(bnd_bytes: bytes) -> Optional[bytes]:
    entries = gme._parse_bnd4_entries(bnd_bytes)
    for name, d_off, _csz, usz in entries:
        if name.lower().endswith(".flver"):
            return bnd_bytes[d_off : d_off + usz]
    return None


def _extract_all_pbr_groups_from_bnd4(
    bnd_bytes: bytes,
    part_stem: str,
    quality: str,
    default_metal: int = 0,
) -> List[Dict[str, Any]]:
    """Extract albedo (WebP), normal+gloss (4:4:4 RGB JPEG), and optional metallic (L PNG) groups."""
    groups: List[Dict[str, Any]] = []
    try:
        entries = gme._parse_bnd4_entries(bnd_bytes)
        tpf_bytes = None
        for name, d_off, _csz, usz in entries:
            if name.lower().endswith(".tpf"):
                tpf_bytes = bnd_bytes[d_off : d_off + usz]
                break
        if not tpf_bytes:
            return groups
        texs = gme._parse_tpf(tpf_bytes)
        if not texs:
            return groups

        texs_lc = {k.lower(): (k, raw_dds) for k, raw_dds in texs.items()}
        stem = part_stem.lower()
        base_stem = stem[:-2] if stem.endswith("_l") else stem

        # 1. Collect all albedo (_a / _a_l) candidates
        candidates = []
        for k, raw_dds in texs.items():
            kl = k.lower()
            if any(kl.endswith(s) for s in ("_n", "_n_l", "_m", "_m_l", "_r", "_r_l", "_em", "_em_l", "_snp")):
                continue
            score = 0
            if kl == f"{base_stem}_a" or kl == f"{base_stem}_a_l":
                score = 100
            elif kl.endswith("_a") or kl.endswith("_a_l"):
                score = 80
            elif "_a_" in kl or "_albedo" in kl:
                score = 60
            if score > 0:
                candidates.append((score, len(raw_dds), k, raw_dds))
        if not candidates:
            for k, raw_dds in texs.items():
                kl = k.lower()
                if not (kl.endswith("_n") or kl.endswith("_n_l") or kl.endswith("_m") or kl.endswith("_m_l")):
                    candidates.append((10, len(raw_dds), k, raw_dds))
        if not candidates:
            return groups

        candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
        seen_roots: Set[str] = set()
        for _sc, _sz, k, dds in candidates:
            ak = k.lower()
            root = ak[:-4] if ak.endswith("_a_l") else (ak[:-2] if ak.endswith("_a") else ak)
            if root in seen_roots:
                continue
            seen_roots.add(root)
            alb_im = gme._decode_dds_rgba(dds)
            if alb_im is None:
                continue

            if quality != "high" and max(alb_im.size) > 512:
                alb_im.thumbnail((512, 512), Image.Resampling.LANCZOS)
            max_tex_px = max(alb_im.size)
            abuf = io.BytesIO()
            alb_im.save(abuf, format="WEBP", quality=94 if quality == "high" else 82, method=4)
            tex_url = "data:image/webp;base64," + base64.b64encode(abuf.getvalue()).decode("ascii")

            # 2. Match normal+gloss map (_n) -> crisp 4:4:4 RGB JPEG (no alpha channel!)
            n_dds = None
            for cand in (f"{root}_n", f"{root}_n_l", f"{base_stem}_n", f"{base_stem}_n_l"):
                if cand in texs_lc:
                    n_dds = texs_lc[cand][1]
                    break
            if n_dds is None:
                for kl, (_k, raw_dds) in texs_lc.items():
                    if kl.endswith("_n") or kl.endswith("_n_l"):
                        n_dds = raw_dds
                        break

            nm_url = ""
            if n_dds is not None:
                nim = gme._decode_dds_rgba(n_dds)
                if nim is not None:
                    nim_rgb = nim.convert("RGB")
                    if quality != "high" and max(nim_rgb.size) > 512:
                        nim_rgb.thumbnail((512, 512), Image.Resampling.LANCZOS)
                    nbuf = io.BytesIO()
                    nim_rgb.save(
                        nbuf,
                        format="JPEG",
                        quality=92 if quality == "high" else 84,
                        subsampling=0,
                    )
                    nm_url = "data:image/jpeg;base64," + base64.b64encode(nbuf.getvalue()).decode("ascii")

            # 3. Match metallic map (_m) -> compact grayscale PNG ("L")
            m_dds = None
            for cand in (f"{root}_m", f"{root}_m_l", f"{base_stem}_m", f"{base_stem}_m_l"):
                if cand in texs_lc:
                    m_dds = texs_lc[cand][1]
                    break
            if m_dds is None:
                for kl, (_k, raw_dds) in texs_lc.items():
                    if kl.endswith("_m") or kl.endswith("_m_l"):
                        m_dds = raw_dds
                        break

            metal_url = ""
            if m_dds is not None:
                mim = gme._decode_dds_rgba(m_dds)
                if mim is not None:
                    ml = mim.getchannel(0)
                    if quality != "high" and max(ml.size) > 512:
                        ml.thumbnail((512, 512), Image.Resampling.LANCZOS)
                    mbuf = io.BytesIO()
                    ml.save(mbuf, format="PNG", compress_level=6)
                    metal_url = "data:image/png;base64," + base64.b64encode(mbuf.getvalue()).decode("ascii")

            token = root[len(base_stem) + 1 :] if root.startswith(base_stem + "_") else ""
            groups.append({
                "root": root,
                "token": token,
                "texDataUrl": tex_url,
                "nmDataUrl": nm_url,
                "metalDataUrl": metal_url,
                "texPx": max_tex_px,
            })
    except Exception:
        pass
    return groups


def _extract_pbr_textures_from_bnd4(
    bnd_bytes: bytes,
    part_stem: str,
    quality: str,
    default_metal: int = 0,
) -> Tuple[str, str, str, int]:
    """Return primary (texDataUrl, nmDataUrl, metalDataUrl, maxTexPx)."""
    groups = _extract_all_pbr_groups_from_bnd4(bnd_bytes, part_stem, quality, default_metal=default_metal)
    if not groups:
        return "", "", "", 0
    g0 = groups[0]
    return g0["texDataUrl"], g0["nmDataUrl"], g0["metalDataUrl"], int(g0.get("texPx", 0))


def _pick_lod_facesets(face_sets: List[dict], quality: str) -> Tuple[List[dict], str]:
    """Select visible (non-shadow) FaceSets for 'low' (LOD2 -> LOD1 -> LOD0) or 'high' (LOD0)."""
    # Flags bit 31 (0x80000000) indicates shadow-only FaceSet; bits 24..25 encode LOD level.
    visible = [fs for fs in face_sets if (fs["flags"] & 0x80000000) == 0 and fs["indexCount"] > 0]
    if not visible:
        return [], "none"
    by_lod: Dict[int, List[dict]] = {}
    for fs in visible:
        lod = (fs["flags"] >> 24) & 0x7F
        by_lod.setdefault(lod, []).append(fs)
    order = (2, 1, 0) if quality == "low" else (0, 1, 2)
    for lod in order:
        if lod in by_lod:
            return by_lod[lod], f"LOD{lod}"
    # Fallback to lowest LOD key present
    k = min(by_lod) if quality != "low" else max(by_lod)
    return by_lod[k], f"LOD{k}"


def _triangulate_faceset(
    raw: bytes,
    data_offset: int,
    fs: dict,
) -> List[int]:
    cnt = fs["indexCount"]
    off = data_offset + fs["indexOffset"]
    isz = fs["indexSize"]
    if cnt <= 0 or off < 0 or off >= len(raw):
        return []
    if isz not in (16, 32):
        isz = 32 if fs.get("indexLength", 0) >= cnt * 4 else 16
    if isz == 32:
        fmt = f"<{cnt}I"
        restart = 0xFFFFFFFF
    else:
        fmt = f"<{cnt}H"
        restart = 0xFFFF
    need = cnt * (4 if isz == 32 else 2)
    if off + need > len(raw):
        return []
    indices = struct.unpack_from(fmt, raw, off)
    tris: List[int] = []
    if not fs["triangleStrip"]:
        for i in range(0, len(indices) - 2, 3):
            a, b, c = indices[i], indices[i + 1], indices[i + 2]
            if a != restart and b != restart and c != restart and a != b and b != c and a != c:
                tris.extend((a, b, c))
        return tris

    # Triangle strip with primitive restart + alternating winding
    flip = False
    i = 0
    n = len(indices)
    while i + 2 < n:
        a, b, c = indices[i], indices[i + 1], indices[i + 2]
        if a == restart or b == restart or c == restart:
            flip = False
            i += 1
            continue
        if a != b and b != c and a != c:
            if flip:
                tris.extend((a, c, b))
            else:
                tris.extend((a, b, c))
        flip = not flip
        i += 1
    return tris


def _remap_node_to_skel(
    node_idx: int,
    nodes: List[Tuple[str, int]],
    skel_bone_map: Dict[str, int],
    cache: Dict[int, int],
) -> int:
    if node_idx in cache:
        return cache[node_idx]
    cur = node_idx
    seen: Set[int] = set()
    res = 0
    while 0 <= cur < len(nodes) and cur not in seen:
        seen.add(cur)
        nm, parent = nodes[cur]
        if nm in skel_bone_map:
            res = skel_bone_map[nm]
            break
        cur = parent
    cache[node_idx] = res
    return res


def _list_flver2_mesh_mat_info(raw: bytes) -> List[Tuple[str, str]]:
    """Read per-mesh (material_name, mtd_stem_lower) from a FLVER2 binary."""
    if len(raw) < 0x80 or raw[:6] != b"FLVER\x00":
        return []
    _data_off, _dsz, dmy_cnt, mat_cnt, node_cnt, mesh_cnt, _vb = struct.unpack_from("<7I", raw, 0x0C)
    unicode_flag = raw[0x49] != 0
    pos = 0x80 + dmy_cnt * 64
    mat_info: List[Tuple[str, str]] = []
    for _ in range(mat_cnt):
        name_off, mtd_off = struct.unpack_from("<2i", raw, pos)
        mat_name = gme._read_cstr(raw, name_off, unicode_flag)
        mtd_path = gme._read_cstr(raw, mtd_off, unicode_flag)
        mat_info.append((mat_name, _stem_lower(mtd_path) if mtd_path else ""))
        pos += 32
    pos += node_cnt * 128
    out: List[Tuple[str, str]] = []
    for _ in range(mesh_cnt):
        mat_idx = struct.unpack_from("<i", raw, pos + 4)[0]
        out.append(mat_info[mat_idx] if 0 <= mat_idx < len(mat_info) else ("", ""))
        pos += 48
    return out


def _list_flver2_mesh_mats(raw: bytes) -> List[str]:
    """Quickly read per-mesh material names from a FLVER2 binary for multi-albedo splitting."""
    return [mn for mn, _mtd in _list_flver2_mesh_mat_info(raw)]


_IDENT_MAT4: List[List[float]] = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]


def _mat4_mul(a: List[List[float]], b: List[List[float]]) -> List[List[float]]:
    return [
        [sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)]
        for i in range(4)
    ]


def _flver_node_local_mat(
    tx: float, ty: float, tz: float,
    rx: float, ry: float, rz: float,
    sx: float, sy: float, sz: float,
) -> List[List[float]]:
    """Compute column-vector 4x4 local transform T * Ry * Rz * Rx * S for a FLVER2 node."""
    if (
        abs(tx) < 1e-6 and abs(ty) < 1e-6 and abs(tz) < 1e-6 and
        abs(rx) < 1e-6 and abs(ry) < 1e-6 and abs(rz) < 1e-6 and
        abs(sx - 1.0) < 1e-6 and abs(sy - 1.0) < 1e-6 and abs(sz - 1.0) < 1e-6
    ):
        return _IDENT_MAT4
    cx, sx_ = math.cos(rx), math.sin(rx)
    cy, sy_ = math.cos(ry), math.sin(ry)
    cz, sz_ = math.cos(rz), math.sin(rz)
    m_rx = [[1.0, 0.0, 0.0, 0.0], [0.0, cx, -sx_, 0.0], [0.0, sx_, cx, 0.0], [0.0, 0.0, 0.0, 1.0]]
    m_ry = [[cy, 0.0, sy_, 0.0], [0.0, 1.0, 0.0, 0.0], [-sy_, 0.0, cy, 0.0], [0.0, 0.0, 0.0, 1.0]]
    m_rz = [[cz, -sz_, 0.0, 0.0], [sz_, cz, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    r = _mat4_mul(m_ry, _mat4_mul(m_rz, m_rx))
    return [
        [r[0][0] * sx, r[0][1] * sy, r[0][2] * sz, tx],
        [r[1][0] * sx, r[1][1] * sy, r[1][2] * sz, ty],
        [r[2][0] * sx, r[2][1] * sy, r[2][2] * sz, tz],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _is_identity_mat4(m: List[List[float]]) -> bool:
    if m is _IDENT_MAT4:
        return True
    for i in range(4):
        for j in range(4):
            target = 1.0 if i == j else 0.0
            if abs(m[i][j] - target) > 1e-4:
                return False
    return True


def parse_flver2(
    raw: bytes,
    skel_bone_map: Dict[str, int],
    quality: str = "low",
    allowed_mat_tags: Optional[Set[str]] = None,
    skip_hair_planes: bool = True,
    allowed_mesh_indices: Optional[Set[int]] = None,
    hidden_mat_tags: Optional[Set[str]] = None,
    skip_mtd_substrings: Tuple[str, ...] = (),
) -> Dict[str, Any]:
    """Parse an Elden Ring FLVER2 binary into merged WebGL2-ready base64 buffers."""
    if len(raw) < 0x80 or raw[:6] != b"FLVER\x00":
        raise RuntimeError("Invalid FLVER2 header")
    ver = struct.unpack_from("<I", raw, 0x08)[0]
    if ver < 0x20000:
        raise RuntimeError(f"Unsupported FLVER version: 0x{ver:X}")

    data_off, _data_sz, dmy_cnt, mat_cnt, node_cnt, mesh_cnt, vb_hdr_cnt = struct.unpack_from("<7I", raw, 0x0C)
    unicode_flag = raw[0x49] != 0
    fs_cnt, bl_cnt, _tex_cnt = struct.unpack_from("<3I", raw, 0x50)

    pos = 0x80

    # 1. Dummies (64 bytes each): keep 100 (tip), 110 (base), 120 (handle)
    dummies: Dict[str, List[float]] = {}
    for _ in range(dmy_cnt):
        px, py, pz = struct.unpack_from("<3f", raw, pos)
        ref_id = struct.unpack_from("<h", raw, pos + 0x1C)[0]
        if ref_id in (100, 110, 120) and str(ref_id) not in dummies:
            dummies[str(ref_id)] = [round(px, 4), round(py, 4), round(pz, 4)]
        pos += 64

    # 2. Materials (32 bytes each)
    mat_names: List[str] = []
    mat_mtds: List[str] = []
    for _ in range(mat_cnt):
        name_off, mtd_off = struct.unpack_from("<2i", raw, pos)
        mat_names.append(gme._read_cstr(raw, name_off, unicode_flag))
        mat_mtds.append(gme._read_cstr(raw, mtd_off, unicode_flag).lower())
        pos += 32

    # 3. Nodes (128 bytes each)
    raw_nodes: List[Tuple[str, int, List[List[float]]]] = []
    nodes: List[Tuple[str, int]] = []
    for _ in range(node_cnt):
        tx, ty, tz = struct.unpack_from("<3f", raw, pos)
        name_off = struct.unpack_from("<i", raw, pos + 0x0C)[0]
        rx, ry, rz = struct.unpack_from("<3f", raw, pos + 0x10)
        parent_idx = struct.unpack_from("<h", raw, pos + 0x1C)[0]
        sx, sy, sz = struct.unpack_from("<3f", raw, pos + 0x20)
        nm = gme._read_cstr(raw, name_off, unicode_flag)
        nodes.append((nm, parent_idx))
        raw_nodes.append((nm, parent_idx, _flver_node_local_mat(tx, ty, tz, rx, ry, rz, sx, sy, sz)))
        pos += 128

    node_worlds: List[Optional[List[List[float]]]] = [None] * node_cnt

    def _get_node_world(ni: int, seen: Optional[Set[int]] = None) -> List[List[float]]:
        if not (0 <= ni < node_cnt):
            return _IDENT_MAT4
        cached_w = node_worlds[ni]
        if cached_w is not None:
            return cached_w
        s = set() if seen is None else seen
        if ni in s:
            return _IDENT_MAT4
        s.add(ni)
        _, p_idx, loc_m = raw_nodes[ni]
        w_m = _mat4_mul(_get_node_world(p_idx, s), loc_m) if p_idx >= 0 else loc_m
        node_worlds[ni] = w_m
        return w_m

    for _ni in range(node_cnt):
        _get_node_world(_ni)

    # 4. Meshes (48 bytes each)
    meshes_meta: List[dict] = []
    for _ in range(mesh_cnt):
        dynamic = raw[pos]
        mat_idx, _u08, _u0c, node_idx = struct.unpack_from("<4i", raw, pos + 4)
        _u18, _bb_off, fs_n, fs_idx_off, vb_n, vb_idx_off = struct.unpack_from("<6I", raw, pos + 0x18)
        fs_ids = list(struct.unpack_from(f"<{fs_n}I", raw, fs_idx_off)) if fs_n > 0 else []
        vb_ids = list(struct.unpack_from(f"<{vb_n}I", raw, vb_idx_off)) if vb_n > 0 else []
        meshes_meta.append({
            "dynamic": dynamic,
            "matIdx": mat_idx,
            "nodeIdx": node_idx,
            "fsIds": fs_ids,
            "vbIds": vb_ids,
        })
        pos += 48

    # 5. FaceSets (32 bytes each)
    face_sets: List[dict] = []
    for _ in range(fs_cnt):
        flags = struct.unpack_from("<I", raw, pos)[0]
        tri_strip = raw[pos + 4] != 0
        cull_bf = raw[pos + 5] != 0
        idx_cnt, idx_off, idx_len, _u14, idx_sz = struct.unpack_from("<5I", raw, pos + 8)
        face_sets.append({
            "flags": flags,
            "triangleStrip": tri_strip,
            "cullBackfaces": cull_bf,
            "indexCount": idx_cnt,
            "indexOffset": idx_off,
            "indexLength": idx_len,
            "indexSize": idx_sz,
        })
        pos += 32

    # 6. VertexBuffers (32 bytes each)
    vbs: List[dict] = []
    for _ in range(vb_hdr_cnt):
        _bi, layout_idx, vert_sz, vert_cnt, _u10, _u14, buf_len, buf_off = struct.unpack_from("<8I", raw, pos)
        vbs.append({
            "layoutIdx": layout_idx,
            "vertSize": vert_sz,
            "vertCount": vert_cnt,
            "bufLen": buf_len,
            "bufOff": buf_off,
        })
        pos += 32

    # 7. BufferLayouts (16 bytes header + memberCount * 20 bytes)
    layouts: List[List[Tuple[int, int, int, int]]] = []
    for _ in range(bl_cnt):
        mem_cnt, _u1, _u2, mem_off = struct.unpack_from("<4I", raw, pos)
        members: List[Tuple[int, int, int, int]] = []
        for mi in range(mem_cnt):
            _u0, s_off, m_type, m_sem, m_idx = struct.unpack_from("<5I", raw, mem_off + mi * 20)
            members.append((s_off, m_type, m_sem, m_idx))
        layouts.append(members)
        pos += 16

    node_remap_cache: Dict[int, int] = {}
    out_pos = bytearray()
    out_nrm = bytearray()
    out_bi = bytearray()
    out_bw = bytearray()
    out_uv = bytearray()
    merged_tris: List[int] = []
    vert_offset = 0
    any_skinned = False
    lod_used = "none"

    skip_mtd_lc = tuple(s.lower() for s in skip_mtd_substrings if s)
    for mesh_i, mm in enumerate(meshes_meta):
        if allowed_mesh_indices is not None and mesh_i not in allowed_mesh_indices:
            continue
        mat_name = mat_names[mm["matIdx"]] if 0 <= mm["matIdx"] < len(mat_names) else ""
        mat_mtd = mat_mtds[mm["matIdx"]] if 0 <= mm["matIdx"] < len(mat_mtds) else ""
        if skip_hair_planes and _HAIR_SKIP_RE.search(mat_name):
            continue
        if skip_mtd_lc and any(sub in mat_mtd for sub in skip_mtd_lc):
            continue
        if allowed_mat_tags is not None:
            m = _MAT_TAG_RE.search(mat_name)
            if not m or m.group(1) not in allowed_mat_tags:
                continue
        if hidden_mat_tags is not None:
            m_hid = _MAT_TAG_RE.search(mat_name)
            if m_hid and m_hid.group(1) in hidden_mat_tags:
                continue

        m_fs = [face_sets[i] for i in mm["fsIds"] if 0 <= i < len(face_sets)]
        picked_fs, fs_lod = _pick_lod_facesets(m_fs, quality)
        if not picked_fs or not mm["vbIds"]:
            continue
        lod_used = fs_lod

        # Collect triangles for selected LOD
        local_tris: List[int] = []
        for fs in picked_fs:
            local_tris.extend(_triangulate_faceset(raw, data_off, fs))
        if not local_tris:
            continue

        # Locate vertex semantics across this mesh's VertexBuffers
        pos_src = None  # (bufOff, vertSize, vertCount, memOff, memType)
        nrm_src = None
        bi_src = None
        bw_src = None
        uv_src = None
        v_count = 0
        for vbi in mm["vbIds"]:
            if not (0 <= vbi < len(vbs)):
                continue
            vb = vbs[vbi]
            v_count = max(v_count, vb["vertCount"])
            if not (0 <= vb["layoutIdx"] < len(layouts)):
                continue
            for s_off, m_type, m_sem, m_idx in layouts[vb["layoutIdx"]]:
                entry = (data_off + vb["bufOff"], vb["vertSize"], vb["vertCount"], s_off, m_type)
                if m_sem == 0 and m_idx == 0 and pos_src is None:
                    pos_src = entry
                elif m_sem == 3 and m_idx == 0 and nrm_src is None:
                    nrm_src = entry
                elif m_sem == 2 and m_idx == 0 and bi_src is None:
                    bi_src = entry
                elif m_sem == 1 and m_idx == 0 and bw_src is None:
                    bw_src = entry
                elif m_sem == 5 and m_idx == 0 and uv_src is None:
                    uv_src = entry

        if pos_src is None or v_count <= 0:
            continue

        # Remap only referenced vertices to keep WebGL buffers tight
        used_verts = sorted({idx for idx in local_tris if 0 <= idx < v_count})
        if not used_verts:
            continue
        remap: Dict[int, int] = {}
        has_weights = (bi_src is not None and bw_src is not None)
        if has_weights:
            any_skinned = True
        default_skel_bone = _remap_node_to_skel(mm["nodeIdx"], nodes, skel_bone_map, node_remap_cache)

        p_base, p_stride, _, p_off, p_type = pos_src
        n_info = nrm_src
        bi_info = bi_src
        bw_info = bw_src
        uv_info = uv_src

        node_xf = None
        if not has_weights and 0 <= mm["nodeIdx"] < len(node_worlds):
            cand_m = node_worlds[mm["nodeIdx"]]
            if cand_m is not None and not _is_identity_mat4(cand_m):
                node_xf = cand_m

        for new_idx, old_idx in enumerate(used_verts):
            remap[old_idx] = vert_offset + new_idx
            po = p_base + old_idx * p_stride + p_off
            if p_type in (2, 3):  # Float3 / Float4
                px, py, pz = struct.unpack_from("<3f", raw, po)
            else:
                px, py, pz = 0.0, 0.0, 0.0
            if node_xf is not None:
                px, py, pz = (
                    node_xf[0][0] * px + node_xf[0][1] * py + node_xf[0][2] * pz + node_xf[0][3],
                    node_xf[1][0] * px + node_xf[1][1] * py + node_xf[1][2] * pz + node_xf[1][3],
                    node_xf[2][0] * px + node_xf[2][1] * py + node_xf[2][2] * pz + node_xf[2][3],
                )
            out_pos.extend(struct.pack("<3f", px, py, pz))

            nx, ny, nz = 0, 127, 0
            if n_info is not None:
                no = n_info[0] + old_idx * n_info[1] + n_info[3]
                nt = n_info[4]
                if nt in (17, 19):  # UByte4 / UByte4Norm -> (b - 127)
                    nb0, nb1, nb2, _ = struct.unpack_from("<4B", raw, no)
                    nx = max(-127, min(127, nb0 - 127))
                    ny = max(-127, min(127, nb1 - 127))
                    nz = max(-127, min(127, nb2 - 127))
                elif nt in (16, 20):  # Byte4 / Byte4Norm
                    nx, ny, nz, _ = struct.unpack_from("<4b", raw, no)
                elif nt == 2:  # Float3
                    fnx, fny, fnz = struct.unpack_from("<3f", raw, no)
                    ln = math.sqrt(fnx * fnx + fny * fny + fnz * fnz) or 1.0
                    nx = max(-127, min(127, int(round((fnx / ln) * 127))))
                    ny = max(-127, min(127, int(round((fny / ln) * 127))))
                    nz = max(-127, min(127, int(round((fnz / ln) * 127))))
            if node_xf is not None:
                tnx = node_xf[0][0] * nx + node_xf[0][1] * ny + node_xf[0][2] * nz
                tny = node_xf[1][0] * nx + node_xf[1][1] * ny + node_xf[1][2] * nz
                tnz = node_xf[2][0] * nx + node_xf[2][1] * ny + node_xf[2][2] * nz
                tl = math.sqrt(tnx * tnx + tny * tny + tnz * tnz) or 1.0
                nx = max(-127, min(127, int(round((tnx / tl) * 127.0))))
                ny = max(-127, min(127, int(round((tny / tl) * 127.0))))
                nz = max(-127, min(127, int(round((tnz / tl) * 127.0))))
            out_nrm.extend(struct.pack("<3b", nx, ny, nz))

            if has_weights and bi_info is not None and bw_info is not None:
                bo = bi_info[0] + old_idx * bi_info[1] + bi_info[3]
                wo = bw_info[0] + old_idx * bw_info[1] + bw_info[3]
                b0, b1, b2, b3 = struct.unpack_from("<4B", raw, bo)
                if bw_info[4] in (19, 17):  # UByte4Norm / UByte4
                    w0, w1, w2, w3 = struct.unpack_from("<4B", raw, wo)
                elif bw_info[4] == 26:  # Short4toFloat4 / ShortBoneWeights? fallback
                    s0, s1, s2, s3 = struct.unpack_from("<4h", raw, wo)
                    w0 = max(0, min(255, int(round(s0 * 255 / 32767))))
                    w1 = max(0, min(255, int(round(s1 * 255 / 32767))))
                    w2 = max(0, min(255, int(round(s2 * 255 / 32767))))
                    w3 = max(0, min(255, int(round(s3 * 255 / 32767))))
                else:
                    w0, w1, w2, w3 = 255, 0, 0, 0
                sb0 = _remap_node_to_skel(b0, nodes, skel_bone_map, node_remap_cache)
                sb1 = _remap_node_to_skel(b1, nodes, skel_bone_map, node_remap_cache)
                sb2 = _remap_node_to_skel(b2, nodes, skel_bone_map, node_remap_cache)
                sb3 = _remap_node_to_skel(b3, nodes, skel_bone_map, node_remap_cache)
                if (w0 + w1 + w2 + w3) == 0:
                    sb0, w0 = default_skel_bone, 255
                out_bi.extend(struct.pack("<4B", sb0, sb1, sb2, sb3))
                out_bw.extend(struct.pack("<4B", w0, w1, w2, w3))
            else:
                out_bi.extend(struct.pack("<4B", default_skel_bone, 0, 0, 0))
                out_bw.extend(struct.pack("<4B", 255, 0, 0, 0))

            u, v = 0.0, 0.0
            if uv_info is not None:
                uo = uv_info[0] + old_idx * uv_info[1] + uv_info[3]
                ut = uv_info[4]
                if ut in (21, 22):  # Short2 / Short4
                    s0, s1 = struct.unpack_from("<2h", raw, uo)
                    u = s0 / 2048.0
                    v = s1 / 2048.0
                elif ut in (1, 2, 3):  # Float2 / Float3 / Float4
                    u, v = struct.unpack_from("<2f", raw, uo)
            out_uv.extend(struct.pack("<2f", u, v))

        for i in range(0, len(local_tris), 3):
            a, b, c = local_tris[i], local_tris[i + 1], local_tris[i + 2]
            ra = remap.get(a)
            rb = remap.get(b)
            rc = remap.get(c)
            if ra is not None and rb is not None and rc is not None:
                merged_tris.extend((ra, rb, rc))
        vert_offset += len(used_verts)

    body_skinned = bool(any_skinned and any(nm in skel_bone_map for nm, _p in nodes))
    if vert_offset == 0 or not merged_tris:
        return {
            "vertCount": 0,
            "triCount": 0,
            "skinned": any_skinned,
            "bodySkinned": body_skinned,
            "dummies": dummies,
            "lodUsed": lod_used,
            "idx32": False,
            "posB64": "",
            "nrmB64": "",
            "biB64": "",
            "bwB64": "",
            "uvB64": "",
            "idxB64": "",
        }

    use_u32 = vert_offset > 65535
    idx_bytes = struct.pack(f"<{len(merged_tris)}{'I' if use_u32 else 'H'}", *merged_tris)
    return {
        "vertCount": vert_offset,
        "triCount": len(merged_tris) // 3,
        "skinned": any_skinned,
        "bodySkinned": body_skinned,
        "dummies": dummies,
        "lodUsed": lod_used,
        "idx32": use_u32,
        "posB64": base64.b64encode(bytes(out_pos)).decode("ascii"),
        "nrmB64": base64.b64encode(bytes(out_nrm)).decode("ascii"),
        "biB64": base64.b64encode(bytes(out_bi)).decode("ascii"),
        "bwB64": base64.b64encode(bytes(out_bw)).decode("ascii"),
        "uvB64": base64.b64encode(bytes(out_uv)).decode("ascii"),
        "idxB64": base64.b64encode(idx_bytes).decode("ascii"),
    }


def _attach_part_textures(
    parsed: Dict[str, Any],
    vp: str,
    part_stem: str,
    quality: str,
    grp: Dict[str, Any],
    detail: Optional[Dict[str, Any]],
    game_dir: Optional[str],
) -> None:
    q_tag = "high" if quality == "high" else "low"
    root = str(grp.get("root") or part_stem or "tex")
    tex_url = grp.get("texDataUrl", "")
    nm_url = grp.get("nmDataUrl", "")
    metal_url = grp.get("metalDataUrl", "")

    parsed["partPath"] = vp
    parsed["texPx"] = int(grp.get("texPx", 0))
    parsed["texDataUrl"] = tex_url
    parsed["nmDataUrl"] = nm_url
    parsed["metalDataUrl"] = metal_url
    parsed["texKey"] = f"p:{part_stem}:{root}:{q_tag}:a" if tex_url else ""
    parsed["nmKey"] = f"p:{part_stem}:{root}:{q_tag}:n" if nm_url else ""
    parsed["metalKey"] = f"p:{part_stem}:{root}:{q_tag}:m" if metal_url else ""

    if detail and game_dir:
        d_alb = str(detail.get("alb") or "")
        d_nrm = str(detail.get("nrm") or "")
        d_alb_url = _get_common_body_tex_url(game_dir, d_alb, False, q_tag) if d_alb else ""
        d_nrm_url = _get_common_body_tex_url(game_dir, d_nrm, True, q_tag) if d_nrm else ""
        parsed["detailAlbKey"] = f"cb:{d_alb}:{q_tag}" if d_alb_url else ""
        parsed["detailAlbUrl"] = d_alb_url
        parsed["detailNrmKey"] = f"cb:{d_nrm}:{q_tag}" if d_nrm_url else ""
        parsed["detailNrmUrl"] = d_nrm_url
        parsed["detailScale"] = list(detail.get("scale") or [1.0, 1.0])
        parsed["detailMult"] = float(detail.get("mult") or 2.0)
    else:
        parsed["detailAlbKey"] = ""
        parsed["detailAlbUrl"] = ""
        parsed["detailNrmKey"] = ""
        parsed["detailNrmUrl"] = ""
        parsed["detailScale"] = [1.0, 1.0]
        parsed["detailMult"] = 1.0


def _load_part_cached(
    game_dir: Optional[str],
    err_parts_dir: Optional[str],
    vpath_candidates: Sequence[str],
    skel_bone_map: Dict[str, int],
    quality: str,
    allowed_mat_tags: Optional[Set[str]] = None,
    hidden_mat_tags: Optional[Set[str]] = None,
    skip_mtd_substrings: Tuple[str, ...] = (),
) -> List[Dict[str, Any]]:
    tag_key = tuple(sorted(allowed_mat_tags)) if allowed_mat_tags is not None else ()
    hid_key = tuple(sorted(hidden_mat_tags)) if hidden_mat_tags is not None else ()
    skip_key = tuple(sorted(skip_mtd_substrings))
    for vp in vpath_candidates:
        ck = (vp, quality, tag_key, hid_key, skip_key)
        with _ARCHIVE_LOCK:
            hit = _PART_CACHE.get(ck)
        if hit is not None:
            return hit
        bnd = _read_partsbnd_bytes(game_dir, err_parts_dir, vp)
        if bnd is None:
            continue
        flv_raw = _extract_first_flver_from_bnd4(bnd)
        if not flv_raw:
            continue
        part_stem = os.path.basename(vp).split(".", 1)[0]
        def_metal = 200 if part_stem.startswith("wp_") else 0
        pbr_groups = _extract_all_pbr_groups_from_bnd4(bnd, part_stem, quality, default_metal=def_metal)
        if not pbr_groups:
            pbr_groups = [{"root": part_stem, "token": "", "texDataUrl": "", "nmDataUrl": "", "metalDataUrl": "", "texPx": 0}]

        sub_parts: List[Dict[str, Any]] = []
        if allowed_mat_tags is None:
            mesh_info = _list_flver2_mesh_mat_info(flv_raw)
            buckets: Dict[Tuple[int, Optional[Tuple[Any, ...]]], Tuple[Optional[Dict[str, Any]], Set[int]]] = {}
            for mi, (mn, mtd_stem) in enumerate(mesh_info):
                ml = mn.lower()
                picked_gi = 0
                if len(pbr_groups) > 1:
                    for gi, grp in enumerate(pbr_groups):
                        tok = grp.get("token", "")
                        if tok and len(tok) >= 3 and tok in ml:
                            picked_gi = gi
                            break
                det = _get_matbin_detail(game_dir, mtd_stem) if mtd_stem else None
                det_key = (det["alb"], det["nrm"], tuple(det["scale"]), det["mult"]) if det else None
                bkey = (picked_gi, det_key)
                if bkey not in buckets:
                    buckets[bkey] = (det, set())
                buckets[bkey][1].add(mi)

            if buckets and (len(buckets) > 1 or any(bkey[1] is not None for bkey in buckets)):
                for (gi, _dkey), (det, idx_set) in sorted(buckets.items(), key=lambda x: (x[0][0], str(x[0][1]))):
                    grp = pbr_groups[gi]
                    parsed = parse_flver2(
                        flv_raw,
                        skel_bone_map,
                        quality=quality,
                        allowed_mat_tags=allowed_mat_tags,
                        allowed_mesh_indices=idx_set,
                        hidden_mat_tags=hidden_mat_tags,
                        skip_mtd_substrings=skip_mtd_substrings,
                    )
                    if parsed.get("vertCount", 0) > 0:
                        _attach_part_textures(parsed, vp, part_stem, quality, grp, det, game_dir)
                        sub_parts.append(parsed)

        if not sub_parts:
            g0 = pbr_groups[0]
            parsed = parse_flver2(
                flv_raw,
                skel_bone_map,
                quality=quality,
                allowed_mat_tags=allowed_mat_tags,
                hidden_mat_tags=hidden_mat_tags,
                skip_mtd_substrings=skip_mtd_substrings,
            )
            _attach_part_textures(parsed, vp, part_stem, quality, g0, None, game_dir)
            sub_parts = [parsed]

        with _ARCHIVE_LOCK:
            if len(_PART_CACHE) > 96:
                _PART_CACHE.clear()
            _PART_CACHE[ck] = sub_parts
        return sub_parts
    return []


def load_weapon_mesh(
    game_dir: Optional[str],
    err_parts_dir: Optional[str],
    mid: int,
    skel_bone_map: Dict[str, int],
    quality: str = "low",
) -> Optional[Dict[str, Any]]:
    if mid <= 0:
        return None
    if quality == "high":
        candidates = [
            f"/parts/wp_a_{mid:04d}.partsbnd.dcx",
            f"/parts/wp_a_{mid:04d}_l.partsbnd.dcx",
        ]
    else:
        candidates = [
            f"/parts/wp_a_{mid:04d}_l.partsbnd.dcx",
            f"/parts/wp_a_{mid:04d}.partsbnd.dcx",
        ]
    parts = [r for r in _load_part_cached(game_dir, err_parts_dir, candidates, skel_bone_map, quality) if r.get("vertCount", 0) > 0]
    if parts:
        out = dict(parts[0])
        out["slot"] = "weapon"
        out["mid"] = mid
        if len(parts) > 1:
            extras = []
            for ep in parts[1:]:
                ed = dict(ep)
                ed["slot"] = "weapon"
                ed["mid"] = mid
                extras.append(ed)
            out["extraParts"] = extras
        return out
    return None


def load_character_meshes(
    game_dir: Optional[str],
    err_parts_dir: Optional[str],
    armor_ids: Sequence[Optional[int]],
    armor_models: Dict[str, List[Any]],
    skel_bone_map: Dict[str, int],
    quality: str = "low",
) -> List[Dict[str, Any]]:
    """Load up to 4 equipped armor meshes + unhidden base body segments and Tarnished face."""
    slot_prefixes = ("hd", "bd", "am", "lg")
    slot_names = ("head", "body", "arms", "legs")
    parts_out: List[Dict[str, Any]] = []
    hidden_mask = 0
    legs_empty = False

    slot_specs: List[Tuple[int, int, int, Optional[List[Any]]]] = []
    for idx in range(4):
        aid = armor_ids[idx] if idx < len(armor_ids) else None
        model_info = armor_models.get(str(int(aid))) if aid is not None else None
        mid = int(model_info[0]) if model_info and len(model_info) >= 1 else 0
        gender = int(model_info[1]) if model_info and len(model_info) >= 2 else 3
        slot_specs.append((idx, mid, gender, model_info))
        if mid > 0 and model_info and len(model_info) >= 3:
            hidden_mask |= _parse_hide_mask(model_info[2])
        else:
            bare_info = armor_models.get(str(10000 + idx * 100))
            if bare_info and len(bare_info) >= 3:
                hidden_mask |= _parse_hide_mask(bare_info[2])

    hidden_armor_tags = {f"{b:02d}" for b in range(96) if (hidden_mask & (1 << b))}

    for idx, mid, gender, model_info in slot_specs:
        pref = slot_prefixes[idx]
        loaded: List[Dict[str, Any]] = []
        if mid > 0:
            g_tags = ("a", "m", "f") if gender == 4 else ("m", "a", "f")
            cands: List[str] = []
            if quality == "high":
                for gt in g_tags:
                    cands.append(f"/parts/{pref}_{gt}_{mid:04d}.partsbnd.dcx")
                for gt in g_tags:
                    cands.append(f"/parts/{pref}_{gt}_{mid:04d}_l.partsbnd.dcx")
            else:
                for gt in g_tags:
                    cands.append(f"/parts/{pref}_{gt}_{mid:04d}_l.partsbnd.dcx")
                for gt in g_tags:
                    cands.append(f"/parts/{pref}_{gt}_{mid:04d}.partsbnd.dcx")
            loaded = [
                r for r in _load_part_cached(
                    game_dir,
                    err_parts_dir,
                    cands,
                    skel_bone_map,
                    quality,
                    hidden_mat_tags=hidden_armor_tags,
                )
                if r.get("vertCount", 0) > 0
            ]

        if loaded:
            for r in loaded:
                item = dict(r)
                item["slot"] = slot_names[idx]
                item["mid"] = mid
                parts_out.append(item)
            if not (model_info and len(model_info) >= 3):
                for bit in NAKED_SLOT_TAGS[idx]:
                    hidden_mask |= (1 << int(bit))
                if idx == 0:
                    hidden_mask |= 1
        elif idx == 3:
            legs_empty = True

    if legs_empty:
        shorts_cands = (
            ("/parts/lg_m_0000.partsbnd.dcx", "/parts/lg_m_0000_l.partsbnd.dcx")
            if quality == "high"
            else ("/parts/lg_m_0000_l.partsbnd.dcx", "/parts/lg_m_0000.partsbnd.dcx")
        )
        shorts = [
            r for r in _load_part_cached(
                game_dir,
                err_parts_dir,
                shorts_cands,
                skel_bone_map,
                quality,
                hidden_mat_tags=hidden_armor_tags,
            )
            if r.get("vertCount", 0) > 0
        ]
        for r in shorts:
            item = dict(r)
            item["slot"] = "shorts"
            item["mid"] = 0
            parts_out.append(item)

    visible_body_tags = {f"{b:02d}" for b in range(3, 17) if not (hidden_mask & (1 << b))}
    if visible_body_tags:
        body_cands = (
            ("/parts/fc_m_0000.partsbnd.dcx", "/parts/fc_m_0000_l.partsbnd.dcx")
            if quality == "high"
            else ("/parts/fc_m_0000_l.partsbnd.dcx", "/parts/fc_m_0000.partsbnd.dcx")
        )
        base_body = [
            r for r in _load_part_cached(
                game_dir,
                err_parts_dir,
                body_cands,
                skel_bone_map,
                quality,
                allowed_mat_tags=visible_body_tags,
            )
            if r.get("vertCount", 0) > 0
        ]
        for r in base_body:
            item = dict(r)
            item["slot"] = "skin"
            item["mid"] = 0
            parts_out.append(item)

    visible_face_tags = {f"{b:02d}" for b in (0, 1, 2) if not (hidden_mask & (1 << b))}
    if (hidden_mask & (1 << 17)) == 0 and visible_face_tags:
        face_parts = [
            r for r in _load_part_cached(
                game_dir,
                err_parts_dir,
                ("/parts/fg_a_0101.partsbnd.dcx",),
                skel_bone_map,
                quality,
                allowed_mat_tags=visible_face_tags,
                skip_mtd_substrings=("eyeao", "fg_a_0151"),
            )
            if r.get("vertCount", 0) > 0
        ]
        for r in face_parts:
            item = dict(r)
            item["slot"] = "face"
            item["mid"] = 0
            parts_out.append(item)

    return parts_out


def pack_shared_textures(*part_lists: Sequence[Dict[str, Any]]) -> Dict[str, str]:
    """Deduplicate base & detail DataURLs across part dicts into a shared textures map."""
    textures: Dict[str, str] = {}
    field_pairs = (
        ("texKey", "texDataUrl"),
        ("nmKey", "nmDataUrl"),
        ("metalKey", "metalDataUrl"),
        ("detailAlbKey", "detailAlbUrl"),
        ("detailNrmKey", "detailNrmUrl"),
    )
    for plist in part_lists:
        if not plist:
            continue
        for part in plist:
            if not isinstance(part, dict):
                continue
            for k_field, u_field in field_pairs:
                url = part.pop(u_field, "")
                tkey = part.get(k_field, "")
                if url and tkey and tkey not in textures:
                    textures[tkey] = url
    return textures
