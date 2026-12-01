"""Offline 3D kinematics extractor for ELDEN RING Reforged moveset sweeps & dead-angles.

Parses:
  - ERR regulation.bin (EquipParamWeapon, BehaviorParam_PC, AtkParam_Pc)
  - ERR mod/chr/c0000.anibnd.dcx (Skeleton.hkx + all ERR *.tae files)
  - ERR mod/chr/c0000_a7x.anibnd.dcx + base/DLC c0000_a*.anibnd.dcx (.hkx spline animations)
  - Parts FLVER2 dummy polygons (100/110/120) for real weapon lengths

Outputs compact err_moveset_sweeps.json.gz for the Sweeps tab in ERR AR Calculator.
"""

from __future__ import annotations

import gzip
import json
import math
import os
import re
import struct
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SB_DIR = r"C:\Users\kenne\Desktop\Smithbox_2_1_2_2016_02_16_a"
ER_GAME_DIR = r"E:\Program Files (x86)\Steam\steamapps\common\ELDEN RING\Game"
ERR_ROOT = r"C:\Elden Ring Modded\Convergence\2\EldenRingReforgedv2.3.9.1\ERR_v2.3.10.1"
REG_PATH = os.path.join(ERR_ROOT, "mod", "regulation.bin")
ERR_CHR_DIR = os.path.join(ERR_ROOT, "mod", "chr")
ERR_PARTS_DIR = os.path.join(ERR_ROOT, "mod", "parts")
DEFS_DIR = os.path.join(SB_DIR, "Assets", "PARAM", "ER", "Defs")
WEP_DATA_PATH = os.path.join(SCRIPT_DIR, "err_weapon_data.json.gz")
OUT_PATH = os.path.join(SCRIPT_DIR, "err_moveset_sweeps.json.gz")
ANIM3D_OUT_PATH = os.path.join(SCRIPT_DIR, "err_moveset_anims3d.bin.gz")

ANIM3D_BONES: List[str] = [
    "Master", "RootPos", "Pelvis", "RootRotY", "RootRotXZ",
    "Spine", "Spine1", "Spine2", "Collar", "Neck", "Head",
    "L_Clavicle", "L_Shoulder", "L_ShoulderArmor", "L_UpperArm", "L_UpArmTwist", "L_UpArmTwist1",
    "L_Elbow", "L_Forearm", "L_ForeArmTwist", "L_ForeArmTwist1", "L_Hand", "L_Weapon", "L_Shield",
    "R_Clavicle", "R_Shoulder", "R_ShoulderArmor", "R_UpperArm", "R_UpArmTwist", "R_UpArmTwist1",
    "R_Elbow", "R_Forearm", "R_ForeArmTwist", "R_ForeArmTwist1", "R_Hand", "R_Weapon", "R_Shield",
    "L_Hip", "L_Thigh", "L_ThighTwist", "L_ThighTwist1", "L_Knee", "L_Calf", "L_CalfTwist", "L_CalfTwist1", "L_Foot", "L_Toe0",
    "R_Hip", "R_Thigh", "R_ThighTwist", "R_ThighTwist1", "R_Knee", "R_Calf", "R_CalfTwist", "R_CalfTwist1", "R_Foot", "R_Toe0",
    "Pelvis_Mantle", "Spine_Mantle", "Spine1_Mantle", "Spine2_Mantle",
    "L_Pectoral", "R_Pectoral", "L_Axilla", "R_Axilla",
]
TRANS_BONE_NAMES: Tuple[str, ...] = ("Master", "RootPos", "Pelvis", "R_Weapon", "L_Weapon")

IDLE_HKX_NAME = "a000_000000.hkx"
DAMAGE_REACTION_CLIPS: Dict[int, str] = {
    0: "a000_005002.hkx",   # Micro Flinch (DamageSmallFront)
    1: "a000_005102.hkx",   # Light Stagger (DamageMiddleFront)
    2: "a000_005202.hkx",   # Medium Stagger (DamageLargeFront)
    3: "a000_005300.hkx",   # Heavy Stagger (DamageLv3_LargeFront_Front)
    4: "a000_005450.hkx",   # Pancake / Knockdown (DamageLv4_ExLargeFront)
    5: "a000_005500.hkx",   # Pushback (DamageLv5_PushFront)
    6: "a000_005700.hkx",   # Fling / Knockback (DamageLv6_Fling)
    7: "a000_005410.hkx",   # Blowback / Knockdown (DamageLv7_SmallBlowBack)
    8: "a000_005352.hkx",   # Ultra Stagger (DamageLarge2Front)
    9: "a000_005710.hkx",   # Launch / Uppercut (DamageLv9_Upper)
    10: "a000_005002.hkx",  # Light Flinch
    11: "a000_005600.hkx",  # Heavy Blowback (DamageLv11_BreathFront)
}

os.environ["PATH"] = f"{ER_GAME_DIR};{SB_DIR};{os.environ.get('PATH', '')}"
os.chdir(SB_DIR)

from pythonnet import load  # noqa: E402

load("coreclr")
import clr  # noqa: E402

for _dll in (
    "Andre.Core.dll",
    "Andre.Formats.dll",
    "Andre.IO.dll",
    "ZstdNet.dll",
    "Andre.SoulsFormats.dll",
    "Havok.HKLib.dll",
    "Havok.HKLib.Serialization.dll",
):
    clr.AddReference(os.path.join(SB_DIR, _dll))

from Andre.Core import Game  # noqa: E402
from Andre.IO.VFS import ArchiveBinderVirtualFileSystem  # noqa: E402
import HKLib.Serialization.hk2018.Binary as HKBin  # noqa: E402
from SoulsFormats import BND4Reader, DCX, FLVER2, FMG, FXR3, PARAM, PARAMDEF, SFUtil, SoulsFile, TAE  # noqa: E402
import System.IO as SIO  # noqa: E402


# Standard player moveset animation IDs to inspect per (wepmotionCategory, spAtkcategory)
MOVESET_ANIMS: List[Tuple[int, str, str]] = [
    # 1H (AttackRight* / Jump_LandAttack_*_Right)
    (30000, "1H", "1H R1 #1"),
    (30010, "1H", "1H R1 #2"),
    (30020, "1H", "1H R1 #3"),
    (30030, "1H", "1H R1 #4"),
    (30500, "1H", "1H R2 #1"),
    (30505, "1H", "1H Charged R2 #1"),
    (30510, "1H", "1H R2 #2"),
    (30515, "1H", "1H Charged R2 #2"),
    (30200, "1H", "1H Running R1"),
    (30210, "1H", "1H Running R2"),
    (30300, "1H", "1H Roll / Crouch R1"),
    (30400, "1H", "1H Backstep R1"),
    (30700, "1H", "1H Guard Counter"),
    (31070, "1H", "1H Jump R1"),
    (31270, "1H", "1H Jump R2"),
    # 2H (AttackBoth* / Jump_LandAttack_*_Both)
    (32000, "2H", "2H R1 #1"),
    (32010, "2H", "2H R1 #2"),
    (32020, "2H", "2H R1 #3"),
    (32030, "2H", "2H R1 #4"),
    (32500, "2H", "2H R2 #1"),
    (32505, "2H", "2H Charged R2 #1"),
    (32510, "2H", "2H R2 #2"),
    (32515, "2H", "2H Charged R2 #2"),
    (32200, "2H", "2H Running R1"),
    (32210, "2H", "2H Running R2"),
    (32300, "2H", "2H Roll / Crouch R1"),
    (32400, "2H", "2H Backstep R1"),
    (32700, "2H", "2H Guard Counter"),
    (33070, "2H", "2H Jump R1"),
    (33270, "2H", "2H Jump R2"),
    # Dual / Powerstance (AttackBothLeft* / AttackDual*)
    (34000, "Dual", "Dual L1 #1"),
    (34010, "Dual", "Dual L1 #2"),
    (34020, "Dual", "Dual L1 #3"),
    (34200, "Dual", "Dual Running L1"),
    (34300, "Dual", "Dual Roll / Crouch L1"),
    (34400, "Dual", "Dual Backstep L1"),
    (34570, "Dual", "Dual Jump L1"),
]

# Ranged / spellcasting-only classes that have no standard melee movesets
SKIP_WEAPON_TYPES = {50, 51, 53, 55, 56, 57, 61}

# Exact EquipParamGem canMountWep_* field -> EquipParamWeapon weaponType ID(s)
CAN_MOUNT_TO_WT: Dict[str, Tuple[int, ...]] = {
    "canMountWep_Dagger": (1,),
    "canMountWep_SwordNormal": (3,),
    "canMountWep_SwordLarge": (5,),
    "canMountWep_SwordGigantic": (7,),
    "canMountWep_SaberNormal": (9,),
    "canMountWep_SaberLarge": (11,),
    "canMountWep_katana": (13,),
    "canMountWep_SwordDoubleEdge": (14,),
    "canMountWep_SwordPierce": (15,),
    "canMountWep_RapierHeavy": (16,),
    "canMountWep_AxeNormal": (17,),
    "canMountWep_AxeLarge": (19,),
    "canMountWep_HammerNormal": (21,),
    "canMountWep_HammerLarge": (23,),
    "canMountWep_Flail": (24,),
    "canMountWep_SpearNormal": (25,),
    "canMountWep_SpearLarge": (28,),
    "canMountWep_SpearHeavy": (28,),
    "canMountWep_SpearAxe": (29,),
    "canMountWep_Sickle": (31,),
    "canMountWep_Knuckle": (33, 35),
    "canMountWep_Claw": (37,),
    "canMountWep_Whip": (39,),
    "canMountWep_AxhammerLarge": (41,),
    "canMountWep_BowSmall": (50,),
    "canMountWep_BowNormal": (51,),
    "canMountWep_BowLarge": (53,),
    "canMountWep_ClossBow": (55,),
    "canMountWep_Ballista": (56,),
    "canMountWep_Staff": (57,),
    "canMountWep_Sorcery": (27, 59),
    "canMountWep_Talisman": (61,),
    "canMountWep_ShieldSmall": (65,),
    "canMountWep_ShieldNormal": (67,),
    "canMountWep_ShieldLarge": (69,),
    "canMountWep_Torch": (87,),
    "canMountWep_HandToHand": (88,),
    "canMountWep_PerfumeBottle": (89,),
    "canMountWep_ThrustingShield": (90,),
    "canMountWep_ThrowingWeapon": (91,),
    "canMountWep_ReverseHandSword": (92,),
    "canMountWep_LightGreatsword": (93,),
    "canMountWep_GreatKatana": (94,),
    "canMountWep_BeastClaw": (95,),
}

AOW_STAGE_LABELS: Dict[int, str] = {
    40000: "L2",
    40010: "L2 Follow-up #2",
    40020: "L2 Follow-up #3",
    40030: "L2 Follow-up #4",
    40050: "Stance Ready",
    40060: "Stance R1",
    40070: "Stance R2",
    40080: "Stance R1 #2",
    40090: "Stance R2 #2",
    40200: "L2 (Heavy)",
    40210: "L2 Follow-up #2 (Heavy)",
    40220: "L2 Follow-up #3 (Heavy)",
    40300: "L2 (Large)",
    40310: "L2 Follow-up #2 (Large)",
    40320: "L2 Follow-up #3 (Large)",
    41000: "L2 Alt",
    41010: "L2 Alt Follow-up",
    42000: "L2 Spin",
    42400: "L2 (Colossal)",
    42410: "L2 Follow-up #2 (Colossal)",
    44000: "L2 (Twinblade)",
    44200: "L2 (Spear)",
    46000: "2H L2",
    46010: "2H L2 Follow-up #2",
    46020: "2H L2 Follow-up #3",
    46060: "2H Stance R1",
    46070: "2H Stance R2",
}

AOW_BUFFED_R2_LABELS: Dict[int, str] = {
    30640: "Buffed R2 #1",
    30645: "Buffed Charged R2 #1",
    30650: "Buffed R2 #2",
    30655: "Buffed Charged R2 #2",
    32640: "2H Buffed R2 #1",
    32645: "2H Buffed Charged R2 #1",
    32650: "2H Buffed R2 #2",
    32655: "2H Buffed Charged R2 #2",
}

CLASS_DEFAULT_LENGTHS: Dict[str, float] = {
    "Dagger": 0.72,
    "Straight Sword": 1.12,
    "Greatsword": 1.48,
    "Colossal Sword": 1.95,
    "Curved Sword": 1.05,
    "Curved Greatsword": 1.55,
    "Katana": 1.38,
    "Twinblade": 1.18,
    "Thrusting Sword": 1.24,
    "Heavy Thrusting Sword": 1.60,
    "Axe": 1.00,
    "Greataxe": 1.48,
    "Hammer": 0.96,
    "Great Hammer": 1.50,
    "Flail": 1.02,
    "Spear": 1.72,
    "Great Spear": 2.05,
    "Halberd": 1.85,
    "Reaper": 1.62,
    "Fist": 0.50,
    "Claw": 0.56,
    "Whip": 2.20,
    "Colossal Weapon": 1.78,
    "Small Shield": 0.55,
    "Medium Shield": 0.65,
    "Greatshield": 0.80,
    "Torch": 0.92,
    "Hand-to-Hand": 0.50,
    "Perfume Bottle": 0.55,
    "Thrusting Shield": 1.05,
    "Throwing Blade": 0.68,
    "Backhand Blade": 0.96,
    "Light Greatsword": 1.36,
    "Great Katana": 1.72,
    "Beast Claw": 0.62,
    "Weapon Catalyst": 1.15,
    "Dual Catalyst": 0.85,
}


