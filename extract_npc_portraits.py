"""Fetch & bundle clean cropped NPC portrait thumbnails into err_npc_portraits.json.gz."""

import base64
import gzip
import io
import json
import os
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageOps

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRESETS_PATH = os.path.join(BASE_DIR, "err_npc_presets.json.gz")
OUT_PATH = os.path.join(BASE_DIR, "err_npc_portraits.json.gz")

WIKI_ALIASES: Dict[str, str] = {
    "Rya the Scout": "Rya",
    "Human Boc": "Boc the Seamster",
    "D's Younger Sibling": "D, Beholder of Death",
    "Irina of Morne": "Irina",
    "Castellan Edgar": "Edgar",
    "Castellan Jerren": "Witch-Hunter Jerren",
    "Knight Diallos": "Diallos",
    "Knight Bernahl": "Recusant Bernahl",
    "Sir Gideon Ofnir": "Sir Gideon Ofnir, the All-Knowing",
    "Count Ymir": "Count Ymir, High Priest",
    "Dryleaf Dane": "Dryleaf Dane",
    "Swordhand of Night Jolán": "Swordhand of Night Jolán",
    "Swordhand of Night Anna": "Swordhand of Night Anna",
    "Festering Fingerprint Vyke": "Vyke",
    "Great Horned Tragoth": "Great Horned Tragoth",
    "Old Knight Istvan": "Old Knight Istvan",
    "Bloody Finger Okina": "Okina",
    "Bloody Finger Nerijus": "Bloody Finger Nerijus",
    "Bloody Finger Ravenmount": "Ravenmount Assassin",
    "Anastasia, Tarnished-Eater": "Anastasia, Tarnished-Eater",
    "Adan, Thief of Fire": "Adan, Thief of Fire",
    "Eleonora, Violet Bloody Finger": "Eleonora, Violet Bloody Finger",
    "Vargram the Raging Wolf": "Vargram the Raging Wolf",
    "Moongrum, Carian Knight": "Moongrum, Carian Knight",
    "Moonrithyll, Carian Knight": "Moonrithyll, Carian Knight",
    "Logur, the Beast Claw": "Logur, the Beast Claw",
    "Rakshasa": "Rakshasa",
    "Dancer of Ranah": "Dancer of Ranah",
    "Red Bear": "Red Bear",
    "Hornsent": "Hornsent",
    "Moore": "Moore",
    "Fire Knight Queelign": "Fire Knight Queelign",
    "Dragon Communion Priestess": "Dragon Communion Priestess",
    "Ancient Dragon-Man": "Ancient Dragon-Man",
    "Knight of the Solitary Gaol": "Blackgaol Knight",
    "Sanguine Noble Nataan": "Sanguine Noble Nataan",
    "Lamenter": "Lamenter",
    "Greater Potentate": "Greater Potentate",
    "Madding Hand": "Madding Hand",
    "Mary": "Mary",
    "Maureen": "Maureen",
    "Amy": "Amy",
    "Polyanna": "Polyanna",
    "Sage Gowry": "Gowry",
    "Brother Corhyn": "Brother Corhyn",
    "Preceptor Miriam": "Preceptor Miriam",
    "Preceptor Seluvis": "Preceptor Seluvis",
    "Sorcerer Rogier": "Sorcerer Rogier",
    "Sorcerer Thops": "Sorcerer Thops",
    "Tanith": "Tanith",
    "Lanya": "Diallos",
    "Ensha of the Royal Remains": "Ensha of the Royal Remains",
    "Lionel the Lionhearted": "Lionel the Lionhearted",
    "Juno Hoslow": "Juno Hoslow, Knight of Blood",
    "Rileigh the Idle": "Rileigh the Idle",
    "Recusant Henricus": "Recusant Henricus",
    "Maleigh Marais": "Maleigh Marais, Shaded Castle Castellan",
    "Necromancer Garris": "Necromancer Garris",
    "Errant Sorcerer Wilhelm": "Errant Sorcerer Wilhelm",
    "Inquisitor Ghiza": "Inquisitor Ghiza",
    "Mad Tongue Alberich": "Mad Tongue Alberich",
    "Esgar, Priest of Blood": "Esgar, Priest of Blood",
    "Finger Maiden Therolina": "Finger Maiden Therolina",
    "Dolores the Sleeping Arrow": "Dolores the Sleeping Arrow",
    "Jarwight": "Jarwight Puppet",
    "Fia's Champion": "Fia's Champions",
    "Knight of the Great Jar": "Knights of the Great Jar",
    "Nameless White Mask": "Nameless White Mask",
}


