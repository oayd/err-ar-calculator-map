"""Elden Ring Appearance & Slider Studio backend.

Handles:
- 288-byte (0x120) FaceData binary encoding/decoding (active character & 15 Favorites)
- 240-byte FaceParam -> 288-byte FaceData conversion (vanilla & DLC NPCs)
- Online-safe sanitization (clamping NPC-only parts to legal playable styles)
- EldenBlingSliders JSON & Share Code import/export + compact offline share codes
- Authentic Elden Ring dark/gold slider-sheet PNG card generation (Pillow)
- Non-destructive .sl2 / .co2 / .err save-file reading & writing with automatic backups + MD5 verification
"""

from __future__ import annotations

import base64
import copy
import datetime
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import struct
import urllib.error
import urllib.parse
import urllib.request
import zlib
from typing import Any, Dict, List, Optional, Tuple

import save_reader

FACE_MAGIC = b"FACE\x04\x00\x00\x00\x20\x01\x00\x00"
FACE_SIZE = 0x120  # 288 bytes
FAV_BASE_OFF = 0x17C
FAV_STRIDE = 0x130
FAV_COUNT = 15
PROFILE_BASE_OFF = 0x196E
PROFILE_STRIDE = 0x24C
PROFILE_FACE_REL = 0x3A  # 0x196E + 0x3A == 0x19A8

# Exact CharMakeMenuListItemParam playable option tables (1-based UI index -> internal model ID)
HAIR_IDS = [
    0, 113, 112, 1, 3, 100, 5, 10, 101, 9, 8, 6, 7, 115, 114, 2, 4,
    102, 103, 104, 105, 106, 107, 109, 108, 111, 110, 117, 119, 118,
    116, 121, 125, 122, 120, 123, 124,
]
EYEBROW_IDS = list(range(17))         # 1..17 -> 0..16
BEARD_IDS = list(range(12))           # 1..12 -> 0..11
EYELASH_IDS = [0, 1, 2, 3]            # 1..4  -> 0..3
EYEPATCH_IDS = [0, 2, 1, 10]          # 1..4  -> [0, 2, 1, 10]
TATTOO_IDS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18] + list(range(20, 39))
EYE_ALTERATION_IDS = [0, 10, 11, 12]  # 0=Normal, 10/11/12=Dragon/Blood/Frenzy

AGE_LABELS = ["Young", "Mature", "Aged"]
BODY_TYPE_LABELS = ["Type A", "Type B"]

# Byte offset table inside the 288-byte (0x120) FaceData block:
# (section, key, offset, default)
SLIDER_BYTE_FIELDS: List[Tuple[str, str, int, int]] = [
    # Face Template
    ("face_template", "age", 0x2C, 128),
    ("face_template", "aesthetic", 0x2D, 128),
    ("face_template", "emphasis", 0x2E, 0),
    # Brow Ridge
    ("brow_ridge", "height", 0x30, 128),
    ("brow_ridge", "inner", 0x31, 128),
    ("brow_ridge", "outer", 0x32, 128),
    # Cheeks
    ("cheeks", "height", 0x33, 128),
    ("cheeks", "depth", 0x34, 128),
    ("cheeks", "width", 0x35, 128),
    ("cheeks", "protrusion", 0x36, 128),
    ("cheeks", "cheeks", 0x37, 128),
    # Chin
    ("chin", "tip", 0x38, 128),
    ("chin", "length", 0x39, 128),
    ("chin", "protrusion", 0x3A, 128),
    ("chin", "depth", 0x3B, 128),
    ("chin", "size", 0x3C, 128),
    ("chin", "height", 0x3D, 128),
    ("chin", "width", 0x3E, 128),
    # Eyes
    ("eyes", "position", 0x3F, 128),
    ("eyes", "size", 0x40, 128),
    ("eyes", "slant", 0x41, 128),
    ("eyes", "spacing", 0x42, 128),
    # Facial Balance
    ("face_balance", "size", 0x43, 128),
    ("face_balance", "ratio", 0x44, 128),
    ("face_balance", "protrusion", 0x46, 128),
    ("face_balance", "vert", 0x47, 128),
    ("face_balance", "slant", 0x48, 128),
    ("face_balance", "horiz", 0x49, 128),
    # Forehead / Glabella
    ("forehead", "depth", 0x4B, 128),
    ("forehead", "protrusion", 0x4C, 128),
    ("forehead", "height", 0x66, 128),
    ("forehead", "prot1", 0x67, 128),
    ("forehead", "prot2", 0x68, 128),
    ("forehead", "width", 0x69, 128),
    # Jaw
    ("jaw", "protrusion", 0x4E, 128),
    ("jaw", "width", 0x4F, 128),
    ("jaw", "lower", 0x50, 128),
    ("jaw", "contour", 0x51, 128),
    # Lips
    ("lips", "shape", 0x52, 128),
    ("lips", "size", 0x53, 128),
    ("lips", "fullness", 0x54, 128),
    ("lips", "expression", 0x55, 128),
    ("lips", "protrusion", 0x56, 128),
    ("lips", "thickness", 0x57, 128),
    # Mouth
    ("mouth", "protrusion", 0x58, 128),
    ("mouth", "slant", 0x59, 128),
    ("mouth", "occlusion", 0x5A, 128),
    ("mouth", "position", 0x5B, 128),
    ("mouth", "width", 0x5C, 128),
    ("mouth", "distance", 0x5D, 128),
    # Nose Ridge
    ("nose_ridge", "depth", 0x5E, 128),
    ("nose_ridge", "length", 0x5F, 128),
    ("nose_ridge", "position", 0x60, 128),
    ("nose_ridge", "tip_height", 0x61, 128),
    ("nose_ridge", "protrusion", 0x65, 128),
    ("nose_ridge", "height", 0x6A, 128),
    ("nose_ridge", "slant", 0x6B, 128),
    # Nostrils
    ("nostrils", "slant", 0x62, 128),
    ("nostrils", "size", 0x63, 128),
    ("nostrils", "width", 0x64, 128),
    # Body proportions (arms & legs mirror L/R)
    ("body", "head", 0xAC, 128),
    ("body", "chest", 0xAD, 128),
    ("body", "abdomen", 0xAE, 128),
    ("body", "arms", 0xAF, 128),
    ("body", "legs", 0xB0, 128),
    # Skin Color & Skin Features
    ("skin_color", "skin_r", 0xB3, 190),
    ("skin_color", "skin_g", 0xB4, 152),
    ("skin_color", "skin_b", 0xB5, 128),
    ("skin_features", "luster", 0xB6, 128),
    ("skin_features", "pores", 0xB7, 0),
    ("facial_hair", "stubble", 0xB8, 0),
    ("skin_features", "dark_circles", 0xB9, 0),
    ("skin_features", "dark_circles_r", 0xBA, 60),
    ("skin_features", "dark_circles_g", 0xBB, 40),
    ("skin_features", "dark_circles_b", 0xBC, 35),
    # Cosmetics
    ("cosmetics", "cheeks", 0xBD, 0),
    ("cosmetics", "cheeks_r", 0xBE, 160),
    ("cosmetics", "cheeks_g", 0xBF, 80),
    ("cosmetics", "cheeks_b", 0xC0, 80),
    ("cosmetics", "eyeliner", 0xC1, 0),
    ("cosmetics", "eyeliner_r", 0xC2, 20),
    ("cosmetics", "eyeliner_g", 0xC3, 20),
    ("cosmetics", "eyeliner_b", 0xC4, 20),
    ("cosmetics", "lower", 0xC5, 0),
    ("cosmetics", "lower_r", 0xC6, 40),
    ("cosmetics", "lower_g", 0xC7, 30),
    ("cosmetics", "lower_b", 0xC8, 30),
    ("cosmetics", "upper", 0xC9, 0),
    ("cosmetics", "upper_r", 0xCA, 40),
    ("cosmetics", "upper_g", 0xCB, 30),
    ("cosmetics", "upper_b", 0xCC, 30),
    ("cosmetics", "lipstick", 0xCD, 0),
    ("cosmetics", "lipstick_r", 0xCE, 150),
    ("cosmetics", "lipstick_g", 0xCF, 70),
    ("cosmetics", "lipstick_b", 0xD0, 70),
    # Tattoo / Mark / Eyepatch
    ("tattoo_mark_eyepatch", "horiz", 0xD1, 128),
    ("tattoo_mark_eyepatch", "vert", 0xD2, 128),
    ("tattoo_mark_eyepatch", "angle", 0xD3, 128),
    ("tattoo_mark_eyepatch", "expansion", 0xD4, 128),
    ("tattoo_mark_eyepatch", "tattoo_r", 0xD5, 40),
    ("tattoo_mark_eyepatch", "tattoo_g", 0xD6, 30),
    ("tattoo_mark_eyepatch", "tattoo_b", 0xD7, 30),
    # Body Hair
    ("body", "body_hair", 0xDA, 0),
    ("body", "body_hair_r", 0xDB, 50),
    ("body", "body_hair_g", 0xDC, 40),
    ("body", "body_hair_b", 0xDD, 30),
    # Right Eye
    ("right_eye", "iris_r", 0xDE, 90),
    ("right_eye", "iris_g", 0xDF, 70),
    ("right_eye", "iris_b", 0xE0, 50),
    ("right_eye", "iris_size", 0xE1, 200),
    ("right_eye", "clouding", 0xE2, 0),
    ("right_eye", "clouding_r", 0xE3, 180),
    ("right_eye", "clouding_g", 0xE4, 180),
    ("right_eye", "clouding_b", 0xE5, 180),
    ("right_eye", "white_r", 0xE6, 255),
    ("right_eye", "white_g", 0xE7, 255),
    ("right_eye", "white_b", 0xE8, 255),
    ("right_eye", "position", 0xE9, 128),
    # Left Eye
    ("left_eye", "iris_r", 0xEA, 90),
    ("left_eye", "iris_g", 0xEB, 70),
    ("left_eye", "iris_b", 0xEC, 50),
    ("left_eye", "iris_size", 0xED, 200),
    ("left_eye", "clouding", 0xEE, 0),
    ("left_eye", "clouding_r", 0xEF, 180),
    ("left_eye", "clouding_g", 0xF0, 180),
    ("left_eye", "clouding_b", 0xF1, 180),
    ("left_eye", "white_r", 0xF2, 255),
    ("left_eye", "white_g", 0xF3, 255),
    ("left_eye", "white_b", 0xF4, 255),
    ("left_eye", "position", 0xF5, 128),
    # Hair Color
    ("hair", "hair_r", 0xF6, 55),
    ("hair", "hair_g", 0xF7, 42),
    ("hair", "hair_b", 0xF8, 32),
    ("hair", "luster", 0xF9, 128),
    ("hair", "roots", 0xFA, 0),
    ("hair", "white", 0xFB, 0),
    # Facial Hair Color
    ("facial_hair", "beard_r", 0xFC, 55),
    ("facial_hair", "beard_g", 0xFD, 42),
    ("facial_hair", "beard_b", 0xFE, 32),
    ("facial_hair", "luster", 0xFF, 128),
    ("facial_hair", "roots", 0x100, 0),
    ("facial_hair", "white", 0x101, 0),
    # Eyebrows Color
    ("eyebrows", "brow_r", 0x102, 55),
    ("eyebrows", "brow_g", 0x103, 42),
    ("eyebrows", "brow_b", 0x104, 32),
    ("eyebrows", "luster", 0x105, 128),
    ("eyebrows", "roots", 0x106, 0),
    ("eyebrows", "white", 0x107, 0),
    # Eyelashes Color
    ("eyelashes", "lashes_r", 0x108, 25),
    ("eyelashes", "lashes_g", 0x109, 20),
    ("eyelashes", "lashes_b", 0x10A, 18),
    # Eyepatch Color
    ("tattoo_mark_eyepatch", "eyepatch_r", 0x10B, 40),
    ("tattoo_mark_eyepatch", "eyepatch_g", 0x10C, 35),
    ("tattoo_mark_eyepatch", "eyepatch_b", 0x10D, 30),
]

