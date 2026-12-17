"""High-Quality Clouded Mirror NPC Portrait Auto-Capture Tool.

Usage (while standing at the Clouded Mirror in Roundtable Hold, offline, helmet unequipped):
  1. Open Elden Ring in Borderless Windowed mode (1080p / 1440p / 4K).
  2. Stand at the Clouded Mirror -> Cosmetics -> hover over "Detailed Appearance"
     (or "Hair"), unequip any helmet/hood, and zoom/rotate the camera on the face.
  3. Test 3 NPCs first to verify framing & refresh:
       python capture_npc_portraits.py --test 3
     Check the generated images in npc_portraits_hq/ (and adjust --crop if needed).
  4. Capture all 153 NPCs & Starting Templates and rebuild err_npc_portraits.json.gz:
       python capture_npc_portraits.py

Safety:
  - Refuses to run if Easy Anti-Cheat is active.
  - Automatically snapshots your original character before touching anything
    (and saves a backup file _orig_face_backup.bin) and ALWAYS restores your
    original look when finished or if interrupted with Ctrl+C.
  - Supports --resume to continue from where you left off.
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import ctypes.wintypes as wt
import gzip
import io
import json
import os
import re
import sys
import time
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageGrab, ImageOps

import face_studio
import memory_reader

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRESETS_PATH = os.path.join(BASE_DIR, "err_npc_presets.json.gz")
OUT_ARCHIVE = os.path.join(BASE_DIR, "err_npc_portraits.json.gz")
HQ_DIR = os.path.join(BASE_DIR, "npc_portraits_hq")
ORIG_BACKUP_BIN = os.path.join(BASE_DIR, "_orig_face_backup.bin")

_user32 = ctypes.WinDLL("user32", use_last_error=True)

# DirectInput scan codes for reliable in-game menu navigation
SC_ENTER = 0x1C
SC_ESC = 0x01
SC_RIGHT = 0x4D
SC_LEFT = 0x4B

_INPUT_KEYBOARD = 1
_KEYEVENTF_SCANCODE = 0x0008
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_EXTENDEDKEY = 0x0001


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("_pad", ctypes.c_byte * 32)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUT_UNION)]


def _send_scancode(scan: int, extended: bool = False, hold_s: float = 0.045) -> None:
    flags = _KEYEVENTF_SCANCODE | (_KEYEVENTF_EXTENDEDKEY if extended else 0)
    down = _INPUT(_INPUT_KEYBOARD, _INPUT_UNION(ki=_KEYBDINPUT(0, scan, flags, 0, 0)))
    up = _INPUT(_INPUT_KEYBOARD, _INPUT_UNION(ki=_KEYBDINPUT(0, scan, flags | _KEYEVENTF_KEYUP, 0, 0)))
    _user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(_INPUT))
    time.sleep(hold_s)
    _user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(_INPUT))


def _find_elden_ring_hwnd(pid: int) -> Optional[int]:
    """Locate the main visible window handle for eldenring.exe."""
    found: List[int] = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _cb(hwnd, _lp):
        if not _user32.IsWindowVisible(hwnd):
            return True
        wpid = wt.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if wpid.value == pid:
            rect = wt.RECT()
            _user32.GetClientRect(hwnd, ctypes.byref(rect))
            if (rect.right - rect.left) >= 640 and (rect.bottom - rect.top) >= 480:
                found.append(int(hwnd))
        return True

    _user32.EnumWindows(_cb, 0)
    return found[0] if found else None


def _get_client_screen_box(hwnd: int) -> Tuple[int, int, int, int]:
    """Return (left, top, right, bottom) screen coordinates of the game's client area."""
    rect = wt.RECT()
    _user32.GetClientRect(hwnd, ctypes.byref(rect))
    pt1 = wt.POINT(rect.left, rect.top)
    pt2 = wt.POINT(rect.right, rect.bottom)
    _user32.ClientToScreen(hwnd, ctypes.byref(pt1))
    _user32.ClientToScreen(hwnd, ctypes.byref(pt2))
    return (int(pt1.x), int(pt1.y), int(pt2.x), int(pt2.y))


def _focus_window(hwnd: int) -> None:
    _user32.ShowWindow(hwnd, 9)  # SW_RESTORE if minimized
    _user32.SetForegroundWindow(hwnd)
    time.sleep(0.25)


def _safe_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "npc"