def _base_npc_name(name: str) -> str:
    return re.sub(r"\s*\(Variant\s+\d+\)\s*$", "", name).strip()


def _query_batch(titles: List[str]) -> Dict[str, str]:
    """Return {requested_title: thumbnail_url} via MediaWiki pageimages API."""
    if not titles:
        return {}
    url = (
        "https://eldenring.fandom.com/api.php?action=query&format=json"
        "&prop=pageimages&piprop=thumbnail&pithumbsize=360&redirects=1&titles="
        + urllib.parse.quote("|".join(titles))
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read().decode("utf-8"))

    q = data.get("query") or {}
    norm_map = {n["from"]: n["to"] for n in q.get("normalized", [])}
    redir_map = {r["from"]: r["to"] for r in q.get("redirects", [])}
    page_img: Dict[str, str] = {}
    for page in (q.get("pages") or {}).values():
        th = (page.get("thumbnail") or {}).get("source")
        if th:
            page_img[page.get("title", "")] = th

    out: Dict[str, str] = {}
    for t in titles:
        cur = norm_map.get(t, t)
        for _ in range(4):
            if cur in redir_map:
                cur = redir_map[cur]
            else:
                break
        if cur in page_img:
            out[t] = page_img[cur]
    return out


def _download_and_encode(item: Tuple[str, str]) -> Tuple[str, Optional[str]]:
    title, url = item
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read()
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        # Smart portrait crop (bias slightly toward top so faces stay centered)
        im = ImageOps.fit(im, (200, 240), method=Image.Resampling.LANCZOS, centering=(0.5, 0.22))
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=82, optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return title, "data:image/jpeg;base64," + b64
    except Exception:
        return title, None


def main():
    with gzip.open(PRESETS_PATH, "rt", encoding="utf-8") as gz:
        presets = json.load(gz)["presets"]

    # Map preset id -> wiki title (skip generic Starting Templates)
    id_to_title: Dict[str, str] = {}
    unique_titles: List[str] = []
    seen_t = set()
    for p in presets:
        if p.get("category") == "Starting Templates":
            continue
        base_nm = _base_npc_name(p["name"])
        wt = WIKI_ALIASES.get(base_nm, base_nm)
        id_to_title[p["id"]] = wt
        if wt not in seen_t:
            seen_t.add(wt)
            unique_titles.append(wt)

    print(f"Querying wiki portraits for {len(unique_titles)} unique NPCs...")
    title_to_url: Dict[str, str] = {}
    for i in range(0, len(unique_titles), 35):
        batch = unique_titles[i : i + 35]
        try:
            title_to_url.update(_query_batch(batch))
        except Exception as e:
            print(f"Batch {i} error: {e}")

    print(f"Found portrait URLs for {len(title_to_url)} / {len(unique_titles)} NPCs. Downloading...")
    title_to_b64: Dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=12) as ex:
        for t, data_url in ex.map(_download_and_encode, list(title_to_url.items())):
            if data_url:
                title_to_b64[t] = data_url

    portraits: Dict[str, str] = {}
    for pid, wt in id_to_title.items():
        if wt in title_to_b64:
            portraits[pid] = title_to_b64[wt]

    with gzip.open(OUT_PATH, "wt", encoding="utf-8", compresslevel=9) as gz:
        json.dump(portraits, gz, separators=(",", ":"))

    print(f"Wrote {OUT_PATH} ({os.path.getsize(OUT_PATH):,} bytes) with {len(portraits)} NPC portraits!")


if __name__ == "__main__":
    main()