# Partial-apply section groups (used by UI checkboxes: Face / Hair / Eyes / Cosmetics / Body / Colors)
PARTIAL_SECTION_GROUPS: Dict[str, List[str]] = {
    "face": [
        "face_template", "face_balance", "forehead", "brow_ridge", "eyes",
        "nose_ridge", "nostrils", "cheeks", "lips", "mouth", "chin", "jaw",
    ],
    "hair": ["hair", "eyebrows", "facial_hair", "eyelashes"],
    "eyes": ["right_eye", "left_eye"],
    "cosmetics": ["skin_features", "cosmetics", "tattoo_mark_eyepatch"],
    "body": ["body"],
    "colors": ["skin_color"],
}


def _clamp_u8(val: Any, default: int = 128) -> int:
    try:
        v = int(round(float(val)))
    except Exception:
        return default
    return max(0, min(255, v))


def _ui_index_from_id(id_list: List[int], raw_id: int) -> int:
    """Convert internal model ID to 1-based in-game style number."""
    try:
        return id_list.index(int(raw_id)) + 1
    except ValueError:
        return 1


def _id_from_ui_index(id_list: List[int], ui_idx: Any) -> int:
    """Convert 1-based in-game style number to internal model ID."""
    try:
        i = int(ui_idx) - 1
    except Exception:
        i = 0
    if 0 <= i < len(id_list):
        return id_list[i]
    return id_list[0]