def _grab_portrait(
    hwnd: int,
    crop_fracs: Tuple[float, float, float, float],
) -> Image.Image:
    """Capture the cropped face-portrait region from the Elden Ring window."""
    l, t, r, b = _get_client_screen_box(hwnd)
    w, h = r - l, b - t
    x1 = l + int(round(w * crop_fracs[0]))
    y1 = t + int(round(h * crop_fracs[1]))
    x2 = l + int(round(w * crop_fracs[2]))
    y2 = t + int(round(h * crop_fracs[3]))
    return ImageGrab.grab(bbox=(x1, y1, x2, y2), all_screens=True).convert("RGB")


def _rebuild_archive_from_hq_dir(presets: List[dict]) -> int:
    """Pack all captured HQ PNGs into err_npc_portraits.json.gz (320x380, JPEG q=92)."""
    existing: Dict[str, str] = {}
    if os.path.isfile(OUT_ARCHIVE):
        try:
            with gzip.open(OUT_ARCHIVE, "rt", encoding="utf-8") as gz:
                loaded = json.load(gz)
                if isinstance(loaded, dict):
                    existing = loaded
        except Exception:
            existing = {}

    updated = 0
    for p in presets:
        pid = p["id"]
        png_path = os.path.join(HQ_DIR, f"{pid}_{_safe_filename(p['name'])}.png")
        if not os.path.isfile(png_path):
            continue
        im = Image.open(png_path).convert("RGB")
        im_app = ImageOps.fit(im, (320, 380), method=Image.Resampling.LANCZOS, centering=(0.5, 0.42))
        buf = io.BytesIO()
        im_app.save(buf, format="JPEG", quality=92, subsampling=0, optimize=True)
        existing[pid] = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        updated += 1

    with gzip.open(OUT_ARCHIVE, "wt", encoding="utf-8", compresslevel=9) as gz:
        json.dump(existing, gz, separators=(",", ":"))
    return updated


