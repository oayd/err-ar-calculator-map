"""Extract all vanilla Elden Ring + Shadow of the Erdtree NPC & Template presets into err_npc_presets.json.gz."""

import gzip
import json
import os
import struct
import zipfile
from typing import Any, Dict, List

import face_studio
import regulation_extractor as re_mod

STOCK_ZIP = r"C:\Elden Ring Modded\Convergence\2\EldenRingReforgedv2.3.9.1\ERRv2.3.9.0-to-ERRv2.3.10.1-Patch-Files.zip"
NAMES_JSON = r"C:\Users\kenne\.gemini\antigravity\brain\702186c2-9ddc-45fe-9c49-0a7a6f2f81fe\scratch\schemas\FaceParam_names.json"
OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "err_npc_presets.json.gz")

TYPO_FIXES = {
    "Bloody Figner Okina": "Bloody Finger Okina",
    "Prophet (FemalE)": "Prophet (Female)",
    "D": "D, Hunter of the Dead",
    "Blackguard": "Blackguard Big Boggart",
    "Yura": "Bloody Finger Hunter Yura",
    "Vargram": "Vargram the Raging Wolf",
    "Moongrum": "Moongrum, Carian Knight",
    "Eleonora": "Eleonora, Violet Bloody Finger",
    "Anastasia": "Anastasia, Tarnished-Eater",
    "Adan": "Adan, Thief of Fire",
    "Esgar": "Esgar, Priest of Blood",
    "Logur": "Logur, the Beast Claw",
    "Moonrithyll": "Moonrithyll, Carian Knight",
}

MAIN_NPCS = {
    "Tanith", "White Mask Varré", "Festering Fingerprint Vyke", "Preceptor Seluvis",
    "Patches", "Irina of Morne", "Castellan Edgar", "Castellan Jerren", "Rya the Scout",
    "Knight Diallos", "Lanya", "Sorceress Sellen", "Bloody Finger Hunter Yura",
    "D, Hunter of the Dead", "D's Younger Sibling", "Roderika", "Kenneth Haight",
    "Fia", "Dung Eater", "Sir Gideon Ofnir", "Sorcerer Rogier", "Knight Bernahl",
    "Lionel the Lionhearted", "Blackguard Big Boggart", "Sorcerer Thops", "Nepheli Loux",
    "Ensha of the Royal Remains", "Human Boc", "Great Horned Tragoth", "Old Knight Istvan",
    "Juno Hoslow", "Millicent", "Sage Gowry", "Brother Corhyn",
}


def _categorize(rid: int, name: str) -> str:
    if rid < 4000:
        return "Starting Templates"
    if rid >= 2000000:
        return "Shadow of the Erdtree"
    if name in MAIN_NPCS:
        return "Main & Quest NPCs"
    return "Invaders & Summons"


def main():
    with zipfile.ZipFile(STOCK_ZIP, "r") as zf:
        reg_bytes = None
        for n in zf.namelist():
            if n.lower().endswith("regulation.bin"):
                reg_bytes = zf.read(n)
                break
    if not reg_bytes:
        raise FileNotFoundError("Could not find regulation.bin in stock zip")

    dec = re_mod.decrypt_regulation_bytes(reg_bytes)
    bnd = re_mod.decompress_dcx_auto(dec)
    cnt = struct.unpack_from("<I", bnd, 0x0C)[0]
    hdr_sz = struct.unpack_from("<Q", bnd, 0x10)[0]
    ent_sz = struct.unpack_from("<Q", bnd, 0x20)[0]
    fp_bytes = None
    for i in range(cnt):
        off = hdr_sz + i * ent_sz
        flags, csz, usz, doff, fid, noff = struct.unpack_from("<B7xQQIII", bnd, off)
        end_n = noff
        while end_n + 1 < len(bnd) and (bnd[end_n] != 0 or bnd[end_n + 1] != 0):
            end_n += 2
        name = bnd[noff:end_n].decode("utf-16-le", errors="replace")
        if os.path.basename(name) == "FaceParam.param":
            fp_bytes = bnd[doff : doff + csz]
            break

    row_cnt = struct.unpack_from("<H", fp_bytes, 0x0A)[0]
    rows = [struct.unpack_from("<QQQ", fp_bytes, 0x40 + i * 24) for i in range(row_cnt)]
    row_sz = rows[1][1] - rows[0][1]
    fp = {rid: fp_bytes[roff : roff + row_sz] for rid, roff, _ in rows}

    with open(NAMES_JSON, "r", encoding="utf-8") as f:
        fpn_raw = json.load(f)

    presets: List[Dict[str, Any]] = []
    name_counts: Dict[str, int] = {}
    seen_exact = set()

    for ent in fpn_raw.get("Entries", []):
        rid = int(ent["ID"])
        if rid not in fp or rid < 1000 or rid == 9999:
            continue
        raw_nm = (ent["Entries"][0] if ent.get("Entries") else "").strip()
        nm = raw_nm.split(": ", 1)[1].strip() if ": " in raw_nm else raw_nm
        if not nm:
            continue
        low = nm.lower()
        if any(skip in low for skip in ("test ", "placeholder", "???", "unused", "cut ", "dummy", "prototype", "ghoul")):
            continue
        nm = TYPO_FIXES.get(nm, nm)

        row_bytes = fp[rid]
        if (nm, row_bytes) in seen_exact:
            continue
        seen_exact.add((nm, row_bytes))

        # Disambiguate multiple distinct variants of the same NPC (e.g. Millicent, Sellen, Igon, Count Ymir)
        name_counts[nm] = name_counts.get(nm, 0) + 1
        display_name = nm if name_counts[nm] == 1 else f"{nm} (Variant {name_counts[nm]})"

        face_bytes = face_studio.face_param_row_to_face_bytes(row_bytes)
        sliders = face_studio.face_bytes_to_sliders(face_bytes, name=display_name)
        _clean, notes = face_studio.sanitize_sliders_for_online(sliders)

        cat = _categorize(rid, nm)
        presets.append({
            "id": f"npc_{rid}",
            "name": display_name,
            "category": cat,
            "bodyType": sliders["base"]["body_type"],
            "age": sliders["base"]["age"],
            "hasNonPlayerParts": len(notes) > 0,
            "safetyNotes": notes,
            "sliders": sliders,
        })

    # Sort cleanly by category order then name
    cat_order = {
        "Main & Quest NPCs": 0,
        "Shadow of the Erdtree": 1,
        "Invaders & Summons": 2,
        "Starting Templates": 3,
    }
    presets.sort(key=lambda p: (cat_order.get(p["category"], 9), p["name"].lower()))

    payload = {"version": 1, "count": len(presets), "presets": presets}
    with gzip.open(OUT_PATH, "wt", encoding="utf-8", compresslevel=9) as gz:
        json.dump(payload, gz, separators=(",", ":"))

    by_cat: Dict[str, int] = {}
    for p in presets:
        by_cat[p["category"]] = by_cat.get(p["category"], 0) + 1
    print(f"Wrote {OUT_PATH} ({os.path.getsize(OUT_PATH):,} bytes) with {len(presets)} presets:")
    for k, v in sorted(by_cat.items(), key=lambda kv: cat_order.get(kv[0], 9)):
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