def qmul(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def qrot(q: Tuple[float, float, float, float], v: Tuple[float, float, float]):
    qx, qy, qz, qw = q
    vx, vy, vz = v
    tx = 2.0 * (qy * vz - qz * vy)
    ty = 2.0 * (qz * vx - qx * vz)
    tz = 2.0 * (qx * vy - qy * vx)
    return (
        vx + qw * tx + (qy * tz - qz * ty),
        vy + qw * ty + (qz * tx - qx * tz),
        vz + qw * tz + (qx * ty - qy * tx),
    )


def decode_quat32(raw: bytes, o: int) -> Tuple[float, float, float, float]:
    val = struct.unpack_from("<I", raw, o)[0]
    mask = (1 << 10) - 1
    c_val = math.sqrt(2.0) / 1023.0
    a = ((val & mask) - 511.5) * c_val
    b = (((val >> 10) & mask) - 511.5) * c_val
    c = (((val >> 20) & mask) - 511.5) * c_val
    shift = (val >> 30) & 3
    d = math.sqrt(max(0.0, 1.0 - (a * a + b * b + c * c)))
    if shift == 0:
        q = (d, a, b, c)
    elif shift == 1:
        q = (a, d, b, c)
    elif shift == 2:
        q = (a, b, d, c)
    else:
        q = (a, b, c, d)
    n = math.sqrt(sum(v * v for v in q)) or 1.0
    return (q[0] / n, q[1] / n, q[2] / n, q[3] / n)


def decode_quat40(raw: bytes, o: int) -> Tuple[float, float, float, float]:
    val = raw[o] | (raw[o + 1] << 8) | (raw[o + 2] << 16) | (raw[o + 3] << 24) | (raw[o + 4] << 32)
    scale = math.sqrt(2.0) / 4095.0
    a = ((val & 0xFFF) - 2047.5) * scale
    b = (((val >> 12) & 0xFFF) - 2047.5) * scale
    c = (((val >> 24) & 0xFFF) - 2047.5) * scale
    shift = (val >> 36) & 3
    sign = -1.0 if ((val >> 38) & 1) else 1.0
    d = sign * math.sqrt(max(0.0, 1.0 - (a * a + b * b + c * c)))
    if shift == 0:
        q = (d, a, b, c)
    elif shift == 1:
        q = (a, d, b, c)
    elif shift == 2:
        q = (a, b, d, c)
    else:
        q = (a, b, c, d)
    n = math.sqrt(sum(v * v for v in q)) or 1.0
    return (q[0] / n, q[1] / n, q[2] / n, q[3] / n)


def decode_quat48(raw: bytes, o: int) -> Tuple[float, float, float, float]:
    x, y, z = struct.unpack_from("<HHH", raw, o)
    shift = ((y >> 15) << 1) | (x >> 15)
    sign = -1.0 if (z >> 15) else 1.0
    scale = math.sqrt(2.0) / 32767.0
    a = ((x & 0x7FFF) - 16383.5) * scale
    b = ((y & 0x7FFF) - 16383.5) * scale
    c = ((z & 0x7FFF) - 16383.5) * scale
    d = sign * math.sqrt(max(0.0, 1.0 - (a * a + b * b + c * c)))
    if shift == 0:
        q = (d, a, b, c)
    elif shift == 1:
        q = (a, d, b, c)
    elif shift == 2:
        q = (a, b, d, c)
    else:
        q = (a, b, c, d)
    n = math.sqrt(sum(v * v for v in q)) or 1.0
    return (q[0] / n, q[1] / n, q[2] / n, q[3] / n)


def bspline_eval(knots: List[int], deg: int, ctrl: List[Tuple[float, ...]], u: float):
    nc = len(ctrl)
    if nc == 1 or u <= knots[deg]:
        return ctrl[0]
    if u >= knots[nc]:
        return ctrl[-1]
    span = deg
    for i in range(deg, nc):
        if knots[i] <= u < knots[i + 1]:
            span = i
            break
    n_basis = [0.0] * (deg + 1)
    n_basis[0] = 1.0
    for j in range(1, deg + 1):
        saved = 0.0
        for r in range(j):
            den = knots[span + r + 1] - knots[span + r + 1 - j]
            term = n_basis[r] / den if den else 0.0
            n_basis[r] = saved + (knots[span + r + 1] - u) * term
            saved = (u - knots[span + r + 1 - j]) * term
        n_basis[j] = saved
    dim = len(ctrl[0])
    res = [0.0] * dim
    for j in range(deg + 1):
        c = ctrl[span - deg + j]
        w = n_basis[j]
        for d in range(dim):
            res[d] += w * c[d]
    return tuple(res)


class DecodedSplineAnim:
    __slots__ = ("num_frames", "num_tracks", "num_blocks", "max_fpb", "duration", "frame_dur", "track_to_bone", "blocks")

    def __init__(self, an, bd):
        at = an.GetType()
        bt = bd.GetType()
        self.num_frames = int(at.GetField("m_numFrames").GetValue(an))
        self.num_tracks = int(at.GetField("m_numberOfTransformTracks").GetValue(an))
        self.num_blocks = int(at.GetField("m_numBlocks").GetValue(an))
        self.max_fpb = int(at.GetField("m_maxFramesPerBlock").GetValue(an))
        self.duration = float(at.GetField("m_duration").GetValue(an))
        self.frame_dur = float(at.GetField("m_frameDuration").GetValue(an))
        block_offs = [int(x) for x in at.GetField("m_blockOffsets").GetValue(an)]
        rd = bytes(at.GetField("m_data").GetValue(an))
        t2b = [int(x) for x in bt.GetField("m_transformTrackToBoneIndices").GetValue(bd)]
        self.track_to_bone = {b: i for i, b in enumerate(t2b)}
        self.blocks = [self._parse_block(rd, off) for off in block_offs]

    def _parse_block(self, rd: bytes, off: int):
        al4 = lambda o: (o + 3) & ~3
        ntr = self.num_tracks
        masks = [(rd[off + 4 * i], rd[off + 4 * i + 1], rd[off + 4 * i + 2], rd[off + 4 * i + 3]) for i in range(ntr)]
        off += 4 * ntr
        tp = []
        tr = []
        for q, tm, rm, sm in masks:
            pq = q & 3
            rq = (q >> 2) & 0xF
            sq = (q >> 6) & 3

            if tm & 0x70:
                ni = struct.unpack_from("<H", rd, off)[0] + 1
                dg = rd[off + 2]
                off += 3
                kn = list(rd[off : off + ni + dg + 1])
                off = al4(off + ni + dg + 1)
                mn = [0.0, 0.0, 0.0]
                mx = [0.0, 0.0, 0.0]
                st = [0.0, 0.0, 0.0]
                for ax in range(3):
                    if tm & (1 << (4 + ax)):
                        mn[ax], mx[ax] = struct.unpack_from("<ff", rd, off)
                        off += 8
                    elif tm & (1 << ax):
                        st[ax] = struct.unpack_from("<f", rd, off)[0]
                        off += 4
                ctrl = []
                for _ in range(ni):
                    pt = [0.0, 0.0, 0.0]
                    for ax in range(3):
                        if tm & (1 << (4 + ax)):
                            if pq == 0:
                                v = rd[off]
                                off += 1
                                pt[ax] = mn[ax] + (mx[ax] - mn[ax]) * (v / 255.0)
                            else:
                                v = struct.unpack_from("<H", rd, off)[0]
                                off += 2
                                pt[ax] = mn[ax] + (mx[ax] - mn[ax]) * (v / 65535.0)
                        else:
                            pt[ax] = st[ax]
                    ctrl.append(tuple(pt))
                off = al4(off)
                tp.append(("s", kn, dg, ctrl))
            elif tm & 0x07:
                pt = [0.0, 0.0, 0.0]
                for ax in range(3):
                    if tm & (1 << ax):
                        pt[ax] = struct.unpack_from("<f", rd, off)[0]
                        off += 4
                off = al4(off)
                tp.append(("c", tuple(pt)))
            else:
                tp.append(("i",))

            def read_q(o: int):
                if rq == 1:
                    return decode_quat40(rd, o), o + 5
                if rq == 2:
                    return decode_quat48(rd, o), o + 6
                if rq == 0:
                    return decode_quat32(rd, o), o + 4
                raise ValueError(f"Unsupported Havok rot quantization {rq}")

            if rm & 0xF0:
                ni = struct.unpack_from("<H", rd, off)[0] + 1
                dg = rd[off + 2]
                off += 3
                kn = list(rd[off : off + ni + dg + 1])
                off += ni + dg + 1
                if rq == 2:
                    off = (off + 1) & ~1
                elif rq == 0:
                    off = al4(off)
                ctrl = []
                for _ in range(ni):
                    qv, off = read_q(off)
                    ctrl.append(qv)
                off = al4(off)
                tr.append(("s", kn, dg, ctrl))
            elif rm & 0x0F:
                if rq == 2:
                    off = (off + 1) & ~1
                elif rq == 0:
                    off = al4(off)
                qv, off = read_q(off)
                off = al4(off)
                tr.append(("c", qv))
            else:
                tr.append(("i",))

            if sm & 0x70:
                ni = struct.unpack_from("<H", rd, off)[0] + 1
                dg = rd[off + 2]
                off += 3
                off = al4(off + ni + dg + 1)
                dc = 0
                for ax in range(3):
                    if sm & (1 << (4 + ax)):
                        off += 8
                        dc += 1
                    elif sm & (1 << ax):
                        off += 4
                off = al4(off + ni * dc * (1 if sq == 0 else 2))
            elif sm & 0x07:
                for ax in range(3):
                    if sm & (1 << ax):
                        off += 4
                off = al4(off)
        return tp, tr

    def eval_chain_world(self, chain: List[int], ref_t, ref_r, t_sec: float):
        u_total = max(0.0, t_sec / (self.frame_dur or (1.0 / 30.0)))
        if self.num_blocks <= 1:
            blk_idx = 0
            u = u_total
        else:
            step = max(1, self.max_fpb - 1)
            blk_idx = min(self.num_blocks - 1, int(u_total // step))
            u = u_total - blk_idx * step
        tp, tr = self.blocks[blk_idx]
        wt = (0.0, 0.0, 0.0)
        wr = (0.0, 0.0, 0.0, 1.0)
        for b in chain:
            i = self.track_to_bone.get(b)
            if i is not None:
                ps = tp[i]
                rs = tr[i]
                lt = bspline_eval(ps[1], ps[2], ps[3], u) if ps[0] == "s" else (ps[1] if ps[0] == "c" else ref_t[b])
                if rs[0] == "s":
                    lr = bspline_eval(rs[1], rs[2], rs[3], u)
                    n = math.sqrt(lr[0] * lr[0] + lr[1] * lr[1] + lr[2] * lr[2] + lr[3] * lr[3]) or 1.0
                    lr = (lr[0] / n, lr[1] / n, lr[2] / n, lr[3] / n)
                elif rs[0] == "c":
                    lr = rs[1]
                else:
                    lr = ref_r[b]
            else:
                lt, lr = ref_t[b], ref_r[b]
            rt = qrot(wr, lt)
            wt = (wt[0] + rt[0], wt[1] + rt[1], wt[2] + rt[2])
            wr = qmul(wr, lr)
        return wt, wr

    def eval_bones_local(self, bone_indices: Sequence[int], ref_t, ref_r, t_sec: float):
        u_total = max(0.0, t_sec / (self.frame_dur or (1.0 / 30.0)))
        if self.num_blocks <= 1:
            blk_idx = 0
            u = u_total
        else:
            step = max(1, self.max_fpb - 1)
            blk_idx = min(self.num_blocks - 1, int(u_total // step))
            u = u_total - blk_idx * step
        tp, tr = self.blocks[blk_idx]
        ts = []
        rs = []
        for b in bone_indices:
            i = self.track_to_bone.get(b)
            if i is not None:
                ps = tp[i]
                rq = tr[i]
                lt = bspline_eval(ps[1], ps[2], ps[3], u) if ps[0] == "s" else (ps[1] if ps[0] == "c" else ref_t[b])
                if rq[0] == "s":
                    lr = bspline_eval(rq[1], rq[2], rq[3], u)
                    n = math.sqrt(lr[0] * lr[0] + lr[1] * lr[1] + lr[2] * lr[2] + lr[3] * lr[3]) or 1.0
                    lr = (lr[0] / n, lr[1] / n, lr[2] / n, lr[3] / n)
                elif rq[0] == "c":
                    lr = rq[1]
                else:
                    lr = ref_r[b]
            else:
                lt, lr = ref_t[b], ref_r[b]
            ts.append(lt)
            rs.append(lr)
        return ts, rs


def seg_point_dist(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> float:
    vx = bx - ax
    vy = by - ay
    d2 = vx * vx + vy * vy
    if d2 <= 1e-8:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / d2))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def wrap_deg(a: float) -> float:
    return ((a + 180.0) % 360.0) - 180.0


def evaluate_dead_angle(
    frames: List[List[float]],
    frames_l: Optional[List[List[float]]],
    startup_f: int,
    hit_r: float,
    spacing_ratio: float = 0.78,
):
    """Evaluate earliest-hit turn angle for sampled 60fps blade frames."""
    enemy_r = 0.30
    thresh = hit_r + enemy_r
    solid_margin = min(0.10, hit_r * 0.25)
    all_pts = frames + (frames_l or [])
    max_reach = max(max(math.hypot(fr[2], fr[3]) for fr in all_pts), 0.75)
    d_target = max(0.75, min(max_reach * spacing_ratio, max_reach - 0.10))

    def hits_at(pt_list, t_r: float, t_f: float) -> Optional[int]:
        for idx, fr in enumerate(pt_list):
            if seg_point_dist(fr[0], fr[1], fr[2], fr[3], t_r, t_f) <= thresh:
                return idx
        return None

    def earliest_idx(t_r: float, t_f: float) -> Optional[int]:
        i1 = hits_at(frames, t_r, t_f)
        i2 = hits_at(frames_l, t_r, t_f) if frames_l else None
        if i1 is None:
            return i2
        if i2 is None:
            return i1
        return min(i1, i2)

    s_idx = earliest_idx(0.0, d_target)
    if s_idx is None:
        d_target = max(0.60, max_reach * 0.62)
        s_idx = earliest_idx(0.0, d_target)
    if s_idx is None:
        # Try tight point-blank contact if blade barely touches straight
        d_target = max(0.50, max_reach * 0.48)
        s_idx = earliest_idx(0.0, d_target)

    best_idx = s_idx
    best_theta = 0
    if s_idx is not None:
        d_straight = seg_point_dist(frames[s_idx][0], frames[s_idx][1], frames[s_idx][2], frames[s_idx][3], 0.0, d_target)
        if frames_l and s_idx < len(frames_l):
            d_straight = min(d_straight, seg_point_dist(frames_l[s_idx][0], frames_l[s_idx][1], frames_l[s_idx][2], frames_l[s_idx][3], 0.0, d_target))
        best_dist = d_straight
        for th in range(-120, 122, 2):
            rad = math.radians(th)
            # Turn Left by +th => forward target shifts to +Right in character coords
            tr_p = d_target * math.sin(rad)
            tf_p = d_target * math.cos(rad)
            hi = earliest_idx(tr_p, tf_p)
            if hi is not None:
                fr = frames[hi]
                d_seg = seg_point_dist(fr[0], fr[1], fr[2], fr[3], tr_p, tf_p)
                if frames_l and hi < len(frames_l):
                    frl = frames_l[hi]
                    d_seg = min(d_seg, seg_point_dist(frl[0], frl[1], frl[2], frl[3], tr_p, tf_p))
                better = False
                if hi < best_idx:
                    better = True
                elif hi == best_idx:
                    cur_solid = d_seg <= thresh - solid_margin
                    best_solid = best_dist <= thresh - solid_margin
                    if cur_solid and not best_solid:
                        better = True
                    elif cur_solid and best_solid:
                        better = abs(th) < abs(best_theta) or (abs(th) == abs(best_theta) and d_seg < best_dist)
                    elif not cur_solid and not best_solid:
                        better = d_seg < best_dist - 1e-4 or (abs(d_seg - best_dist) <= 1e-4 and abs(th) < abs(best_theta))
                if better:
                    best_idx = hi
                    best_theta = th
                    best_dist = d_seg

    if s_idx is None or best_idx is None:
        frames_saved = 0
        straight_f = startup_f
        best_f = startup_f
        turn_dir = "Straight"
        turn_deg = 0
    else:
        frames_saved = max(0, s_idx - best_idx)
        straight_f = startup_f + s_idx
        best_f = startup_f + best_idx
        if frames_saved >= 1 and abs(best_theta) >= 8:
            turn_dir = "Left" if best_theta > 0 else "Right"
            turn_deg = abs(best_theta)
        else:
            frames_saved = 0
            best_f = straight_f
            turn_dir = "Straight"
            turn_deg = 0

    # Sweep arc summary from primary blade
    angs = [math.degrees(math.atan2(fr[2], fr[3])) for fr in frames]
    unwrapped = [angs[0]]
    for a in angs[1:]:
        unwrapped.append(unwrapped[-1] + wrap_deg(a - unwrapped[-1]))
    net_delta = unwrapped[-1] - unwrapped[0]
    span_deg = round(max(unwrapped) - min(unwrapped))
    up_span = max(fr[4] for fr in frames) - min(fr[4] for fr in frames)
    lat_span = max(fr[2] for fr in frames) - min(fr[2] for fr in frames)

    if abs(net_delta) >= 42 or span_deg >= 55:
        if span_deg >= 240:
            sweep_dir = "360° Spin"
        elif net_delta < 0:
            sweep_dir = "R → L"
        else:
            sweep_dir = "L → R"
    elif up_span >= 0.68 and lat_span < 0.72:
        sweep_dir = "Vertical"
    else:
        sweep_dir = "Thrust"

    return {
        "straightHitF": straight_f,
        "bestHitF": best_f,
        "framesSaved": frames_saved,
        "msSaved": round(frames_saved * 1000.0 / 60.0),
        "turnDir": turn_dir,
        "turnDeg": turn_deg,
        "sweepDir": sweep_dir,
        "arcStart": round(angs[0]),
        "arcEnd": round(angs[-1]),
        "arcSpan": span_deg,
        "dTarget": round(d_target, 2),
        "maxReach": round(max_reach, 2),
    }


def main() -> int:
    t_start = time.time()
    print("[1/5] Loading regulation params & err_weapon_data...")
    wdata = json.load(gzip.open(WEP_DATA_PATH, "rt", encoding="utf-8"))
    wt_names: Dict[int, str] = {int(k): str(v) for k, v in (wdata.get("weaponTypes") or {}).items()}
    base_weapons: Dict[int, dict] = {}
    for w in wdata["weapons"]:
        wid = int(w["id"])
        bid = (wid // 10000) * 10000
        if bid not in base_weapons:
            base_weapons[bid] = w

    bnd = SFUtil.DecryptERRegulation(REG_PATH)
    reg_by_name = {os.path.basename(str(f.Name).replace("\\", "/")).lower(): f for f in bnd.Files}

    def load_param(xml_name: str, param_name: str) -> Dict[int, Any]:
        pdef = PARAMDEF.XmlDeserialize(os.path.join(DEFS_DIR, xml_name))
        pr = SoulsFile[PARAM].Read(reg_by_name[param_name].Bytes)
        pr.ApplyParamdef(pdef)
        return {int(r.ID): r for r in pr.Rows}

    wep_p = load_param("EquipParamWeapon.xml", "equipparamweapon.param")
    armor_p = load_param("EquipParamProtector.xml", "equipparamprotector.param")
    beh_p = load_param("BehaviorParam.xml", "behaviorparam_pc.param")
    atk_p = load_param("AtkParam.xml", "atkparam_pc.param")
    bul_p = load_param("BulletParam.xml", "bullet.param")
    sa_p = load_param("SwordArtsParam.xml", "swordartsparam.param")
    gem_p = load_param("EquipParamGem.xml", "equipparamgem.param")

    armor_models: Dict[str, List[Any]] = {}
    bare_slot_ids = {10000, 10100, 10200, 10300}
    for aid_key, ar_row in armor_p.items():
        mid_a = int(ar_row["equipModelId"].Value)
        if mid_a > 0 or int(aid_key) in bare_slot_ids:
            hide_mask = 0
            for bit_i in range(96):
                try:
                    if int(ar_row[f"invisibleFlag_SexVer{bit_i:02d}"].Value) != 0:
                        hide_mask |= (1 << bit_i)
                except Exception:
                    pass
            armor_models[str(aid_key)] = [mid_a, int(ar_row["equipModelGender"].Value), format(hide_mask, "x")]

    beh_lookup: Dict[Tuple[int, int], int] = {}
    beh_300_by_id: Dict[int, int] = {}
    beh_300_lookup: Dict[Tuple[int, int], int] = {}
    beh_bul_lookup: Dict[Tuple[int, int], int] = {}
    beh_bul_300_by_id: Dict[int, int] = {}
    beh_bul_300_lookup: Dict[Tuple[int, int], int] = {}
    beh_all_atk_by_id: Dict[int, int] = {}
    beh_all_bul_by_id: Dict[int, int] = {}
    for br in beh_p.values():
        rt = int(br["refType"].Value)
        bid_b = int(br.ID)
        var_b = int(br["variationId"].Value)
        jdg_b = int(br["behaviorJudgeId"].Value)
        ref_b = int(br["refId"].Value)
        if rt == 0:
            beh_lookup[(var_b, jdg_b)] = ref_b
            beh_all_atk_by_id[bid_b] = ref_b
            if bid_b >= 300_000_000:
                beh_300_by_id[bid_b] = ref_b
                beh_300_lookup[(var_b, jdg_b)] = ref_b
        elif rt == 1:
            beh_bul_lookup.setdefault((var_b, jdg_b), ref_b)
            if ref_b in bul_p:
                beh_all_bul_by_id[bid_b] = ref_b
            if bid_b >= 300_000_000:
                beh_bul_300_by_id[bid_b] = ref_b
                beh_bul_300_lookup.setdefault((var_b, jdg_b), ref_b)

    print("[2/5] Opening Elden Ring VFS for weapon models, FMGs & animations...")
    vfs = ArchiveBinderVirtualFileSystem.FromGameFolder(ER_GAME_DIR, Game.ER)

    # Load English ArtsName + GemName FMGs from ERR mod/msg/engus or base VFS
    arts_names: Dict[int, str] = {}
    gem_names: Dict[int, str] = {}
    msg_dir = os.path.join(ERR_ROOT, "mod", "msg", "engus")
    for bnd_fn in ("item.msgbnd.dcx", "item_dlc01.msgbnd.dcx", "item_dlc02.msgbnd.dcx"):
        fp = os.path.join(msg_dir, bnd_fn)
        if os.path.isfile(fp):
            mr = BND4Reader(fp)
        else:
            vp = f"/msg/engus/{bnd_fn}"
            if not vfs.FileExists(vp):
                continue
            mr = BND4Reader(vfs.ReadFile(vp))
        for mf in mr.Files:
            bn = os.path.basename(str(mf.Name).replace("\\", "/")).lower()
            if "artsname" in bn:
                fmg = SoulsFile[FMG].Read(mr.ReadFile(mf))
                for e in fmg.Entries:
                    if e.Text and str(e.Text).strip():
                        arts_names[int(e.ID)] = str(e.Text).strip()
            elif "gemname" in bn:
                fmg = SoulsFile[FMG].Read(mr.ReadFile(mf))
                for e in fmg.Entries:
                    if e.Text and str(e.Text).strip():
                        gem_names[int(e.ID)] = str(e.Text).strip()
        mr.Dispose()

    # Extract FLVER2 weapon dummy lengths per equipModelId
    model_geom_cache: Dict[int, Tuple[float, float]] = {}

    def get_model_geom(mid: int, wt_name: str) -> Tuple[float, float]:
        if mid in model_geom_cache:
            return model_geom_cache[mid]
        default_len = CLASS_DEFAULT_LENGTHS.get(wt_name, 1.15)
        res = (0.18, default_len)
        fb_bytes = None
        err_parts = os.path.join(ERR_PARTS_DIR, f"wp_a_{mid:04d}.partsbnd.dcx")
        if os.path.isfile(err_parts):
            fb_bytes = open(err_parts, "rb").read()
        else:
            vpath = f"/parts/wp_a_{mid:04d}.partsbnd.dcx"
            if vfs.FileExists(vpath):
                fb_bytes = vfs.ReadFile(vpath)
        if fb_bytes is not None:
            try:
                pr = BND4Reader(fb_bytes)
                ff = next((f for f in pr.Files if str(f.Name).lower().endswith(".flver")), None)
                if ff is not None:
                    flv = SoulsFile[FLVER2].Read(pr.ReadFile(ff))
                    dm = {int(d.ReferenceID): abs(float(d.Position.Y)) for d in flv.Dummies if int(d.ReferenceID) in (100, 110, 120)}
                    tip_y = dm.get(100, 0.0)
                    base_y = dm.get(110, 0.18)
                    if 0.38 <= tip_y <= 3.5:
                        res = (round(min(base_y, tip_y * 0.45), 3), round(tip_y, 3))
                    elif tip_y > 0.05:
                        # Short fists / claws: keep compact reach or class fallback
                        res = (0.08, max(default_len, round(tip_y, 3)))
                pr.Dispose()
            except Exception:
                pass
        model_geom_cache[mid] = res
        return res

    print("[3/5] Loading ERR Skeleton.hkx and TAEs from c0000.anibnd.dcx...")
    sk_rdr = BND4Reader(os.path.join(ERR_CHR_DIR, "c0000.anibnd.dcx"))
    sk_f = next(f for f in sk_rdr.Files if "skeleton" in str(f.Name).lower())
    sarr = sk_rdr.ReadFile(sk_f).ToArray()
    if bytes(sarr)[:4] == b"DCX\x00":
        sarr = DCX.Decompress(sarr)
    sk_ser = HKBin.HavokBinarySerializer()
    sk = next(o for o in sk_ser.ReadAllObjects(SIO.MemoryStream(sarr)) if o.GetType().Name == "hkaSkeleton")
    skt = sk.GetType()
    parents = [int(x) for x in skt.GetField("m_parentIndices").GetValue(sk)]
    rp = skt.GetField("m_referencePose").GetValue(sk)
    ref_t = [(float(rp[i].m_translation.X), float(rp[i].m_translation.Y), float(rp[i].m_translation.Z)) for i in range(rp.Count)]
    ref_r = [(float(rp[i].m_rotation.X), float(rp[i].m_rotation.Y), float(rp[i].m_rotation.Z), float(rp[i].m_rotation.W)) for i in range(rp.Count)]

    bones = skt.GetField("m_bones").GetValue(sk)
    rw_idx = next(i for i in range(bones.Count) if str(bones[i].m_name) == "R_Weapon")
    lw_idx = next(i for i in range(bones.Count) if str(bones[i].m_name) == "L_Weapon")

    def build_chain(bi: int) -> List[int]:
        ch = []
        c = bi
        while c >= 0:
            ch.append(c)
            c = parents[c]
        ch.reverse()
        return ch

    rw_chain = build_chain(rw_idx)
    lw_chain = build_chain(lw_idx)

    # Cache TAE animations: stem -> {anim_id: (import_id, atk_events, turn_lock_f)}
    tae_entry_by_id: Dict[int, Any] = {}
    for f in sk_rdr.Files:
        nm = os.path.splitext(os.path.basename(str(f.Name).replace("\\", "/")))[0].lower()
        if str(f.Name).lower().endswith(".tae"):
            m = re.match(r"^a(\d+)$", nm)
            if m:
                tae_entry_by_id[int(m.group(1))] = f

    tae_cache: Dict[int, Dict[int, dict]] = {}

    def get_tae_anims(sec_id: int) -> Dict[int, dict]:
        if sec_id in tae_cache:
            return tae_cache[sec_id]
        fe = tae_entry_by_id.get(sec_id)
        if fe is None:
            tae_cache[sec_id] = {}
            return {}
        t_obj = SoulsFile[TAE].Read(sk_rdr.ReadFile(fe))
        out: Dict[int, dict] = {}
        for anim in t_obj.Animations:
            aid = int(anim.ID)
            mh = anim.MiniHeader
            imp_other = int(getattr(mh, "ImportFromAnimID", -1)) if mh is not None else -1
            imp_hkx = int(getattr(mh, "ImportHKXSourceAnimID", -1)) if mh is not None else -1
            atks = []
            bullets = []
            turn_locks = []
            cancels_26 = []
            cancels_16 = []
            cancels_4 = []
            blend_ends = []
            sfx_raw = []
            vfx_raw = []
            for ev in anim.Events:
                et = int(ev.Type)
                pb = bytes(ev.GetParameterBytes(False))
                if et == 1:
                    if len(pb) >= 12:
                        atype, aidx, judge = struct.unpack_from("<iii", pb, 0)
                        if atype == 0:
                            atks.append((float(ev.StartTime), float(ev.EndTime), aidx, judge))
                elif et == 2:
                    if len(pb) >= 12:
                        dmy_b, aidx_b, judge_b = struct.unpack_from("<iii", pb, 0)
                        if judge_b > 0:
                            bullets.append((float(ev.StartTime), float(ev.EndTime), dmy_b, aidx_b, judge_b))
                elif et == 0:
                    if len(pb) >= 4:
                        jt = struct.unpack_from("<i", pb, 0)[0]
                        st_t = float(ev.StartTime)
                        if jt == 87:
                            turn_locks.append(st_t)
                        elif jt == 26:
                            cancels_26.append(st_t)
                        elif jt == 16:
                            cancels_16.append(st_t)
                        elif jt == 4:
                            cancels_4.append(st_t)
                elif et == 16:
                    blend_ends.append(float(ev.EndTime))
                elif et == 96 and len(pb) >= 8:
                    ffx_id, dmy_v = struct.unpack_from("<ii", pb, 0)
                    if 100_000 <= ffx_id < 10_000_000:
                        sf_v = round(float(ev.StartTime) * 60)
                        ef_v = max(sf_v + 4, round(float(ev.EndTime) * 60))
                        vfx_raw.append((sf_v, ef_v, ffx_id, dmy_v))
                elif et == 118 and len(pb) >= 4:
                    ffx_id = struct.unpack_from("<i", pb, 0)[0]
                    if 100_000 <= ffx_id < 10_000_000:
                        sf_v = round(float(ev.StartTime) * 60)
                        ef_v = max(sf_v + 4, round(float(ev.EndTime) * 60))
                        vfx_raw.append((sf_v, ef_v, ffx_id, 100))
                elif et in (128, 129, 130) and len(pb) >= 8:
                    s_type, s_id = struct.unpack_from("<ii", pb, 0)
                    # SoundType 1 (Play_c) & 5 (Play_s): weapon whoosh, bursts, AoW audio; skip >=900M markers
                    if s_type in (1, 5) and 0 < s_id < 900_000_000:
                        sfx_raw.append((round(float(ev.StartTime) * 60), s_type, s_id))
            atks.sort(key=lambda x: x[0])
            bullets.sort(key=lambda x: x[0])
            cancel_t = (
                min(cancels_26) if cancels_26 else
                (min(cancels_16) if cancels_16 else (min(cancels_4) if cancels_4 else None))
            )
            blend_f = max(6, min(20, round(blend_ends[0] * 60))) if blend_ends else 12
            seen_sfx = set()
            sfx_clean = []
            for f_s, tp_s, id_s in sorted(sfx_raw, key=lambda x: x[0]):
                k_s = (f_s, tp_s, id_s)
                if k_s not in seen_sfx:
                    seen_sfx.add(k_s)
                    sfx_clean.append([f_s, tp_s, id_s])
                if len(sfx_clean) >= 16:
                    break
            seen_vfx = set()
            vfx_clean = []
            for sf_v, ef_v, ffx_v, dmy_v in sorted(vfx_raw, key=lambda x: x[0]):
                k_v = (sf_v, ffx_v, dmy_v)
                if k_v not in seen_vfx:
                    seen_vfx.add(k_v)
                    vfx_clean.append([sf_v, ef_v, ffx_v, dmy_v])
                if len(vfx_clean) >= 12:
                    break
            out[aid] = {
                "impOther": imp_other,
                "imp": imp_hkx,
                "atks": atks,
                "bullets": bullets,
                "turnLockF": round(min(turn_locks) * 60) if turn_locks else None,
                "cancelF": round(cancel_t * 60) if cancel_t is not None else None,
                "blendF": blend_f,
                "sfx": sfx_clean,
                "vfx": vfx_clean,
            }
        tae_cache[sec_id] = out
        return out

    def _aid_to_hkx(sec_id: int, raw_id: int) -> str:
        if raw_id >= 1_000_000:
            return f"a{raw_id // 1_000_000:03d}_{raw_id % 1_000_000:06d}.hkx"
        return f"a{sec_id:03d}_{raw_id:06d}.hkx"

    def resolve_tae_anim(sec_id: int, aid: int, depth: int = 0) -> Optional[Tuple[int, dict, str]]:
        if depth > 5:
            return None
        anims = get_tae_anims(sec_id)
        info = anims.get(aid)
        if not info:
            return None
        imp_other = info["impOther"]
        imp_hkx = info["imp"]
        if imp_other > 0:
            src_sec = imp_other // 1_000_000 if imp_other >= 1_000_000 else sec_id
            src_aid = imp_other % 1_000_000 if imp_other >= 1_000_000 else imp_other
            parent = resolve_tae_anim(src_sec, src_aid, depth + 1)
            if parent is not None:
                return sec_id, dict(parent[1]), parent[2]
            hkx_bn = _aid_to_hkx(sec_id, imp_other)
            return sec_id, dict(info), hkx_bn
        if imp_hkx > 0:
            return sec_id, info, _aid_to_hkx(sec_id, imp_hkx)
        return sec_id, info, f"a{sec_id:03d}_{aid:06d}.hkx"

    print("[4/5] Indexing HKX animations across ERR a7x & base/DLC archives...")
    archive_defs: List[Tuple[str, Any, Any]] = []
    # Open ERR custom a7x first, then base + DLC
    err_a7x = os.path.join(ERR_CHR_DIR, "c0000_a7x.anibnd.dcx")
    if os.path.isfile(err_a7x):
        archive_defs.append(("ERR_a7x", BND4Reader(err_a7x), HKBin.HavokBinarySerializer()))
    for sub in ("a2x", "a3x", "a4x", "a5x", "a6x", "a0x", "a1x", "a9x", "a00_lo", "a00_md", "dlc01", "dlc02"):
        vp = f"/chr/c0000_{sub}.anibnd.dcx"
        if vfs.FileExists(vp):
            archive_defs.append((sub, BND4Reader(vfs.ReadFile(vp)), HKBin.HavokBinarySerializer()))

    hkx_index: Dict[str, Tuple[int, Any]] = {}
    for idx_a, (aname, rdr, ser) in enumerate(archive_defs):
        cf = next((f for f in rdr.Files if str(f.Name).lower().endswith(".compendium")), None)
        if cf is not None:
            ca = rdr.ReadFile(cf).ToArray()
            if bytes(ca)[:4] == b"DCX\x00":
                ca = DCX.Decompress(ca)
            ser.LoadCompendium(ser.ReadCompendium(SIO.MemoryStream(ca)))
        for hf in rdr.Files:
            s = str(hf.Name).replace("\\", "/").lower()
            if s.endswith(".hkx") and "skeleton" not in s:
                bn = os.path.basename(s)
                if bn not in hkx_index:
                    hkx_index[bn] = (idx_a, hf)
    print(f"  Indexed {len(hkx_index)} unique .hkx animations across {len(archive_defs)} archives")

    decoded_anim_cache: Dict[str, Optional[DecodedSplineAnim]] = {}

    def get_decoded_anim(hkx_bn: str) -> Optional[DecodedSplineAnim]:
        if hkx_bn in decoded_anim_cache:
            return decoded_anim_cache[hkx_bn]
        loc = hkx_index.get(hkx_bn)
        if loc is None:
            decoded_anim_cache[hkx_bn] = None
            return None
        idx_a, hf = loc
        _aname, rdr, ser = archive_defs[idx_a]
        try:
            aa = rdr.ReadFile(hf).ToArray()
            if bytes(aa)[:4] == b"DCX\x00":
                aa = DCX.Decompress(aa)
            objs = list(ser.ReadAllObjects(SIO.MemoryStream(aa)))
            an = next((o for o in objs if o.GetType().Name == "hkaSplineCompressedAnimation"), None)
            bd = next((o for o in objs if o.GetType().Name == "hkaAnimationBinding"), None)
            if an is None or bd is None:
                decoded_anim_cache[hkx_bn] = None
                return None
            dec = DecodedSplineAnim(an, bd)
            decoded_anim_cache[hkx_bn] = dec
            return dec
        except Exception:
            decoded_anim_cache[hkx_bn] = None
            return None

    # Map every ERR melee base weapon & group by moveset key "wc:sp"
    weapons_meta: Dict[str, dict] = {}
    weapon_models: Dict[str, int] = {}
    moveset_groups: Dict[str, dict] = {}
    wep_by_sa: Dict[int, List[int]] = {}
    for bid, w in sorted(base_weapons.items()):
        wt_id = int(w["wt"])
        if wt_id in SKIP_WEAPON_TYPES:
            continue
        r = wep_p.get(int(w["id"])) or wep_p.get(bid)
        if r is None:
            continue
        wc = int(r["wepmotionCategory"].Value)
        sp = int(r["spAtkcategory"].Value)
        beh_var = int(r["behaviorVariationId"].Value)
        sa_id = int(r["swordArtsParamId"].Value)
        try:
            wep_atk_mtrl = int(r["atkMaterial"].Value)
        except Exception:
            wep_atk_mtrl = 0
        mid = int(r["equipModelId"].Value)
        if mid > 0:
            weapon_models[str(bid)] = mid
        if sa_id > 0:
            wep_by_sa.setdefault(sa_id, []).append(bid)
        try:
            is_paired = int(r["isDualBlade"].Value) != 0
        except Exception:
            is_paired = False
        wt_name = wt_names.get(wt_id, str(wt_id))
        base_off, tip_len = get_model_geom(mid, wt_name)
        mk = f"{wc}:{sp}"
        grp = moveset_groups.setdefault(
            mk,
            {
                "wc": wc,
                "sp": sp,
                "behVars": [],
                "lengths": [],
                "baseOffs": [],
                "wtName": wt_name,
                "paired": False,
            },
        )
        grp["behVars"].append(beh_var)
        grp["lengths"].append(tip_len)
        grp["baseOffs"].append(base_off)
        if is_paired:
            grp["paired"] = True
        weapons_meta[str(bid)] = {
            "id": int(w["id"]),
            "bid": bid,
            "name": str(w["baseName"]),
            "wtId": wt_id,
            "wt": wt_name,
            "mk": mk,
            "len": round(tip_len, 2),
            "baseOff": round(base_off, 2),
            "behVar": beh_var,
            "saId": sa_id,
            "atkMtrl": wep_atk_mtrl,
            "paired": 1 if is_paired else 0,
        }

    print(f"[5/5] Analyzing {len(moveset_groups)} unique moveset keys across {len(weapons_meta)} melee weapons...")

    def _read_atk_row(ar) -> Tuple[float, int, int, float, float, int, int, int]:
        hr = float(ar["hit0_Radius"].Value)
        d1 = int(ar["hit0_DmyPoly1"].Value)
        hr_c = round(max(0.18, min(0.95, hr if hr > 0.05 else 0.34)), 2)
        try:
            dmg_lv = max(0, min(11, int(ar["dmgLevel"].Value)))
        except Exception:
            dmg_lv = 1
        try:
            poise_dmg = round(float(ar["atkSuperArmor"].Value), 1)
        except Exception:
            poise_dmg = 0.0
        try:
            kb_dist = round(float(ar["knockbackDist"].Value), 2)
        except Exception:
            kb_dist = 0.0
        try:
            atk_attr = int(ar["atkAttribute"].Value)
        except Exception:
            atk_attr = 3
        try:
            atk_type = int(ar["atkType"].Value)
        except Exception:
            atk_type = 0
        try:
            atk_mtrl = int(ar["atkMaterial"].Value)
        except Exception:
            atk_mtrl = 255
        return hr_c, d1, dmg_lv, poise_dmg, kb_dist, atk_attr, atk_type, atk_mtrl

    def resolve_hit_param(beh_vars: List[int], wc: int, judge: int) -> Tuple[float, int, int, float, float, int, int, int]:
        if judge >= 3000:
            pfx = (judge // 1000) * 100_000_000
            jmod = judge % 1000
            for bv in beh_vars:
                for cand in (bv, (bv // 100) * 100, wc * 100, wc):
                    aid_p = beh_all_atk_by_id.get(pfx + cand * 1000 + jmod)
                    if aid_p is not None and aid_p in atk_p:
                        return _read_atk_row(atk_p[aid_p])
            aid_pfx = beh_all_atk_by_id.get(pfx + jmod)
            if aid_pfx is not None and aid_pfx in atk_p:
                return _read_atk_row(atk_p[aid_pfx])
            j_sub = judge - 3000
            for bv in beh_vars:
                for cand in (bv, (bv // 100) * 100, wc * 100, wc):
                    aid_p = beh_300_lookup.get((cand, j_sub)) or beh_300_by_id.get(300_000_000 + cand * 1000 + j_sub)
                    if aid_p is not None and aid_p in atk_p:
                        return _read_atk_row(atk_p[aid_p])
            aid_shared = beh_300_by_id.get(300_000_000 + j_sub) or beh_300_lookup.get((0, j_sub))
            if aid_shared is not None and aid_shared in atk_p:
                return _read_atk_row(atk_p[aid_shared])
        for bv in beh_vars:
            for cand in (bv, (bv // 100) * 100, wc * 100, wc):
                aid_p = beh_lookup.get((cand, judge))
                if aid_p is not None and aid_p in atk_p:
                    return _read_atk_row(atk_p[aid_p])
        aid_dir = beh_all_atk_by_id.get(judge)
        if aid_dir is not None and aid_dir in atk_p:
            return _read_atk_row(atk_p[aid_dir])
        return 0.34, 100, 1, 0.0, 0.0, 3, 0, 255

    used_vfx_ids: Set[int] = set()

    def _safe_cell_f(row, name: str, default: float = 0.0) -> float:
        try:
            return float(row[name].Value)
        except Exception:
            return default

    def _safe_cell_i(row, name: str, default: int = 0) -> int:
        try:
            return int(row[name].Value)
        except Exception:
            return default

    def _infer_bullet_elem(ar, sfx_b: int) -> str:
        if ar is not None:
            dmg = {
                "magic": _safe_cell_f(ar, "atkMag"),
                "fire": _safe_cell_f(ar, "atkFire"),
                "ltng": _safe_cell_f(ar, "atkThun"),
                "holy": _safe_cell_f(ar, "atkDark"),
                "phys": _safe_cell_f(ar, "atkPhys"),
            }
            best_k, best_v = max(dmg.items(), key=lambda x: x[1])
            if best_v > 0:
                for sp_col in ("spEffectId0", "spEffectId1", "spEffectId2", "spEffectId3", "spEffectId4"):
                    sp_v = _safe_cell_i(ar, sp_col, -1)
                    if 6100 <= sp_v < 6200:
                        return "bleed"
                    if 6200 <= sp_v < 6300 or 6000 <= sp_v < 6100:
                        return "poison"
                    if 6400 <= sp_v < 6500:
                        return "frost"
                return best_k
        return "magic" if sfx_b >= 200000 else "phys"

    def resolve_bullet_id(beh_vars: List[int], wc: int, judge: int, is_aow: bool) -> Optional[int]:
        if judge >= 3000:
            pfx = (judge // 1000) * 100_000_000
            jmod = judge % 1000
            for bv in beh_vars:
                for cand in (bv, (bv // 100) * 100, wc * 100, wc):
                    bid_p = beh_all_bul_by_id.get(pfx + cand * 1000 + jmod)
                    if bid_p is not None and bid_p in bul_p:
                        return bid_p
            bid_pfx = beh_all_bul_by_id.get(pfx + jmod)
            if bid_pfx is not None and bid_pfx in bul_p:
                return bid_pfx
            j_sub = judge - 3000
            if not is_aow:
                for bv in beh_vars:
                    for cand in (bv, (bv // 100) * 100, wc * 100, wc):
                        bid_p = beh_bul_300_lookup.get((cand, j_sub)) or beh_bul_300_by_id.get(300_000_000 + cand * 1000 + j_sub)
                        if bid_p is not None and bid_p in bul_p:
                            return bid_p
            else:
                for bv in beh_vars:
                    for cand in (bv, (bv // 100) * 100):
                        bid_p = beh_bul_lookup.get((cand, j_sub)) or beh_bul_300_lookup.get((cand, j_sub))
                        if bid_p is not None and bid_p in bul_p:
                            return bid_p
                for aow_var in (6000, 8000):
                    bid_a = beh_bul_lookup.get((aow_var, j_sub))
                    if bid_a is not None and bid_a in bul_p:
                        return bid_a
            for cand in (0, 6000, 8000):
                bid_shared = beh_bul_300_lookup.get((cand, j_sub)) or beh_bul_lookup.get((cand, j_sub))
                if bid_shared is not None and bid_shared in bul_p:
                    return bid_shared
        if is_aow:
            for aow_var in (6000, 8000):
                bid_a = beh_bul_lookup.get((aow_var, judge))
                if bid_a is not None and bid_a in bul_p:
                    return bid_a
        for bv in beh_vars:
            for cand in (bv, (bv // 100) * 100, wc * 100, wc):
                bid_p = beh_bul_lookup.get((cand, judge))
                if bid_p is not None and bid_p in bul_p:
                    return bid_p
        bid_0 = beh_bul_lookup.get((0, judge))
        if bid_0 is not None and bid_0 in bul_p:
            return bid_0
        bid_dir = beh_all_bul_by_id.get(judge)
        if bid_dir is not None and bid_dir in bul_p:
            return bid_dir
        return None

    def pack_bullet_row(bul_id: int, visited: Optional[Set[int]] = None, depth: int = 0) -> Optional[dict]:
        if depth > 6 or bul_id not in bul_p:
            return None
        vis = set(visited or ())
        if bul_id in vis:
            return None
        vis.add(bul_id)
        br = bul_p[bul_id]
        atk_id = _safe_cell_i(br, "atkId_Bullet", -1)
        ar = atk_p.get(atk_id)
        no_dmg = 1 if (atk_id <= 1 or ar is None) else 0
        pen_map = 1 if _safe_cell_i(br, "isPenetrateMap", 0) != 0 else 0
        r0 = round(max(0.10, _safe_cell_f(br, "hitRadius", 0.30)), 3)
        r_max_raw = _safe_cell_f(br, "hitRadiusMax", -1.0)
        r1 = round(max(r0, r_max_raw if r_max_raw > 0 else r0), 3)
        spread_f = round(max(0.0, _safe_cell_f(br, "spreadTime", 0.0)) * 60.0, 1)
        life_s = _safe_cell_f(br, "life", 1.0)
        life_f = max(3, min(240, round((life_s if life_s > 0.01 else 1.0) * 60.0)))
        dist_m = round(max(0.5, min(35.0, _safe_cell_f(br, "dist", 15.0) or 15.0)), 2)
        v0 = round(_safe_cell_f(br, "initVellocity", 0.0), 2)
        v_min = round(_safe_cell_f(br, "minVellocity", 0.0), 2)
        v_max = round(_safe_cell_f(br, "maxVellocity", 0.0), 2)
        accel = round(_safe_cell_f(br, "accelInRange", 0.0), 2)
        accel_f = round(max(0.0, _safe_cell_f(br, "accelTime", 0.0)) * 60.0, 1)
        grav = round(_safe_cell_f(br, "gravityInRange", 0.0), 2)
        num_sh = max(1, min(12, _safe_cell_i(br, "numShoot", 1)))
        int_f = round(max(0.0, _safe_cell_f(br, "shootInterval", 0.0)) * 60.0, 1)
        ang_y = round(_safe_cell_f(br, "shootAngle", 0.0), 1)
        ang_sy = round(_safe_cell_f(br, "shootAngleInterval", 0.0), 1)
        ang_x = round(_safe_cell_f(br, "shootAngleXZ", 0.0), 1)
        ang_sx = round(_safe_cell_f(br, "shootAngleXInterval", 0.0), 1)
        homing = round(_safe_cell_f(br, "homingAngle", 0.0), 1)
        pen = 1 if _safe_cell_i(br, "isPenetrateChr", 0) != 0 else 0
        l_type = _safe_cell_i(br, "launchConditionType", 0)
        ground = 1 if (l_type in (1, 2) or (abs(v0) < 0.25 and r1 > r0 + 0.25)) else 0
        sfx_b = _safe_cell_i(br, "sfxId_Bullet", -1)
        sfx_h = _safe_cell_i(br, "sfxId_Hit", -1)
        if sfx_b > 0:
            used_vfx_ids.add(sfx_b)
        if sfx_h > 0:
            used_vfx_ids.add(sfx_h)
        dmg_lv = 1
        poise_dmg = 0.0
        kb_dist = 0.0
        atk_attr = 3
        atk_type = 0
        atk_mtrl = 255
        if ar is not None:
            _hr_u, _d_u, dmg_lv, poise_dmg, kb_dist, atk_attr, atk_type, atk_mtrl = _read_atk_row(ar)
        elem = _infer_bullet_elem(ar, sfx_b)
        node = {
            "id": bul_id,
            "r0": r0,
            "r1": r1,
            "spreadF": spread_f,
            "lifeF": life_f,
            "dist": dist_m,
            "v0": v0,
            "vMin": v_min,
            "vMax": v_max,
            "accel": accel,
            "accelF": accel_f,
            "grav": grav,
            "num": num_sh,
            "intervalF": int_f,
            "angY": ang_y,
            "angSpreadY": ang_sy,
            "angX": ang_x,
            "angSpreadX": ang_sx,
            "homing": homing,
            "pen": pen,
            "ground": ground,
            "dmgLv": dmg_lv,
            "poise": poise_dmg,
            "kb": kb_dist,
            "atkAttr": atk_attr,
            "atkType": atk_type,
            "atkMtrl": atk_mtrl,
            "elem": elem,
        }
        if sfx_b > 0:
            node["sfxB"] = sfx_b
        if sfx_h > 0:
            node["sfxH"] = sfx_h
        if no_dmg:
            node["noDmg"] = 1
        if pen_map:
            node["penMap"] = 1
        child_id = _safe_cell_i(br, "HitBulletID", -1)
        if child_id > 0:
            ch = pack_bullet_row(child_id, vis, depth + 1)
            if ch:
                node["hitChild"] = ch
        return node

    def build_move_entry(
        aid: int,
        grip: str,
        label: str,
        hkx_bn: str,
        anim: DecodedSplineAnim,
        tae_info: dict,
        beh_vars: List[int],
        wc: int,
        ref_len: float,
        ref_base: float,
        paired_ms: bool = False,
        is_aow: bool = False,
    ) -> Optional[dict]:
        atks = tae_info.get("atks") or []
        raw_bullets = tae_info.get("bullets") or []
        resolved_bullets = []
        seen_bul_ev = set()
        for t_bs, _t_be, dmy_b, _aidx_b, judge_b in raw_bullets:
            sf = max(0, int(round(t_bs * 60.0)))
            bid_p = resolve_bullet_id(beh_vars, wc, judge_b, is_aow)
            if bid_p is None:
                continue
            ek = (sf, dmy_b, bid_p)
            if ek in seen_bul_ev:
                continue
            seen_bul_ev.add(ek)
            b_obj = pack_bullet_row(bid_p)
            if b_obj:
                b_obj["spawnF"] = sf
                b_obj["dmy"] = dmy_b
                resolved_bullets.append(b_obj)

        if not atks and not resolved_bullets:
            return None

        def sample_blade(chain: List[int], axis_sign: float, start_f: int, end_f: int) -> List[List[float]]:
            pts = []
            for f60 in range(start_f, end_f + 1):
                wt, wr = anim.eval_chain_world(chain, ref_t, ref_r, f60 / 60.0)
                b_off = qrot(wr, (0.0, axis_sign * ref_base, 0.0))
                t_off = qrot(wr, (0.0, axis_sign * ref_len, 0.0))
                br = -(wt[0] + b_off[0])
                bf = -(wt[2] + b_off[2])
                tr = -(wt[0] + t_off[0])
                tf = -(wt[2] + t_off[2])
                tu = wt[1] + t_off[1]
                pts.append([round(br, 2), round(bf, 2), round(tr, 2), round(tf, 2), round(tu, 2)])
            return pts

        bullet_only = False
        if atks:
            hit_wins: List[List[int]] = []
            for t_s, t_e, _ax, _jd in atks:
                wf0 = max(0, int(round(t_s * 60.0)))
                wf1 = max(wf0, int(round(t_e * 60.0)))
                if wf1 - wf0 > 45:
                    wf1 = wf0 + 45
                hit_wins.append([wf0, wf1])
            f0, f1 = hit_wins[0][0], hit_wins[0][1]
            aidx, judge = atks[0][2], atks[0][3]
            hit_r, dmy1, dmg_lv, poise_dmg, kb_dist, atk_attr, atk_type, atk_mtrl = resolve_hit_param(beh_vars, wc, judge)
            use_left = (dmy1 >= 200 and dmy1 < 300) or aidx == 1
            is_dual = grip == "Dual" or (34000 <= aid < 35000) or (paired_ms and grip in ("2H", "Skill"))
            if is_dual:
                frames = sample_blade(rw_chain, +1.0, f0, f1)
                frames_l = sample_blade(lw_chain, -1.0, f0, f1)
            elif use_left:
                frames = sample_blade(lw_chain, -1.0, f0, f1)
                frames_l = None
            else:
                frames = sample_blade(rw_chain, +1.0, f0, f1)
                frames_l = None
            if not frames:
                return None
            ev_stats = evaluate_dead_angle(frames, frames_l, f0, hit_r, 0.78)
        else:
            bullet_only = True
            hit_wins = []
            f0 = min(b["spawnF"] for b in resolved_bullets)
            f1 = f0 + min(45, max(b["lifeF"] for b in resolved_bullets)) - 1
            b0 = resolved_bullets[0]
            hit_r = round(max(0.18, min(0.95, b0["r1"])), 2)
            dmg_lv = b0["dmgLv"]
            poise_dmg = b0["poise"]
            kb_dist = b0["kb"]
            atk_attr = b0["atkAttr"]
            atk_type = b0["atkType"]
            atk_mtrl = b0["atkMtrl"]
            samp_end = min(f0 + 6, max(f0, int(round(anim.duration * 60.0)) - 1))
            frames = sample_blade(rw_chain, +1.0, f0, samp_end)
            frames_l = None
            if not frames:
                return None
            ev_stats = {
                "sweepDir": "Projectile",
                "arcStart": 0.0,
                "arcEnd": 0.0,
                "framesSaved": 0,
                "turnDeg": 0,
                "turnDir": "Straight",
                "bestTheta": 0,
                "straightHitF": f0,
                "bestHitF": f0,
                "msSaved": 0,
            }

        tl_f = tae_info.get("turnLockF")
        if tl_f is None or tl_f > f0 + 15:
            tl_f = max(0, f0 - 3)
        max_end = max((w[1] for w in hit_wins), default=f0)
        anim_60f = int(round(anim.duration * 60.0))

        def _bullet_chain_dur(b_node: Optional[dict]) -> int:
            if not b_node:
                return 0
            d_self = int(round(b_node.get("lifeF", 0) + (max(1, b_node.get("num", 1)) - 1) * b_node.get("intervalF", 0)))
            return d_self + _bullet_chain_dur(b_node.get("hitChild"))

        max_bul_end = max((b["spawnF"] + min(120, _bullet_chain_dur(b)) for b in resolved_bullets), default=0)
        total_60f = max(max_end + 1, anim_60f, min(240, max_bul_end))
        cancel_f = tae_info.get("cancelF")
        if cancel_f is None or cancel_f <= max_end:
            cancel_f = min(total_60f - 2, max_end + 12)
        else:
            cancel_f = min(total_60f - 2, max(max_end + 2, cancel_f))

        m_obj = {
            "aid": aid,
            "grip": grip,
            "label": label,
            "hkx": hkx_bn,
            "totalF": total_60f,
            "hitStart": f0,
            "hitEnd": f1,
            "hitWins": hit_wins,
            "startupF": f0,
            "activeF": f1 - f0 + 1,
            "turnLockF": tl_f,
            "cancelF": cancel_f,
            "blendF": int(tae_info.get("blendF") or 12),
            "hitR": hit_r,
            "dmgLv": dmg_lv,
            "atkAttr": atk_attr,
            "atkType": atk_type,
            "atkMtrl": atk_mtrl,
            "poise": poise_dmg,
            "kb": kb_dist,
            "frames": frames,
            **ev_stats,
        }
        if frames_l:
            m_obj["framesL"] = frames_l
        if tae_info.get("sfx"):
            m_obj["sfx"] = tae_info["sfx"]
        if (is_aow or resolved_bullets) and tae_info.get("vfx"):
            vfx_list = [list(v) for v in tae_info["vfx"]]
            m_obj["vfx"] = vfx_list
            for v in vfx_list:
                used_vfx_ids.add(int(v[2]))
        if bullet_only:
            m_obj["bulletOnly"] = 1
        if resolved_bullets:
            m_obj["bullets"] = resolved_bullets
        return m_obj

    used_3d_hkx: Dict[str, DecodedSplineAnim] = {}
    movesets_out: Dict[str, dict] = {}
    for mk, grp in sorted(moveset_groups.items()):
        wc = grp["wc"]
        sp = grp["sp"]
        beh_vars = sorted(set(grp["behVars"]))
        lengths_sorted = sorted(grp["lengths"])
        ref_len = round(lengths_sorted[len(lengths_sorted) // 2], 2)
        base_sorted = sorted(grp["baseOffs"])
        ref_base = round(base_sorted[len(base_sorted) // 2], 2)

        moves_out = []
        for aid, grip, label in MOVESET_ANIMS:
            resolved = (resolve_tae_anim(sp, aid) if sp > 0 else None) or resolve_tae_anim(wc, aid)
            if not resolved:
                continue
            src_sec, tae_info, hkx_bn = resolved
            if not tae_info["atks"] and not tae_info.get("bullets") and wc != src_sec:
                fallback = resolve_tae_anim(wc, aid)
                if fallback and (fallback[1]["atks"] or fallback[1].get("bullets")):
                    src_sec, tae_info, hkx_bn = fallback
            if not tae_info["atks"] and not tae_info.get("bullets"):
                continue

            anim = get_decoded_anim(hkx_bn)
            if anim is None and sp > 0 and aid in get_tae_anims(wc):
                fallback = resolve_tae_anim(wc, aid)
                if fallback:
                    hkx_bn = fallback[2]
                    anim = get_decoded_anim(hkx_bn)
            if anim is None:
                continue

            m_obj = build_move_entry(
                aid, grip, label, hkx_bn, anim, tae_info, beh_vars, wc, ref_len, ref_base,
                paired_ms=bool(grp.get("paired")),
            )
            if not m_obj:
                continue
            used_3d_hkx[hkx_bn] = anim
            moves_out.append(m_obj)

        if moves_out:
            movesets_out[mk] = {
                "wc": wc,
                "sp": sp,
                "refLen": ref_len,
                "refBase": ref_base,
                "moves": moves_out,
            }

    # Extract all Ashes of War & Unique Weapon Skills (with strict weapon restrictions)
    gem_by_sa: Dict[int, dict] = {}
    for gr in gem_p.values():
        said_g = int(gr["swordArtsParamId"].Value)
        if said_g <= 0 or said_g in gem_by_sa:
            continue
        gid = int(gr.ID)
        gname = gem_names.get(gid) or arts_names.get(said_g) or ""
        if not gname:
            continue
        wt_set = set()
        for mf, wts in CAN_MOUNT_TO_WT.items():
            try:
                if int(gr[mf].Value) != 0:
                    for wt_v in wts:
                        wt_set.add(wt_v)
            except Exception:
                pass
        if not wt_set:
            continue
        gem_by_sa[said_g] = {
            "gemId": gid,
            "name": re.sub(r"^Ash of War:\s*", "", gname, flags=re.I),
            "iconId": int(gr["iconId"].Value),
            "wtIds": sorted(wt_set),
        }

    weps_by_wt: Dict[int, List[str]] = {}
    for bid_s, wm in weapons_meta.items():
        weps_by_wt.setdefault(wm["wtId"], []).append(bid_s)

    ashes_out: Dict[str, dict] = {}
    for sr in sorted(sa_p.values(), key=lambda x: int(x.ID)):
        sa_id = int(sr.ID)
        if sa_id <= 0:
            continue
        st_new = int(sr["swordArtsTypeNew"].Value)
        if st_new >= 400:
            continue
        tae_id = 600 + st_new
        if tae_id not in tae_entry_by_id:
            continue

        gem_info = gem_by_sa.get(sa_id)
        uniq_bids = sorted(set(str(b) for b in wep_by_sa.get(sa_id, []) if str(b) in weapons_meta), key=int)
        if gem_info:
            kind = "gem"
            allowed_wt = [wt for wt in gem_info["wtIds"] if wt in weps_by_wt]
            allowed_bids = uniq_bids  # include signature weapons if any
            if not allowed_wt and not allowed_bids:
                continue
            aow_name = arts_names.get(sa_id) or gem_info["name"]
            icon_id = int(sr["iconId"].Value) or gem_info["iconId"]
        elif uniq_bids:
            kind = "unique"
            allowed_wt = []
            allowed_bids = uniq_bids
            aow_name = arts_names.get(sa_id) or ""
            icon_id = int(sr["iconId"].Value)
        else:
            continue
        if not aow_name:
            continue

        compat_weps: List[dict] = []
        seen_bids = set()
        for b_s in allowed_bids:
            if b_s in weapons_meta and b_s not in seen_bids:
                seen_bids.add(b_s)
                compat_weps.append(weapons_meta[b_s])
        for wt_v in allowed_wt:
            for b_s in weps_by_wt.get(wt_v, []):
                if b_s not in seen_bids:
                    seen_bids.add(b_s)
                    compat_weps.append(weapons_meta[b_s])
        if not compat_weps:
            continue

        c_lens = sorted(w["len"] for w in compat_weps)
        c_bases = sorted(w["baseOff"] for w in compat_weps)
        ref_len = c_lens[len(c_lens) // 2]
        ref_base = c_bases[len(c_bases) // 2]
        c_bvars = sorted(set(w["behVar"] for w in compat_weps))
        c_wc = compat_weps[0]["mk"].split(":")[0]
        c_wc_int = int(c_wc) if c_wc.isdigit() else 0

        tae_anims = get_tae_anims(tae_id)
        if not tae_anims:
            continue
        aow_moves = []
        r2_sigs_1h: Dict[int, tuple] = {}
        for aid_a in sorted(tae_anims):
            is_buff_r2 = aid_a in AOW_BUFFED_R2_LABELS and tae_anims[aid_a].get("impOther", -1) <= 0
            if aid_a >= 40000:
                # Skip "Out of FP" duplicate variants (e.g. 40005 importing 40000)
                if aid_a % 10 == 5 and (aid_a - 5) in tae_anims:
                    continue
            elif not is_buff_r2:
                continue
            resolved = resolve_tae_anim(tae_id, aid_a)
            if not resolved:
                continue
            _ssec, t_info, hkx_bn = resolved
            if not t_info["atks"] and not t_info.get("bullets"):
                continue
            if is_buff_r2:
                sig = (
                    hkx_bn,
                    tuple((round(a[0] * 60), round(a[1] * 60)) for a in t_info["atks"]),
                    tuple((round(b[0] * 60), b[4]) for b in t_info.get("bullets", [])),
                )
                if 30640 <= aid_a <= 30655:
                    r2_sigs_1h[aid_a % 100] = sig
                elif 32640 <= aid_a <= 32655 and r2_sigs_1h.get(aid_a % 100) == sig:
                    continue
            anim = get_decoded_anim(hkx_bn)
            if anim is None:
                continue
            lbl = AOW_STAGE_LABELS.get(aid_a) or AOW_BUFFED_R2_LABELS.get(aid_a) or f"Skill ({aid_a})"
            grp_lbl = "2H" if (46000 <= aid_a < 47000 or 32640 <= aid_a <= 32655) else "Skill"
            c_paired = any(w.get("paired") for w in compat_weps)
            m_obj = build_move_entry(
                aid_a, grp_lbl, lbl, hkx_bn, anim, t_info, c_bvars, c_wc_int, ref_len, ref_base,
                paired_ms=c_paired, is_aow=True,
            )
            if not m_obj:
                continue
            used_3d_hkx[hkx_bn] = anim
            aow_moves.append(m_obj)

        aow_moves.sort(key=lambda m: (0 if m["aid"] >= 40000 else 1, m["aid"]))
        if not aow_moves:
            continue
        fp_l2 = max(0, int(sr["useMagicPoint_L2"].Value))
        fp_r1 = max(0, int(sr["useMagicPoint_R1"].Value))
        fp_r2 = max(0, int(sr["useMagicPoint_R2"].Value))
        best_saved = max((m["framesSaved"] for m in aow_moves), default=0)
        best_mv = max(aow_moves, key=lambda m: (m["framesSaved"], -m["startupF"]))
        ashes_out[str(sa_id)] = {
            "id": sa_id,
            "tae": tae_id,
            "name": aow_name,
            "kind": kind,
            "iconId": icon_id,
            "fp": [fp_l2, fp_r1, fp_r2],
            "allowedWtIds": allowed_wt,
            "allowedBids": allowed_bids if kind == "unique" else [],
            "refLen": ref_len,
            "refBase": ref_base,
            "maxSaved": best_saved,
            "bestMove": best_mv["label"],
            "bestDir": best_mv["turnDir"],
            "bestDeg": best_mv["turnDeg"],
            "moves": aow_moves,
        }

    # Attach summary per weapon (re-evaluated with that weapon's exact FLVER length!)
    weapons_out: Dict[str, dict] = {}
    for bid_s, wm in weapons_meta.items():
        ms = movesets_out.get(wm["mk"])
        if not ms:
            continue
        scale = wm["len"] / (ms["refLen"] or 1.0)
        best_saved = 0
        best_move = None
        best_dir = "Straight"
        best_deg = 0
        for mv in ms["moves"]:
            if abs(scale - 1.0) < 0.04:
                saved = mv["framesSaved"]
                tdir = mv["turnDir"]
                tdeg = mv["turnDeg"]
            else:
                # Quick scaled check
                s_frames = [[round(c * scale, 2) if idx < 4 else c for idx, c in enumerate(fr)] for fr in mv["frames"]]
                s_l = [[round(c * scale, 2) if idx < 4 else c for idx, c in enumerate(fr)] for fr in mv["framesL"]] if mv.get("framesL") else None
                ev = evaluate_dead_angle(s_frames, s_l, mv["startupF"], mv["hitR"], 0.78)
                saved = ev["framesSaved"]
                tdir = ev["turnDir"]
                tdeg = ev["turnDeg"]
            if saved > best_saved:
                best_saved = saved
                best_move = mv["label"]
                best_dir = tdir
                best_deg = tdeg
        if best_move is None:
            best_move = ms["moves"][0]["label"]
        weapons_out[bid_s] = {
            "id": wm["id"],
            "name": wm["name"],
            "wt": wm["wt"],
            "wtId": wm["wtId"],
            "mk": wm["mk"],
            "len": wm["len"],
            "atkMtrl": wm["atkMtrl"],
            "maxSaved": best_saved,
            "bestMove": best_move,
            "bestDir": best_dir,
            "bestDeg": best_deg,
        }
        if wm.get("paired"):
            weapons_out[bid_s]["paired"] = 1

    # Bundle standing idle + real enemy hitstun reaction animations (dmgLevel 0..11)
    for extra_hkx in [IDLE_HKX_NAME] + sorted(set(DAMAGE_REACTION_CLIPS.values())):
        if extra_hkx not in used_3d_hkx:
            dec_extra = get_decoded_anim(extra_hkx)
            if dec_extra is not None:
                used_3d_hkx[extra_hkx] = dec_extra

    # Export full 3D bone animations (err_moveset_anims3d.bin.gz) before disposing archives
    bone_name_to_hkx_idx = {str(bones[i].m_name): i for i in range(bones.Count)}
    anim3d_names = [nm for nm in ANIM3D_BONES if nm in bone_name_to_hkx_idx]
    anim3d_hkx_indices = [bone_name_to_hkx_idx[nm] for nm in anim3d_names]
    hkx_to_anim3d = {hi: ai for ai, hi in enumerate(anim3d_hkx_indices)}
    anim3d_parents: List[int] = []
    for hi in anim3d_hkx_indices:
        cur = parents[hi]
        remapped_p = -1
        while cur >= 0:
            if cur in hkx_to_anim3d:
                remapped_p = hkx_to_anim3d[cur]
                break
            cur = parents[cur]
        anim3d_parents.append(remapped_p)
    trans_bone_indices = [anim3d_names.index(nm) for nm in TRANS_BONE_NAMES if nm in anim3d_names]
    trans_hkx_indices = [bone_name_to_hkx_idx[anim3d_names[idx]] for idx in trans_bone_indices]
    anim3d_ref_t = [[round(ref_t[hi][0], 5), round(ref_t[hi][1], 5), round(ref_t[hi][2], 5)] for hi in anim3d_hkx_indices]
    anim3d_ref_r = [[round(ref_r[hi][0], 5), round(ref_r[hi][1], 5), round(ref_r[hi][2], 5), round(ref_r[hi][3], 5)] for hi in anim3d_hkx_indices]

    def _q_angle_deg(qa: Tuple[float, float, float, float], qb: Tuple[float, float, float, float]) -> float:
        d = abs(qa[0] * qb[0] + qa[1] * qb[1] + qa[2] * qb[2] + qa[3] * qb[3])
        return 2.0 * math.degrees(math.acos(min(1.0, d)))

    twist_indices = [bi for bi, nm in enumerate(anim3d_names) if "Twist" in nm]
    clip_blobs = bytearray()
    clip_table: Dict[str, List[int]] = {}
    fps_3d = 30
    for hkx_bn, dec_anim in sorted(used_3d_hkx.items()):
        tot_60 = max(1, int(round(dec_anim.duration * 60.0)))
        n_samples = max(2, int(round(dec_anim.duration * fps_3d)) + 1)
        off = len(clip_blobs)
        frame_ts = []
        frame_rs = []
        for si in range(n_samples):
            t_sec = dec_anim.duration if si == n_samples - 1 else min(dec_anim.duration, si / float(fps_3d))
            ts, rs = dec_anim.eval_bones_local(anim3d_hkx_indices, ref_t, ref_r, t_sec)
            frame_ts.append(ts)
            frame_rs.append(list(rs))

        # Repair isolated 1-frame Maya/Havok gimbal flip glitches on forearm/upper-arm twist bones
        if n_samples >= 3 and twist_indices:
            for bi in twist_indices:
                for si in range(1, n_samples - 1):
                    q_prev = frame_rs[si - 1][bi]
                    q_cur = frame_rs[si][bi]
                    q_next = frame_rs[si + 1][bi]
                    if (
                        _q_angle_deg(q_prev, q_cur) > 95.0
                        and _q_angle_deg(q_cur, q_next) > 95.0
                        and _q_angle_deg(q_prev, q_next) < 45.0
                    ):
                        dot_pn = (
                            q_prev[0] * q_next[0]
                            + q_prev[1] * q_next[1]
                            + q_prev[2] * q_next[2]
                            + q_prev[3] * q_next[3]
                        )
                        s_nxt = -1.0 if dot_pn < 0.0 else 1.0
                        mx = q_prev[0] + s_nxt * q_next[0]
                        my = q_prev[1] + s_nxt * q_next[1]
                        mz = q_prev[2] + s_nxt * q_next[2]
                        mw = q_prev[3] + s_nxt * q_next[3]
                        mn = math.sqrt(mx * mx + my * my + mz * mz + mw * mw) or 1.0
                        frame_rs[si][bi] = (mx / mn, my / mn, mz / mn, mw / mn)

        for si in range(n_samples):
            ts = frame_ts[si]
            rs = frame_rs[si]
            for qx, qy, qz, qw in rs:
                if qw < 0.0:
                    qx, qy, qz, qw = -qx, -qy, -qz, -qw
                clip_blobs.extend(struct.pack(
                    "<4h",
                    max(-32767, min(32767, int(round(qx * 32767.0)))),
                    max(-32767, min(32767, int(round(qy * 32767.0)))),
                    max(-32767, min(32767, int(round(qz * 32767.0)))),
                    max(-32767, min(32767, int(round(qw * 32767.0)))),
                ))
            for tb_pos_idx in trans_bone_indices:
                tx, ty, tz = ts[tb_pos_idx]
                clip_blobs.extend(struct.pack(
                    "<3h",
                    max(-32000, min(32000, int(round(tx * 2000.0)))),
                    max(-32000, min(32000, int(round(ty * 2000.0)))),
                    max(-32000, min(32000, int(round(tz * 2000.0)))),
                ))
        clip_table[hkx_bn] = [off, n_samples, fps_3d, tot_60]

    anim3d_hdr = {
        "bones": anim3d_names,
        "parents": anim3d_parents,
        "refTrans": anim3d_ref_t,
        "refRot": anim3d_ref_r,
        "transBoneIndices": trans_bone_indices,
        "quatFmt": "i16",
        "clips": clip_table,
        "idleClip": IDLE_HKX_NAME if IDLE_HKX_NAME in clip_table else "",
        "reactionClips": {str(k): v for k, v in DAMAGE_REACTION_CLIPS.items() if v in clip_table},
    }
    hdr_bytes = json.dumps(anim3d_hdr, separators=(",", ":")).encode("utf-8")
    with gzip.open(ANIM3D_OUT_PATH, "wb", compresslevel=9) as fh:
        fh.write(b"ERA4")
        fh.write(struct.pack("<I", len(hdr_bytes)))
        fh.write(hdr_bytes)
        fh.write(clip_blobs)

    # Extract compact FXR/ffxreslist metadata (vfxMeta) for all referenced bullet VFX IDs
    print(f"[5/5] Extracting FXR VFX metadata for {len(used_vfx_ids)} bullet SFX IDs...")
    vfx_meta: Dict[str, dict] = {}
    if used_vfx_ids:
        vfx_bundles: List[Tuple[str, Any]] = []
        err_sfx_dir = os.path.join(ERR_ROOT, "mod", "sfx")
        if os.path.isdir(err_sfx_dir):
            for fn in sorted(os.listdir(err_sfx_dir)):
                if fn.lower().endswith(".ffxbnd.dcx"):
                    try:
                        vfx_bundles.append((fn, BND4Reader(os.path.join(err_sfx_dir, fn))))
                    except Exception:
                        pass
        for vp in ("/sfx/sfxbnd_commoneffects.ffxbnd.dcx", "/sfx/sfxbnd_commoneffects_dlc02.ffxbnd.dcx"):
            if vfs.FileExists(vp):
                try:
                    vfx_bundles.append((vp, BND4Reader(vfs.ReadFile(vp))))
                except Exception:
                    pass

        fxr_entry_map: Dict[int, Tuple[Any, Any]] = {}
        reslist_entry_map: Dict[int, Tuple[Any, Any]] = {}
        for _bn, vrdr in vfx_bundles:
            for fe in vrdr.Files:
                fn = os.path.basename(str(fe.Name).replace("\\", "/")).lower()
                if fn.endswith(".fxr") and fn.startswith("f"):
                    st = fn[:-4].lstrip("f")
                    if st.isdigit():
                        sid = int(st)
                        if sid in used_vfx_ids and sid not in fxr_entry_map:
                            fxr_entry_map[sid] = (vrdr, fe)
                elif fn.endswith(".ffxreslist") and fn.startswith("f"):
                    st = fn[:-11].lstrip("f")
                    if st.isdigit():
                        sid = int(st)
                        if sid in used_vfx_ids and sid not in reslist_entry_map:
                            reslist_entry_map[sid] = (vrdr, fe)

        def _extract_fxr_meta(fxr_obj, reslist_meshes: List[str], reslist_texs: Set[str]) -> Dict[str, Any]:
            cols: List[Tuple[float, float, float, float, float]] = []
            end_cols: List[Tuple[float, float, float, float]] = []
            layers_raw: List[Tuple[str, int, int, int, int, Optional[Tuple[float, float, float]]]] = []

            def _score_color(r: float, g: float, b: float) -> Optional[Tuple[float, float, float, float]]:
                if not (0.0 <= r <= 20.0 and 0.0 <= g <= 20.0 and 0.0 <= b <= 20.0):
                    return None
                mx = max(r, g, b)
                mn = min(r, g, b)
                if mx <= 0.06 or (mx > 4.0 and (mx - mn) < 0.08):
                    return None
                return (r, g, b, mx - mn)

            def _norm_rgb(r: float, g: float, b: float) -> List[float]:
                pk = max(r, g, b, 1.0)
                return [
                    round(max(0.0, min(1.0, r / pk)), 2),
                    round(max(0.0, min(1.0, g / pk)), 2),
                    round(max(0.0, min(1.0, b / pk)), 2),
                ]

            def _walk(node, dp: int = 0):
                if node is None or dp > 12:
                    return
                for act in getattr(node, "Actions", ()):
                    aid = int(getattr(act, "Id", -1))
                    f1 = [getattr(fd, "Value", None) for fd in getattr(act, "Fields1", ())]
                    p_all = tuple(getattr(act, "Properties1", ())) + tuple(getattr(act, "Properties2", ()))
                    act_cols: List[Tuple[float, float, float, float]] = []
                    scalar_tex = 0
                    for prop in p_all:
                        pt = str(getattr(prop, "Type", getattr(prop, "PropertyType", "")))
                        it = str(getattr(prop, "InterpolationType", ""))
                        flds = [getattr(fd, "Value", None) for fd in getattr(prop, "Fields", ())]
                        if "Color" in pt:
                            if it == "Constant" and len(flds) >= 3 and all(isinstance(v, (int, float)) and math.isfinite(float(v)) for v in flds[:3]):
                                sc = _score_color(float(flds[0]), float(flds[1]), float(flds[2]))
                                if sc:
                                    act_cols.append(sc)
                                    cols.append((sc[0], sc[1], sc[2], sc[3], max(sc[0], sc[1], sc[2])))
                            elif it in ("Linear", "Curve1", "Curve2") and len(flds) >= 5:
                                # SoulsFormats FXR Color curves store [stopCount, r0,g0,b0,a0, r1,g1,b1,a1, times...]
                                stop_vals: List[Tuple[float, float, float, float]] = []
                                for off in (1, 5):
                                    if off + 3 <= len(flds):
                                        seg = flds[off : off + 3]
                                        if all(isinstance(v, (int, float)) and math.isfinite(float(v)) for v in seg):
                                            sc = _score_color(float(seg[0]), float(seg[1]), float(seg[2]))
                                            if sc:
                                                stop_vals.append(sc)
                                if stop_vals:
                                    act_cols.append(stop_vals[0])
                                    cols.append((stop_vals[0][0], stop_vals[0][1], stop_vals[0][2], stop_vals[0][3], max(stop_vals[0][:3])))
                                    if len(stop_vals) >= 2:
                                        end_cols.append(stop_vals[-1])
                        elif len(flds) == 1 and isinstance(flds[0], (int, float)) and scalar_tex == 0:
                            fv = float(flds[0])
                            if math.isfinite(fv) and abs(fv - round(fv)) < 1e-4 and 10000 <= int(round(fv)) <= 99999:
                                scalar_tex = int(round(fv))

                    tex_id = 0
                    cols_n = 1
                    frames_n = 1
                    blend_v = 1
                    if aid == 603:
                        blend_v = int(f1[0]) if len(f1) > 0 and isinstance(f1[0], int) else 1
                        if len(f1) > 1 and isinstance(f1[1], int) and 10000 <= f1[1] <= 99999:
                            tex_id = f1[1]
                        elif scalar_tex > 0:
                            tex_id = scalar_tex
                        cols_n = int(f1[6]) if len(f1) > 7 and isinstance(f1[6], int) and 1 <= f1[6] <= 16 else 1
                        frames_n = int(f1[7]) if len(f1) > 7 and isinstance(f1[7], int) and 1 <= f1[7] <= 256 else cols_n * cols_n
                    elif aid == 604:
                        blend_v = int(f1[0]) if len(f1) > 0 and isinstance(f1[0], int) else 1
                        if len(f1) > 1 and isinstance(f1[1], int) and 10000 <= f1[1] <= 99999:
                            tex_id = f1[1]
                        elif len(f1) > 2 and isinstance(f1[2], int) and 10000 <= f1[2] <= 99999:
                            tex_id = f1[2]
                        cols_n = int(f1[6]) if len(f1) > 7 and isinstance(f1[6], int) and 1 <= f1[6] <= 16 else 1
                        frames_n = int(f1[7]) if len(f1) > 7 and isinstance(f1[7], int) and 1 <= f1[7] <= 256 else cols_n * cols_n
                    elif aid == 600:
                        tex_id = scalar_tex
                        cols_n = int(f1[3]) if len(f1) > 4 and isinstance(f1[3], int) and 1 <= f1[3] <= 16 else 1
                        frames_n = int(f1[4]) if len(f1) > 4 and isinstance(f1[4], int) and 1 <= f1[4] <= 256 else cols_n * cols_n

                    if tex_id > 0:
                        t_stem = f"s{tex_id:05d}_a"
                        if (not reslist_texs) or (t_stem in reslist_texs):
                            rows_n = max(1, (frames_n + cols_n - 1) // cols_n)
                            is_add = 0 if blend_v == 2 else 1
                            a_col = (act_cols[0][0], act_cols[0][1], act_cols[0][2]) if act_cols else None
                            layers_raw.append((t_stem, cols_n, rows_n, max(1, frames_n), is_add, a_col))

                for ef in getattr(node, "Effects", ()):
                    _walk(ef, dp + 1)
                for sub in getattr(node, "Containers", ()):
                    _walk(sub, dp + 1)

            _walk(fxr_obj.RootContainer)
            out: Dict[str, Any] = {}
            if cols:
                # Score chromatic saturation strongly so frost blue / blood red / flame beat white specular highlights
                cols.sort(key=lambda c: (c[3] * 3.0 + min(c[4], 1.2) * 0.25), reverse=True)
                top = [c for c in cols if c[3] >= 0.08][:3] or cols[:2]
                ar = sum(c[0] for c in top) / len(top)
                ag = sum(c[1] for c in top) / len(top)
                ab = sum(c[2] for c in top) / len(top)
                out["rgb"] = _norm_rgb(ar, ag, ab)
                if end_cols:
                    end_cols.sort(key=lambda c: (c[3] * 3.0 + max(c[:3]) * 0.2), reverse=True)
                    ec = _norm_rgb(end_cols[0][0], end_cols[0][1], end_cols[0][2])
                    if ec != out["rgb"]:
                        out["rgb2"] = ec

            # Deduplicate emitter layers, preferring animated flipbooks first then secondary sparks
            dedup_layers: List[Tuple[str, int, int, int, int]] = []
            seen_stems: Set[str] = set()
            sorted_layers = sorted(
                layers_raw,
                key=lambda x: (1 if x[3] > 1 else 0, 1 if x[0] != "s00001_a" else 0, x[3]),
                reverse=True,
            )
            for t_stem, c_n, r_n, f_n, is_add, _ac in sorted_layers:
                if t_stem in seen_stems:
                    continue
                seen_stems.add(t_stem)
                dedup_layers.append((t_stem, c_n, r_n, f_n, is_add))
                if len(dedup_layers) >= 2:
                    break

            if dedup_layers:
                out["tex"] = dedup_layers[0][0]
                if dedup_layers[0][1] > 1 or dedup_layers[0][3] > 1:
                    out["grid"] = [dedup_layers[0][1], dedup_layers[0][2], dedup_layers[0][3]]
                out["layers"] = [list(x) for x in dedup_layers]
            elif reslist_texs:
                spec_t = sorted(t for t in reslist_texs if t != "s00001_a")
                out["tex"] = spec_t[0] if spec_t else sorted(reslist_texs)[0]

            if reslist_meshes:
                spec_m = [m for m in reslist_meshes if m != "s80201"]
                out["mesh"] = spec_m[0] if spec_m else reslist_meshes[0]
            return out

        for sid in sorted(used_vfx_ids):
            res_meshes: List[str] = []
            res_texs: Set[str] = set()
            if sid in reslist_entry_map:
                vrdr, fe = reslist_entry_map[sid]
                try:
                    txt = bytes(vrdr.ReadFile(fe).ToArray()).decode("utf-8", errors="ignore")
                    for ln in txt.splitlines():
                        ls = ln.strip().lower()
                        if ls.endswith(".sib"):
                            res_meshes.append(os.path.basename(ls)[:-4])
                        elif ls.endswith(".tif"):
                            bn_t = os.path.basename(ls)[:-4]
                            if not bn_t.endswith(("_n", "_r", "_m", "_3m")):
                                res_texs.add(bn_t)
                except Exception:
                    pass
            ent_m: Dict[str, Any] = {}
            if sid in fxr_entry_map:
                vrdr, fe = fxr_entry_map[sid]
                try:
                    fxr_obj = SoulsFile[FXR3].Read(vrdr.ReadFile(fe))
                    ent_m = _extract_fxr_meta(fxr_obj, res_meshes, res_texs)
                except Exception:
                    ent_m = {}
            if not ent_m:
                if res_meshes:
                    spec_m = [m for m in res_meshes if m != "s80201"]
                    ent_m["mesh"] = spec_m[0] if spec_m else res_meshes[0]
                if res_texs:
                    spec_t = sorted(t for t in res_texs if t != "s00001_a")
                    ent_m["tex"] = spec_t[0] if spec_t else sorted(res_texs)[0]
            if ent_m:
                vfx_meta[str(sid)] = ent_m

        for _bn, vrdr in vfx_bundles:
            vrdr.Dispose()

    # Cleanup BND4Readers
    sk_rdr.Dispose()
    for _nm, rdr, _ser in archive_defs:
        rdr.Dispose()

    payload = {
        "version": 3,
        "mod": str(wdata.get("mod") or "ERR v2.3.10.1"),
        "weaponTypes": wdata.get("weaponTypes") or {},
        "movesets": movesets_out,
        "weapons": weapons_out,
        "ashesOfWar": ashes_out,
        "weaponModels": weapon_models,
        "armorModels": armor_models,
        "vfxMeta": vfx_meta,
    }
    with gzip.open(OUT_PATH, "wt", encoding="utf-8", compresslevel=9) as fh:
        json.dump(payload, fh, separators=(",", ":"))

    elapsed = time.time() - t_start
    sz_kb = os.path.getsize(OUT_PATH) / 1024.0
    anim_mb = os.path.getsize(ANIM3D_OUT_PATH) / (1024.0 * 1024.0)
    print(
        f"SWEEP_EXTRACT_OK: movesets={len(movesets_out)}, weapons={len(weapons_out)}, ashes={len(ashes_out)}, "
        f"decoded_hkx={len(decoded_anim_cache)}, clips_3d={len(clip_table)}, bones_3d={len(anim3d_names)}, "
        f"sweeps={sz_kb:.1f}KB, anims3d={anim_mb:.2f}MB, time={elapsed:.1f}s"
    )

    # Diagnostic sanity check on iconic weapons (incl. Knight's Greatsword custom 2H light)
    for bid_s in ("3050000", "3110000", "4020000", "9000000", "9020000", "15040000", "15000000", "18030000"):
        wo = weapons_out.get(bid_s)
        if not wo:
            continue
        ms = movesets_out[wo["mk"]]
        r1 = next((m for m in ms["moves"] if m["aid"] == 30000), ms["moves"][0])
        print(
            f"  {wo['name']:24s} ({wo['wt']}, L={wo['len']:.2f}m, mk={wo['mk']}): "
            f"1H R1 -> {r1['hkx']} cancel=f{r1['cancelF']} blend={r1['blendF']}f sfx={len(r1.get('sfx', []))}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