def main() -> None:
    parser = argparse.ArgumentParser(description="Capture high-quality Clouded Mirror NPC portraits from Elden Ring.")
    parser.add_argument("--test", type=int, default=0, help="Capture only N iconic NPCs first to verify framing (e.g. --test 3)")
    parser.add_argument("--resume", action="store_true", help="Skip NPCs that already have a PNG in npc_portraits_hq/")
    parser.add_argument("--pack-only", action="store_true", help="Only rebuild err_npc_portraits.json.gz from existing npc_portraits_hq/*.png")
    parser.add_argument(
        "--crop",
        type=str,
        default="0.54,0.12,0.82,0.66",
        help="Normalized crop box x1,y1,x2,y2 of the Clouded Mirror face area (default: 0.54,0.12,0.82,0.66)",
    )
    parser.add_argument(
        "--refresh-mode",
        choices=("submenu", "slider", "none"),
        default="submenu",
        help="How to trigger Elden Ring's 3D mirror rebuild after writing FaceData (default: submenu = Enter then Esc)",
    )
    parser.add_argument("--delay", type=float, default=0.45, help="Seconds to wait after refresh before capturing (default: 0.45)")
    parser.add_argument("--online-safe", action="store_true", help="Clamp NPC-only parts while capturing (default: off = authentic NPC look)")
    args = parser.parse_args()

    with gzip.open(PRESETS_PATH, "rt", encoding="utf-8") as gz:
        presets = json.load(gz)["presets"]

    os.makedirs(HQ_DIR, exist_ok=True)

    if args.pack_only:
        n = _rebuild_archive_from_hq_dir(presets)
        print(f"Packed {n} high-quality portraits into {OUT_ARCHIVE} ({os.path.getsize(OUT_ARCHIVE):,} bytes).")
        return

    try:
        crop_fracs = tuple(float(x.strip()) for x in args.crop.split(","))
        assert len(crop_fracs) == 4 and 0.0 <= crop_fracs[0] < crop_fracs[2] <= 1.0 and 0.0 <= crop_fracs[1] < crop_fracs[3] <= 1.0
    except Exception:
        print("Invalid --crop format. Use x1,y1,x2,y2 with values between 0.0 and 1.0 (e.g. 0.54,0.12,0.82,0.66).")
        sys.exit(1)

    if memory_reader._is_eac_running():
        print("ERROR: Easy Anti-Cheat is running. Launch Elden Ring offline before capturing portraits.")
        sys.exit(1)

    mr = memory_reader.EldenRingMemoryReader()
    if not mr.ensure_attached():
        print("ERROR: Could not attach to eldenring.exe. Make sure Elden Ring is running offline.")
        sys.exit(1)

    hwnd = _find_elden_ring_hwnd(mr._pid)
    if not hwnd:
        print("ERROR: Could not find the Elden Ring window. Use Borderless Windowed or Windowed mode.")
        mr.close()
        sys.exit(1)

    live = mr.read_live_appearances()
    if not live or not live.get("activeFaceBytes"):
        print("ERROR: Load into your character and open the Clouded Mirror first.")
        mr.close()
        sys.exit(1)

    orig_face_bytes = live["activeFaceBytes"]
    with open(ORIG_BACKUP_BIN, "wb") as fh:
        fh.write(orig_face_bytes)
    print(f"Backed up original look for '{live['characterName']}' -> {ORIG_BACKUP_BIN}")

    if args.test > 0:
        priority = ["Millicent", "Sorceress Sellen", "Needle Knight Leda", "Sir Ansbach", "Patches"]
        chosen = [p for nm in priority for p in presets if p["name"] == nm][: args.test]
        if len(chosen) < args.test:
            chosen.extend([p for p in presets if p not in chosen][: args.test - len(chosen)])
        queue = chosen
    else:
        queue = list(presets)

    print(f"\nReady to capture {len(queue)} portrait(s) using refresh-mode='{args.refresh_mode}', crop={crop_fracs}.")
    print("Make sure your character is at the Clouded Mirror, helmet unequipped, hovering over 'Detailed Appearance'.")
    print("Starting in 4 seconds... (Press Ctrl+C anytime to stop safely and restore your original look)")
    time.sleep(4.0)
    _focus_window(hwnd)

    captured = 0
    try:
        for idx, p in enumerate(queue, 1):
            pid = p["id"]
            fname = f"{pid}_{_safe_filename(p['name'])}.png"
            out_png = os.path.join(HQ_DIR, fname)
            if args.resume and os.path.isfile(out_png):
                continue

            face_bytes, _notes = face_studio.sliders_to_face_bytes(
                p["sliders"],
                online_safe=bool(args.online_safe),
            )
            res = mr.write_live_face_data(face_bytes, target_kind="character", target_index=0)
            if not res.get("ok"):
                print(f"[{idx}/{len(queue)}] Skipped {p['name']}: {res.get('error')}")
                continue

            if args.refresh_mode == "submenu":
                _send_scancode(SC_ENTER)
                time.sleep(args.delay)
                im = _grab_portrait(hwnd, crop_fracs)
                _send_scancode(SC_ESC)
                time.sleep(0.18)
            elif args.refresh_mode == "slider":
                _send_scancode(SC_RIGHT, extended=True)
                time.sleep(0.08)
                _send_scancode(SC_LEFT, extended=True)
                time.sleep(args.delay)
                im = _grab_portrait(hwnd, crop_fracs)
            else:
                time.sleep(args.delay)
                im = _grab_portrait(hwnd, crop_fracs)

            # Save crisp high-res PNG (440x520) for GitHub & archiving
            im_hq = ImageOps.fit(im, (440, 520), method=Image.Resampling.LANCZOS, centering=(0.5, 0.45))
            im_hq.save(out_png, format="PNG", optimize=True)
            captured += 1
            print(f"[{idx:3d}/{len(queue)}] Captured: {p['name']} -> {fname}")
    except KeyboardInterrupt:
        print("\nInterrupted by user — restoring your original character look...")
    finally:
        # Always restore original character look
        r_rest = mr.write_live_face_data(orig_face_bytes, target_kind="character", target_index=0)
        if r_rest.get("ok"):
            if args.refresh_mode == "submenu":
                _send_scancode(SC_ENTER)
                time.sleep(0.25)
                _send_scancode(SC_ESC)
            print(f"Restored original look for '{live['characterName']}'!")
        mr.close()

    if captured > 0:
        n_packed = _rebuild_archive_from_hq_dir(presets)
        print(f"\nDone! Captured {captured} portrait(s) in {HQ_DIR}")
        print(f"Updated {OUT_ARCHIVE} ({os.path.getsize(OUT_ARCHIVE):,} bytes, {n_packed} HQ portraits packed).")
        if args.test > 0:
            print("Inspect the test PNGs in npc_portraits_hq/ — if framing looks great, run without --test to capture all 153!")


if __name__ == "__main__":
    main()