def default_slider_dict(name: str = "New Appearance") -> Dict[str, Any]:
    """Return a clean, vanilla-legal EldenBlingSliders-compatible preset dictionary."""
    d: Dict[str, Any] = {
        "base": {
            "name": name,
            "body_type": "A",
            "age": "Young",
            "voice": "Young 1",
        },
        "skin_color": {"skin_r": 190, "skin_g": 152, "skin_b": 128},
        "face_template": {"structure": 1, "emphasis": 0, "age": 128, "aesthetic": 128},
        "face_balance": {"size": 128, "ratio": 128, "protrusion": 128, "vert": 128, "slant": 128, "horiz": 128},
        "forehead": {"depth": 128, "protrusion": 128, "height": 128, "prot1": 128, "prot2": 128, "width": 128},
        "brow_ridge": {"height": 128, "inner": 128, "outer": 128},
        "eyes": {"position": 128, "size": 128, "slant": 128, "spacing": 128},
        "nose_ridge": {"depth": 128, "length": 128, "position": 128, "tip_height": 128, "protrusion": 128, "height": 128, "slant": 128},
        "nostrils": {"slant": 128, "size": 128, "width": 128},
        "cheeks": {"height": 128, "depth": 128, "width": 128, "protrusion": 128, "cheeks": 128},
        "lips": {"shape": 128, "expression": 128, "fullness": 128, "size": 128, "protrusion": 128, "thickness": 128},
        "mouth": {"protrusion": 128, "slant": 128, "occlusion": 128, "position": 128, "width": 128, "distance": 128},
        "chin": {"tip": 128, "length": 128, "protrusion": 128, "depth": 128, "size": 128, "height": 128, "width": 128},
        "jaw": {"protrusion": 128, "width": 128, "lower": 128, "contour": 128},
        "hair": {"hair": 1, "hair_r": 55, "hair_g": 42, "hair_b": 32, "luster": 128, "roots": 0, "white": 0},
        "eyebrows": {"brow": 1, "brow_r": 55, "brow_g": 42, "brow_b": 32, "luster": 128, "roots": 0, "white": 0},
        "facial_hair": {"beard": 1, "beard_r": 55, "beard_g": 42, "beard_b": 32, "luster": 128, "roots": 0, "white": 0, "stubble": 0},
        "eyelashes": {"lashes": 1, "lashes_r": 25, "lashes_g": 20, "lashes_b": 18},
        "right_eye": {
            "iris_size": 200, "iris_r": 90, "iris_g": 70, "iris_b": 50,
            "clouding": 0, "clouding_r": 180, "clouding_g": 180, "clouding_b": 180,
            "white_r": 255, "white_g": 255, "white_b": 255, "position": 128,
        },
        "left_eye": {
            "iris_size": 200, "iris_r": 90, "iris_g": 70, "iris_b": 50,
            "clouding": 0, "clouding_r": 180, "clouding_g": 180, "clouding_b": 180,
            "white_r": 255, "white_g": 255, "white_b": 255, "position": 128,
        },
        "skin_features": {"pores": 0, "luster": 128, "dark_circles": 0, "dark_circles_r": 60, "dark_circles_g": 40, "dark_circles_b": 35},
        "cosmetics": {
            "eyeliner": 0, "eyeliner_r": 20, "eyeliner_g": 20, "eyeliner_b": 20,
            "upper": 0, "upper_r": 40, "upper_g": 30, "upper_b": 30,
            "lower": 0, "lower_r": 40, "lower_g": 30, "lower_b": 30,
            "cheeks": 0, "cheeks_r": 160, "cheeks_g": 80, "cheeks_b": 80,
            "lipstick": 0, "lipstick_r": 150, "lipstick_g": 70, "lipstick_b": 70,
        },
        "tattoo_mark_eyepatch": {
            "tattoo": 1, "tattoo_r": 40, "tattoo_g": 30, "tattoo_b": 30,
            "vert": 128, "horiz": 128, "angle": 128, "expansion": 128, "flip": "OFF",
            "eyepatch": 1, "eyepatch_r": 40, "eyepatch_g": 35, "eyepatch_b": 30,
        },
        "body": {
            "head": 128, "chest": 128, "abdomen": 128, "arms": 128, "legs": 128,
            "body_hair": 0, "body_hair_r": 50, "body_hair_g": 40, "body_hair_b": 30,
            "muscle": "Standard",
        },
    }
    return d


def face_param_row_to_face_bytes(row: bytes) -> bytes:
    """Convert a 240-byte FaceParam row directly into a 288-byte (0x120) FaceData block."""
    if len(row) < 240:
        raise ValueError(f"Expected 240-byte FaceParam row, got {len(row)}")
    out = bytearray(FACE_SIZE)
    out[0:12] = FACE_MAGIC

    face_parts = row[0x00]
    eye_parts = row[0x23]
    hair_parts = row[0x3C]
    beard_parts = row[0x43]
    brow_parts = row[0x4A]
    lash_parts = row[0x51]
    acc_parts = row[0x55]
    decal_parts = row[0x59]

    struct.pack_into(
        "<8I", out, 0x0C,
        face_parts, hair_parts, eye_parts, brow_parts,
        beard_parts, acc_parts, decal_parts, lash_parts,
    )

    # age, gender(aesthetic), caricatureGeometry(emphasis), caricatureTexture
    out[0x2C:0x30] = row[0x71:0x75]
    # faceGeoData00..60 (61 bytes) -> 0x30..0x6C
    out[0x30:0x6D] = row[0x75:0xB2]
    # faceTexData00..35 (36 bytes) -> 0x6D..0x90
    out[0x6D:0x91] = row[0xB2:0xD6]
    # faceGeoAsymData00..25 (26 bytes) -> 0x91..0xAA
    out[0x91:0xAB] = row[0xD6:0xF0]
    out[0xAB] = 0

    # Body scales (7 bytes: head, chest, abdomen, rArm, rLeg, lArm, lLeg)
    out[0xAC:0xB3] = row[0x63:0x6A]

    # Skin + face cosmetics (row[0x01..0x1E] -> out[0xB3..0xD0], 30 bytes exact match!)
    out[0xB3:0xD1] = row[0x01:0x1F]

    # Decal transform, color, gloss, flip (row[0x5A..0x62] -> out[0xD1..0xD9], 9 bytes)
    out[0xD1:0xDA] = row[0x5A:0x63]

    # Body hair + color (row[0x1F..0x22] -> out[0xDA..0xDD], 4 bytes)
    out[0xDA:0xDE] = row[0x1F:0x23]

    # Right & Left Eyes (row[0x24..0x3B] -> out[0xDE..0xF5], 24 bytes)
    out[0xDE:0xF6] = row[0x24:0x3C]

    # Hair, Beard, Eyebrow colors + luster/roots/white (6 bytes each)
    out[0xF6:0xFC] = row[0x3D:0x43]
    out[0xFC:0x102] = row[0x44:0x4A]
    out[0x102:0x108] = row[0x4B:0x51]

    # Eyelash color (3 bytes) + Accessories color (3 bytes)
    out[0x108:0x10B] = row[0x52:0x55]
    out[0x10B:0x10E] = row[0x56:0x59]

    return bytes(out)


def face_bytes_to_sliders(face_bytes: bytes, name: str = "Character") -> Dict[str, Any]:
    """Decode a 288-byte (0x120) FaceData block into an EldenBlingSliders-compatible dict."""
    if len(face_bytes) < FACE_SIZE or face_bytes[:4] != b"FACE":
        raise ValueError("Invalid character appearance data.")
    d = default_slider_dict(name)

    face_id, hair_id, eye_id, brow_id, beard_id, acc_id, decal_id, lash_id = struct.unpack_from("<8I", face_bytes, 0x0C)

    body_type = "B" if face_id >= 100 else "A"
    rem = face_id % 100
    bone_struct = max(1, min(6, (rem // 10) + 1))
    age_idx = rem % 10
    age_str = AGE_LABELS[age_idx] if 0 <= age_idx < len(AGE_LABELS) else "Young"

    d["base"]["body_type"] = body_type
    d["base"]["age"] = age_str
    d["face_template"]["structure"] = bone_struct

    d["hair"]["hair"] = _ui_index_from_id(HAIR_IDS, hair_id)
    d["eyebrows"]["brow"] = _ui_index_from_id(EYEBROW_IDS, brow_id)
    d["facial_hair"]["beard"] = _ui_index_from_id(BEARD_IDS, beard_id)
    d["eyelashes"]["lashes"] = _ui_index_from_id(EYELASH_IDS, lash_id)
    d["tattoo_mark_eyepatch"]["eyepatch"] = _ui_index_from_id(EYEPATCH_IDS, acc_id)
    d["tattoo_mark_eyepatch"]["tattoo"] = _ui_index_from_id(TATTOO_IDS, decal_id)
    d["tattoo_mark_eyepatch"]["flip"] = "ON" if face_bytes[0xD9] else "OFF"

    for sec, key, off, _default in SLIDER_BYTE_FIELDS:
        d[sec][key] = int(face_bytes[off])

    # Preserve raw 288 bytes (base64) so internal distortion/texture bytes and NPC-only IDs survive round-trips
    d["_rawFaceB64"] = base64.b64encode(face_bytes[:FACE_SIZE]).decode("ascii")
    d["_rawIds"] = {
        "face": int(face_id),
        "hair": int(hair_id),
        "eye": int(eye_id),
        "brow": int(brow_id),
        "beard": int(beard_id),
        "acc": int(acc_id),
        "decal": int(decal_id),
        "lash": int(lash_id),
    }
    return d


def sanitize_sliders_for_online(sliders: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Ensure every style and slider value is 100% legal for vanilla online play.

    Returns (cleaned_sliders, human_friendly_notes).
    """
    out = copy.deepcopy(sliders)
    notes: List[str] = []

    raw_ids = out.get("_rawIds") or {}
    if raw_ids:
        if raw_ids.get("hair", 0) not in HAIR_IDS:
            out.setdefault("hair", {})["hair"] = 1
            notes.append("Hair style was adjusted to a playable style for online safety.")
        if raw_ids.get("brow", 0) not in EYEBROW_IDS:
            out.setdefault("eyebrows", {})["brow"] = 1
            notes.append("Eyebrow style was adjusted to a playable style for online safety.")
        if raw_ids.get("beard", 0) not in BEARD_IDS:
            out.setdefault("facial_hair", {})["beard"] = 1
            notes.append("Facial hair style was adjusted to a playable style for online safety.")
        if raw_ids.get("lash", 0) not in EYELASH_IDS:
            out.setdefault("eyelashes", {})["lashes"] = 1
            notes.append("Eyelash style was adjusted to a playable style for online safety.")
        if raw_ids.get("acc", 0) not in EYEPATCH_IDS:
            out.setdefault("tattoo_mark_eyepatch", {})["eyepatch"] = 1
            notes.append("Eyepatch style was adjusted to a playable style for online safety.")
        if raw_ids.get("decal", 0) not in TATTOO_IDS:
            out.setdefault("tattoo_mark_eyepatch", {})["tattoo"] = 1
            notes.append("Tattoo/Mark was adjusted to a playable style for online safety.")
        if raw_ids.get("eye", 0) not in (0,):
            notes.append("Special NPC eye alteration was reset to standard playable eyes.")
        raw_face = int(raw_ids.get("face", 0))
        if raw_face > 152 or (raw_face % 100) // 10 > 5 or (raw_face % 10) > 2:
            notes.append("Face template was matched to the closest playable bone structure.")

    # Clamp all style indices and byte sliders
    base = out.setdefault("base", {})
    bt = str(base.get("body_type", "A")).strip().upper()
    base["body_type"] = "B" if "B" in bt else "A"
    age = str(base.get("age", "Young")).strip().title()
    base["age"] = age if age in AGE_LABELS else "Young"

    ft = out.setdefault("face_template", {})
    ft["structure"] = max(1, min(6, _clamp_u8(ft.get("structure", 1), 1)))

    out.setdefault("hair", {})["hair"] = max(1, min(len(HAIR_IDS), _clamp_u8(out["hair"].get("hair", 1), 1)))
    out.setdefault("eyebrows", {})["brow"] = max(1, min(len(EYEBROW_IDS), _clamp_u8(out["eyebrows"].get("brow", 1), 1)))
    out.setdefault("facial_hair", {})["beard"] = max(1, min(len(BEARD_IDS), _clamp_u8(out["facial_hair"].get("beard", 1), 1)))
    out.setdefault("eyelashes", {})["lashes"] = max(1, min(len(EYELASH_IDS), _clamp_u8(out["eyelashes"].get("lashes", 1), 1)))
    tme = out.setdefault("tattoo_mark_eyepatch", {})
    tme["eyepatch"] = max(1, min(len(EYEPATCH_IDS), _clamp_u8(tme.get("eyepatch", 1), 1)))
    tme["tattoo"] = max(1, min(len(TATTOO_IDS), _clamp_u8(tme.get("tattoo", 1), 1)))
    tme["flip"] = "ON" if str(tme.get("flip", "OFF")).strip().upper() in ("ON", "TRUE", "1") else "OFF"

    for sec, key, _off, default in SLIDER_BYTE_FIELDS:
        out.setdefault(sec, {})[key] = _clamp_u8(out[sec].get(key, default), default)

    # Clear raw NPC overrides so sliders_to_face_bytes writes only legal playable IDs
    out.pop("_rawIds", None)
    return out, notes


def sliders_to_face_bytes(
    sliders: Dict[str, Any],
    base_face_bytes: Optional[bytes] = None,
    online_safe: bool = True,
) -> Tuple[bytes, List[str]]:
    """Encode an EldenBlingSliders-compatible dict into a 288-byte (0x120) FaceData block."""
    notes: List[str] = []
    if online_safe:
        work, notes = sanitize_sliders_for_online(sliders)
    else:
        work = copy.deepcopy(sliders)

    # Start from provided base bytes, or preserved raw bytes from preset, or clean default block
    out = bytearray(FACE_SIZE)
    src_raw: Optional[bytes] = None
    if base_face_bytes and len(base_face_bytes) >= FACE_SIZE and base_face_bytes[:4] == b"FACE":
        src_raw = base_face_bytes[:FACE_SIZE]
    elif work.get("_rawFaceB64"):
        try:
            cand = base64.b64decode(work["_rawFaceB64"])
            if len(cand) >= FACE_SIZE and cand[:4] == b"FACE":
                src_raw = cand[:FACE_SIZE]
        except Exception:
            src_raw = None

    if src_raw is not None:
        out[:] = src_raw
    else:
        out[0:12] = FACE_MAGIC
        # Neutral 128 for internal geo/asym bytes when creating from scratch (e.g. imported JSON)
        for off in range(0x30, 0xAB):
            out[off] = 128

    out[0:12] = FACE_MAGIC

    base = work.get("base") or {}
    bt_offset = 100 if "B" in str(base.get("body_type", "A")).upper() else 0
    bone = max(1, min(6, _clamp_u8((work.get("face_template") or {}).get("structure", 1), 1)))
    age_str = str(base.get("age", "Young")).strip().title()
    age_idx = AGE_LABELS.index(age_str) if age_str in AGE_LABELS else 0

    raw_ids = (work.get("_rawIds") or {}) if not online_safe else {}
    face_id = int(raw_ids["face"]) if "face" in raw_ids else (bt_offset + (bone - 1) * 10 + age_idx)
    hair_id = int(raw_ids["hair"]) if "hair" in raw_ids else _id_from_ui_index(HAIR_IDS, (work.get("hair") or {}).get("hair", 1))
    eye_id = int(raw_ids["eye"]) if "eye" in raw_ids else 0
    brow_id = int(raw_ids["brow"]) if "brow" in raw_ids else _id_from_ui_index(EYEBROW_IDS, (work.get("eyebrows") or {}).get("brow", 1))
    beard_id = int(raw_ids["beard"]) if "beard" in raw_ids else _id_from_ui_index(BEARD_IDS, (work.get("facial_hair") or {}).get("beard", 1))
    acc_id = int(raw_ids["acc"]) if "acc" in raw_ids else _id_from_ui_index(EYEPATCH_IDS, (work.get("tattoo_mark_eyepatch") or {}).get("eyepatch", 1))
    decal_id = int(raw_ids["decal"]) if "decal" in raw_ids else _id_from_ui_index(TATTOO_IDS, (work.get("tattoo_mark_eyepatch") or {}).get("tattoo", 1))
    lash_id = int(raw_ids["lash"]) if "lash" in raw_ids else _id_from_ui_index(EYELASH_IDS, (work.get("eyelashes") or {}).get("lashes", 1))

    struct.pack_into(
        "<8I", out, 0x0C,
        face_id, hair_id, eye_id, brow_id,
        beard_id, acc_id, decal_id, lash_id,
    )

    for sec, key, off, default in SLIDER_BYTE_FIELDS:
        val = (work.get(sec) or {}).get(key, default)
        out[off] = _clamp_u8(val, default)

    # Mirror arms (0xAF -> 0xB1) and legs (0xB0 -> 0xB2)
    out[0xB1] = out[0xAF]
    out[0xB2] = out[0xB0]

    # Tattoo flip
    flip_val = str((work.get("tattoo_mark_eyepatch") or {}).get("flip", "OFF")).strip().upper()
    out[0xD9] = 1 if flip_val in ("ON", "TRUE", "1") else 0

    return bytes(out), notes


def merge_slider_sections(
    current: Dict[str, Any],
    incoming: Dict[str, Any],
    groups: List[str],
) -> Dict[str, Any]:
    """Copy only the selected appearance groups (face/hair/eyes/cosmetics/body/colors) from incoming into current."""
    if not groups or set(groups) >= set(PARTIAL_SECTION_GROUPS.keys()):
        return copy.deepcopy(incoming)
    merged = copy.deepcopy(current)
    allowed_secs = set()
    for g in groups:
        allowed_secs.update(PARTIAL_SECTION_GROUPS.get(g, []))
    for sec in allowed_secs:
        if sec in incoming:
            merged[sec] = copy.deepcopy(incoming[sec])
    if "face" in groups and "base" in incoming:
        merged.setdefault("base", {})["age"] = incoming["base"].get("age", merged["base"].get("age", "Young"))
    if "body" in groups and "base" in incoming:
        merged.setdefault("base", {})["body_type"] = incoming["base"].get("body_type", merged["base"].get("body_type", "A"))
    # Drop stale raw base64 since sections were mixed
    merged.pop("_rawFaceB64", None)
    merged.pop("_rawIds", None)
    return merged


# ---------------------------------------------------------------------------
# EldenBlingSliders JSON & Share Codes
# ---------------------------------------------------------------------------

def export_elden_bling_json(sliders: Dict[str, Any]) -> Dict[str, Any]:
    """Return a clean EldenBlingSliders-compatible JSON object (without internal metadata)."""
    clean, _ = sanitize_sliders_for_online(sliders)
    return {k: v for k, v in clean.items() if not k.startswith("_")}


def parse_elden_bling_json(raw_obj: Any) -> Dict[str, Any]:
    """Normalize an imported EldenBlingSliders JSON object (or our own preset JSON).

    Handles stringified numbers ("230"), "Match Hair" nulls on eyebrows/beard/body hair,
    and "Match Right Eye" nulls on left_eye.
    """
    if isinstance(raw_obj, str):
        raw_obj = json.loads(raw_obj)
    if not isinstance(raw_obj, dict):
        raise ValueError("Preset file must be a valid slider JSON object.")
    # Some API responses wrap sliders inside {"sliders": {...}} or {"data": {...}}
    if "sliders" in raw_obj and isinstance(raw_obj["sliders"], dict):
        raw_obj = raw_obj["sliders"]
    elif "data" in raw_obj and isinstance(raw_obj["data"], dict) and "face_template" in raw_obj["data"]:
        raw_obj = raw_obj["data"]

    base = default_slider_dict(str((raw_obj.get("base") or {}).get("name") or raw_obj.get("name") or "Imported Preset"))
    str_keys = {"name", "body_type", "age", "voice", "flip", "muscle"}

    for sec, val in raw_obj.items():
        if sec in base and isinstance(val, dict):
            for k, v in val.items():
                if v is None or v == "":
                    continue
                if k in str_keys:
                    base[sec][k] = str(v).strip()
                else:
                    base[sec][k] = _clamp_u8(v, base[sec].get(k, 128))

    # EldenBlingSliders convention: null in left_eye -> Match Right Eye
    raw_le = raw_obj.get("left_eye") if isinstance(raw_obj.get("left_eye"), dict) else {}
    for k in list(base["left_eye"].keys()):
        if raw_le.get(k) is None and k in base["right_eye"]:
            base["left_eye"][k] = base["right_eye"][k]

    # EldenBlingSliders convention: null color/luster/roots/white in eyebrows, facial_hair, body_hair -> Match Hair
    hair = base["hair"]
    raw_eb = raw_obj.get("eyebrows") if isinstance(raw_obj.get("eyebrows"), dict) else {}
    for eb_k, h_k in [("brow_r", "hair_r"), ("brow_g", "hair_g"), ("brow_b", "hair_b"), ("luster", "luster"), ("roots", "roots"), ("white", "white")]:
        if raw_eb.get(eb_k) is None:
            base["eyebrows"][eb_k] = hair[h_k]

    raw_fh = raw_obj.get("facial_hair") if isinstance(raw_obj.get("facial_hair"), dict) else {}
    for fh_k, h_k in [("beard_r", "hair_r"), ("beard_g", "hair_g"), ("beard_b", "hair_b"), ("luster", "luster"), ("roots", "roots"), ("white", "white")]:
        if raw_fh.get(fh_k) is None:
            base["facial_hair"][fh_k] = hair[h_k]

    raw_bd = raw_obj.get("body") if isinstance(raw_obj.get("body"), dict) else {}
    for bd_k, h_k in [("body_hair_r", "hair_r"), ("body_hair_g", "hair_g"), ("body_hair_b", "hair_b")]:
        if raw_bd.get(bd_k) is None:
            base["body"][bd_k] = hair[h_k]

    if "_rawFaceB64" in raw_obj:
        base["_rawFaceB64"] = raw_obj["_rawFaceB64"]
    return base


def encode_offline_share_code(sliders: Dict[str, Any]) -> str:
    """Encode an appearance preset into a compact copy/paste share code (ERF1:...)."""
    face_bytes, _ = sliders_to_face_bytes(sliders, online_safe=True)
    name = str((sliders.get("base") or {}).get("name") or "Tarnished")[:32].encode("utf-8")
    payload = struct.pack("<B", len(name)) + name + face_bytes
    comp = zlib.compress(payload, level=9)
    return "ERF1:" + base64.urlsafe_b64encode(comp).decode("ascii").rstrip("=")


def decode_share_code(code: str) -> Dict[str, Any]:
    """Decode either an offline ERF1:... share code OR fetch a live EldenBlingSliders.com share code."""
    s = str(code or "").strip()
    if not s:
        raise ValueError("Please enter a share code.")

    # 1. Offline ERF1 share code
    if s.upper().startswith("ERF1:"):
        b64 = s[5:].strip()
        pad = "=" * ((4 - len(b64) % 4) % 4)
        raw = zlib.decompress(base64.urlsafe_b64decode(b64 + pad))
        nlen = raw[0]
        name = raw[1 : 1 + nlen].decode("utf-8", errors="replace")
        fbytes = raw[1 + nlen : 1 + nlen + FACE_SIZE]
        return face_bytes_to_sliders(fbytes, name=name or "Imported Share Code")

    # 2. Raw JSON pasted directly
    if s.startswith("{"):
        return parse_elden_bling_json(json.loads(s))

    # 3. Extract code from an eldenblingsliders.com URL if pasted
    m = re.search(r"eldenblingsliders\.com/(?:sliders|image|share)/([A-Za-z0-9_-]+)", s)
    if m:
        s = m.group(1)
    elif "/" in s:
        s = s.rstrip("/").split("/")[-1]

    # Fetch from eldenblingsliders.com/api/sliders/<code>
    url = f"https://eldenblingsliders.com/api/sliders/{urllib.parse.quote(s)}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        return parse_elden_bling_json(json.loads(body))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ValueError(f"Share code '{s}' was not found on EldenBlingSliders.com.")
        raise ValueError(f"Could not load share code '{s}' from EldenBlingSliders.com (status {e.code}).")
    except Exception as e:
        raise ValueError(f"Could not reach EldenBlingSliders.com: {e}")


# ---------------------------------------------------------------------------
# Save-File (.sl2 / .co2 / .err) Reading & Safe Atomic Writing
# ---------------------------------------------------------------------------

def _locate_slot_face_offset(sdata: bytes) -> Optional[int]:
    """Find the exact 288-byte FaceData offset inside a character slot entry."""
    idx = sdata.find(FACE_MAGIC)
    if idx >= 0 and idx + FACE_SIZE <= len(sdata):
        return idx
    return None


def read_save_appearances(save_path: str) -> Dict[str, Any]:
    """Read all character slots (0..9) and Favorites slots (1..15) from an Elden Ring save file."""
    if not save_path or not os.path.isfile(save_path):
        raise FileNotFoundError("Save file not found.")
    with open(save_path, "rb") as fh:
        data = fh.read()
    entries = save_reader._parse_bnd4_entries(data)
    u10_off, u10_sz = entries[10]
    u10 = data[u10_off : u10_off + u10_sz]
    active_flags = list(u10[0x1964 : 0x1964 + 10])

    characters: List[Dict[str, Any]] = []
    for slot in range(10):
        if not active_flags[slot]:
            continue
        po = PROFILE_BASE_OFF + slot * PROFILE_STRIDE
        name = u10[po : po + 34].decode("utf-16-le", errors="replace").split("\x00")[0].strip() or f"Character {slot + 1}"
        level = struct.unpack_from("<I", u10, po + 0x22)[0]
        s_off, s_sz = entries[slot]
        sdata = data[s_off : s_off + s_sz]
        foff = _locate_slot_face_offset(sdata)
        if foff is None:
            continue
        fbytes = sdata[foff : foff + FACE_SIZE]
        sliders = face_bytes_to_sliders(fbytes, name=name)
        characters.append({
            "slot": slot,
            "name": name,
            "level": int(level),
            "sliders": sliders,
        })

    favorites: List[Dict[str, Any]] = []
    for fav in range(FAV_COUNT):
        fo = FAV_BASE_OFF + fav * FAV_STRIDE
        blk = u10[fo : fo + FACE_SIZE]
        occupied = blk[:4] == b"FACE"
        entry: Dict[str, Any] = {
            "slot": fav,
            "label": f"Favorite {fav + 1}",
            "occupied": occupied,
        }
        if occupied:
            entry["sliders"] = face_bytes_to_sliders(blk, name=f"Favorite {fav + 1}")
        favorites.append(entry)

    return {
        "savePath": save_path,
        "characters": characters,
        "favorites": favorites,
    }


def _recompute_entry_md5(buf: bytearray, off: int, sz: int) -> None:
    """Recalculate the 16-byte MD5 checksum at entry[0:16] over entry[16:sz]."""
    digest = hashlib.md5(memoryview(buf)[off + 16 : off + sz]).digest()
    buf[off : off + 16] = digest


def write_save_appearance(
    save_path: str,
    target_kind: str,
    target_index: int,
    sliders: Dict[str, Any],
    online_safe: bool = True,
    partial_groups: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Safely write an appearance preset to a Character Slot (0..9) or Favorites Slot (0..14).

    Always creates a timestamped backup before writing, verifies checksums, and writes atomically.
    """
    if not save_path or not os.path.isfile(save_path):
        raise FileNotFoundError("Save file not found.")

    with open(save_path, "rb") as fh:
        orig_data = fh.read()

    entries = save_reader._parse_bnd4_entries(orig_data)
    u10_off, u10_sz = entries[10]

    # Verify original MD5s before touching anything
    if hashlib.md5(orig_data[u10_off + 16 : u10_off + u10_sz]).digest() != orig_data[u10_off : u10_off + 16]:
        raise ValueError("Save file header checksum did not match — aborted without making changes.")

    buf = bytearray(orig_data)
    notes: List[str] = []

    if target_kind == "favorite":
        if not (0 <= target_index < FAV_COUNT):
            raise ValueError("Favorite slot must be between 1 and 15.")
        abs_fav = u10_off + FAV_BASE_OFF + target_index * FAV_STRIDE
        existing_bytes = bytes(buf[abs_fav : abs_fav + FACE_SIZE])
        work_sliders = sliders
        if partial_groups and existing_bytes[:4] == b"FACE":
            cur_sl = face_bytes_to_sliders(existing_bytes, name=f"Favorite {target_index + 1}")
            work_sliders = merge_slider_sections(cur_sl, sliders, partial_groups)
        new_face, notes = sliders_to_face_bytes(
            work_sliders,
            base_face_bytes=existing_bytes if existing_bytes[:4] == b"FACE" else None,
            online_safe=online_safe,
        )
        buf[abs_fav : abs_fav + FACE_SIZE] = new_face
        _recompute_entry_md5(buf, u10_off, u10_sz)
        target_label = f"Favorite Slot {target_index + 1}"

    elif target_kind == "character":
        if not (0 <= target_index < 10):
            raise ValueError("Character slot must be between 1 and 10.")
        s_off, s_sz = entries[target_index]
        if hashlib.md5(orig_data[s_off + 16 : s_off + s_sz]).digest() != orig_data[s_off : s_off + 16]:
            raise ValueError("Character slot checksum did not match — aborted without making changes.")
        sdata = bytes(buf[s_off : s_off + s_sz])
        foff = _locate_slot_face_offset(sdata)
        if foff is None:
            raise ValueError("Could not locate character appearance block in that slot — aborted safely.")

        existing_bytes = sdata[foff : foff + FACE_SIZE]
        work_sliders = sliders
        if partial_groups:
            cur_sl = face_bytes_to_sliders(existing_bytes, name=f"Character {target_index + 1}")
            work_sliders = merge_slider_sections(cur_sl, sliders, partial_groups)
        new_face, notes = sliders_to_face_bytes(
            work_sliders,
            base_face_bytes=existing_bytes,
            online_safe=online_safe,
        )

        # Write to both Character Slot FaceData AND ProfileSummary FaceData (load screen preview)
        buf[s_off + foff : s_off + foff + FACE_SIZE] = new_face
        prof_face_abs = u10_off + PROFILE_BASE_OFF + target_index * PROFILE_STRIDE + PROFILE_FACE_REL
        if buf[prof_face_abs : prof_face_abs + 4] == b"FACE":
            buf[prof_face_abs : prof_face_abs + FACE_SIZE] = new_face

        _recompute_entry_md5(buf, s_off, s_sz)
        _recompute_entry_md5(buf, u10_off, u10_sz)

        po = u10_off + PROFILE_BASE_OFF + target_index * PROFILE_STRIDE
        cname = buf[po : po + 34].decode("utf-16-le", errors="replace").split("\x00")[0].strip() or f"Character {target_index + 1}"
        target_label = cname
    else:
        raise ValueError("Unknown save target type.")

    # 1. Create automatic timestamped backup
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = f"{save_path}.bak_{ts}"
    shutil.copy2(save_path, backup_path)

    # 2. Atomic write + read-back checksum verification
    tmp_path = f"{save_path}.tmp_{os.getpid()}"
    with open(tmp_path, "wb") as fh:
        fh.write(buf)
    with open(tmp_path, "rb") as fh:
        verify = fh.read()
    if len(verify) != len(orig_data):
        os.remove(tmp_path)
        raise RuntimeError("Save file size verification failed — original file untouched.")
    if hashlib.md5(verify[u10_off + 16 : u10_off + u10_sz]).digest() != verify[u10_off : u10_off + 16]:
        os.remove(tmp_path)
        raise RuntimeError("Save file verification failed — original file untouched.")

    os.replace(tmp_path, save_path)
    return {
        "ok": True,
        "targetLabel": target_label,
        "backupPath": backup_path,
        "notes": notes,
    }


# ---------------------------------------------------------------------------
# Authentic Elden Ring Slider-Sheet PNG Card Generator
# ---------------------------------------------------------------------------

def _load_card_font(size: int, bold: bool = False):
    from PIL import ImageFont
    candidates = [
        r"C:\Windows\Fonts\georgia.ttf" if not bold else r"C:\Windows\Fonts\georgiab.ttf",
        r"C:\Windows\Fonts\palai.ttf",
        r"C:\Windows\Fonts\constan.ttf" if not bold else r"C:\Windows\Fonts\constanb.ttf",
        r"C:\Windows\Fonts\segoeui.ttf" if not bold else r"C:\Windows\Fonts\segoeuib.ttf",
    ]
    for p in candidates:
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def render_slider_card_png(
    sliders: Dict[str, Any],
    portrait_b64: Optional[str] = None,
    creator: str = "",
) -> bytes:
    """Render a clean, shareable Elden Ring dark/gold slider-sheet PNG card."""
    from PIL import Image, ImageDraw

    s = export_elden_bling_json(sliders)
    name = str((s.get("base") or {}).get("name") or "Tarnished").strip() or "Tarnished"

    W, H = 1600, 1020
    img = Image.new("RGB", (W, H), (19, 17, 12))
    draw = ImageDraw.Draw(img)

    # Subtle layered dark parchment frame
    draw.rectangle([14, 14, W - 15, H - 15], outline=(138, 118, 79), width=2)
    draw.rectangle([20, 20, W - 21, H - 21], outline=(78, 68, 51), width=1)

    f_title = _load_card_font(32, bold=True)
    f_sub = _load_card_font(15, bold=False)
    f_sec = _load_card_font(14, bold=True)
    f_row = _load_card_font(13, bold=False)

    # Header
    draw.text((40, 32), name.upper(), fill=(245, 238, 219), font=f_title)
    bt = s["base"].get("body_type", "A")
    age = s["base"].get("age", "Young")
    sub_txt = f"Body Type {bt}  ·  {age}  ·  Bone Structure {s['face_template'].get('structure', 1)}"
    if creator.strip():
        sub_txt += f"  ·  By {creator.strip()}"
    draw.text((42, 72), sub_txt, fill=(191, 169, 122), font=f_sub)
    draw.line([(40, 100), (W - 40, 100)], fill=(138, 118, 79), width=1)

    # Optional Portrait on the left column
    left_x = 40
    if portrait_b64:
        try:
            raw_p = portrait_b64.split(",", 1)[-1]
            pimg = Image.open(io.BytesIO(base64.b64decode(raw_p))).convert("RGB")
            pw, ph = 320, 420
            pimg.thumbnail((pw, ph), Image.Resampling.LANCZOS)
            px = left_x + (pw - pimg.width) // 2
            py = 118 + (ph - pimg.height) // 2
            draw.rectangle([left_x, 118, left_x + pw, 118 + ph], fill=(14, 13, 10), outline=(138, 118, 79), width=1)
            img.paste(pimg, (px, py))
            left_x = 384
        except Exception:
            left_x = 40

    def _rgb_str(d: Dict[str, Any], rk: str, gk: str, bk: str) -> Tuple[str, Tuple[int, int, int]]:
        r, g, b = int(d.get(rk, 0)), int(d.get(gk, 0)), int(d.get(bk, 0))
        return f"R:{r} G:{g} B:{b}", (r, g, b)

    # Structured columns matching in-game Character Creation order
    col_defs: List[List[Tuple[str, List[Tuple[str, Any, Optional[Tuple[int, int, int]]]]]]] = [
        [
            ("FACE TEMPLATE", [
                ("Bone Structure", s["face_template"]["structure"], None),
                ("Form Emphasis", s["face_template"]["emphasis"], None),
                ("Apparent Age", s["face_template"]["age"], None),
                ("Facial Aesthetic", s["face_template"]["aesthetic"], None),
            ]),
            ("FACIAL BALANCE", [
                ("Nose Size", s["face_balance"]["size"], None),
                ("Nose/Forehead Ratio", s["face_balance"]["ratio"], None),
                ("Face Protrusion", s["face_balance"]["protrusion"], None),
                ("Vert. Face Ratio", s["face_balance"]["vert"], None),
                ("Facial Feature Slant", s["face_balance"]["slant"], None),
                ("Horiz. Face Ratio", s["face_balance"]["horiz"], None),
            ]),
            ("FOREHEAD / GLABELLA", [
                ("Forehead Depth", s["forehead"]["depth"], None),
                ("Forehead Protrusion", s["forehead"]["protrusion"], None),
                ("Nose Bridge Height", s["forehead"]["height"], None),
                ("Bridge Protrusion 1", s["forehead"]["prot1"], None),
                ("Bridge Protrusion 2", s["forehead"]["prot2"], None),
                ("Nose Bridge Width", s["forehead"]["width"], None),
            ]),
            ("BROW RIDGE & EYES", [
                ("Brow Ridge Height", s["brow_ridge"]["height"], None),
                ("Inner Brow Ridge", s["brow_ridge"]["inner"], None),
                ("Outer Brow Ridge", s["brow_ridge"]["outer"], None),
                ("Eye Position", s["eyes"]["position"], None),
                ("Eye Size", s["eyes"]["size"], None),
                ("Eye Slant", s["eyes"]["slant"], None),
                ("Eye Spacing", s["eyes"]["spacing"], None),
            ]),
        ],
        [
            ("NOSE RIDGE & NOSTRILS", [
                ("Nose Ridge Depth", s["nose_ridge"]["depth"], None),
                ("Nose Ridge Length", s["nose_ridge"]["length"], None),
                ("Nose Position", s["nose_ridge"]["position"], None),
                ("Nose Tip Height", s["nose_ridge"]["tip_height"], None),
                ("Nose Protrusion", s["nose_ridge"]["protrusion"], None),
                ("Nose Height", s["nose_ridge"]["height"], None),
                ("Nose Slant", s["nose_ridge"]["slant"], None),
                ("Nostril Slant", s["nostrils"]["slant"], None),
                ("Nostril Size", s["nostrils"]["size"], None),
                ("Nostril Width", s["nostrils"]["width"], None),
            ]),
            ("CHEEKS & LIPS", [
                ("Cheekbone Height", s["cheeks"]["height"], None),
                ("Cheekbone Depth", s["cheeks"]["depth"], None),
                ("Cheekbone Width", s["cheeks"]["width"], None),
                ("Cheekbone Protrusion", s["cheeks"]["protrusion"], None),
                ("Cheeks", s["cheeks"]["cheeks"], None),
                ("Lip Shape", s["lips"]["shape"], None),
                ("Mouth Expression", s["lips"]["expression"], None),
                ("Lip Fullness", s["lips"]["fullness"], None),
                ("Lip Size", s["lips"]["size"], None),
                ("Lip Protrusion", s["lips"]["protrusion"], None),
                ("Lip Thickness", s["lips"]["thickness"], None),
            ]),
        ],
        [
            ("MOUTH", [
                ("Mouth Protrusion", s["mouth"]["protrusion"], None),
                ("Mouth Slant", s["mouth"]["slant"], None),
                ("Occlusion", s["mouth"]["occlusion"], None),
                ("Mouth Position", s["mouth"]["position"], None),
                ("Mouth Width", s["mouth"]["width"], None),
                ("Mouth-Chin Distance", s["mouth"]["distance"], None),
            ]),
            ("CHIN & JAW", [
                ("Chin Tip Position", s["chin"]["tip"], None),
                ("Chin Length", s["chin"]["length"], None),
                ("Chin Protrusion", s["chin"]["protrusion"], None),
                ("Chin Depth", s["chin"]["depth"], None),
                ("Chin Size", s["chin"]["size"], None),
                ("Chin Height", s["chin"]["height"], None),
                ("Chin Width", s["chin"]["width"], None),
                ("Jaw Protrusion", s["jaw"]["protrusion"], None),
                ("Jaw Width", s["jaw"]["width"], None),
                ("Lower Jaw", s["jaw"]["lower"], None),
                ("Jaw Contour", s["jaw"]["contour"], None),
            ]),
            ("BODY", [
                ("Head", s["body"]["head"], None),
                ("Chest", s["body"]["chest"], None),
                ("Abdomen", s["body"]["abdomen"], None),
                ("Arms", s["body"]["arms"], None),
                ("Legs", s["body"]["legs"], None),
                ("Body Hair", s["body"]["body_hair"], None),
            ]),
        ],
        [
            ("HAIR & FACIAL HAIR", [
                ("Hair Style", s["hair"]["hair"], None),
                ("Hair Color", *_rgb_str(s["hair"], "hair_r", "hair_g", "hair_b")),
                ("Luster / Roots / White", f"{s['hair']['luster']} / {s['hair']['roots']} / {s['hair']['white']}", None),
                ("Eyebrows", s["eyebrows"]["brow"], None),
                ("Brow Color", *_rgb_str(s["eyebrows"], "brow_r", "brow_g", "brow_b")),
                ("Beard / Stubble", f"{s['facial_hair']['beard']} / {s['facial_hair']['stubble']}", None),
                ("Beard Color", *_rgb_str(s["facial_hair"], "beard_r", "beard_g", "beard_b")),
                ("Eyelashes", s["eyelashes"]["lashes"], None),
            ]),
            ("EYES", [
                ("R Iris Size / Pos", f"{s['right_eye']['iris_size']} / {s['right_eye']['position']}", None),
                ("R Iris Color", *_rgb_str(s["right_eye"], "iris_r", "iris_g", "iris_b")),
                ("L Iris Size / Pos", f"{s['left_eye']['iris_size']} / {s['left_eye']['position']}", None),
                ("L Iris Color", *_rgb_str(s["left_eye"], "iris_r", "iris_g", "iris_b")),
            ]),
            ("SKIN & COSMETICS", [
                ("Skin Color", *_rgb_str(s["skin_color"], "skin_r", "skin_g", "skin_b")),
                ("Pores / Luster", f"{s['skin_features']['pores']} / {s['skin_features']['luster']}", None),
                ("Dark Circles", s["skin_features"]["dark_circles"], (s["skin_features"]["dark_circles_r"], s["skin_features"]["dark_circles_g"], s["skin_features"]["dark_circles_b"])),
                ("Eyeliner / Cheeks", f"{s['cosmetics']['eyeliner']} / {s['cosmetics']['cheeks']}", None),
                ("Shadow Up / Low", f"{s['cosmetics']['upper']} / {s['cosmetics']['lower']}", None),
                ("Lipstick", s["cosmetics"]["lipstick"], (s["cosmetics"]["lipstick_r"], s["cosmetics"]["lipstick_g"], s["cosmetics"]["lipstick_b"])),
                ("Tattoo / Eyepatch", f"{s['tattoo_mark_eyepatch']['tattoo']} / {s['tattoo_mark_eyepatch']['eyepatch']}", None),
            ]),
        ],
    ]

    avail_w = (W - 40) - left_x
    col_gap = 20
    col_w = (avail_w - col_gap * (len(col_defs) - 1)) // len(col_defs)

    for ci, sections in enumerate(col_defs):
        cx = left_x + ci * (col_w + col_gap)
        cy = 118
        for sec_title, rows in sections:
            draw.rectangle([cx, cy, cx + col_w, cy + 24], fill=(30, 26, 19), outline=(111, 98, 73), width=1)
            draw.text((cx + 8, cy + 4), sec_title, fill=(230, 198, 120), font=f_sec)
            cy += 28
            for lbl, val, swatch in rows:
                draw.text((cx + 6, cy), str(lbl), fill=(180, 171, 152), font=f_row)
                vstr = str(val)
                vx = cx + col_w - 8 - len(vstr) * 7
                if swatch is not None:
                    sx = cx + col_w - 22
                    draw.rectangle([sx, cy + 2, sx + 14, cy + 14], fill=swatch, outline=(191, 169, 122), width=1)
                    vx = sx - 8 - len(vstr) * 7
                draw.text((max(cx + col_w // 2, vx), cy), vstr, fill=(245, 238, 219), font=f_row)
                cy += 21
            cy += 12

    # Footer
    code_str = encode_offline_share_code(s)
    draw.line([(40, H - 52), (W - 40, H - 52)], fill=(111, 98, 73), width=1)
    draw.text((40, H - 40), f"Share Code: {code_str[:96]}{'...' if len(code_str) > 96 else ''}", fill=(150, 140, 120), font=f_row)

    out_buf = io.BytesIO()
    img.save(out_buf, format="PNG", optimize=True)
    return out_buf.getvalue()
