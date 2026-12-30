#!/usr/bin/env python3
"""Luminous Hub — All-in-one PSP EBOOT updater, health checker & script rebuilder for the Luminous Series.

Detects your PSP Memory Stick / SD card on Windows & Linux, scans all 11 Luminous Series ports
(Rabbit, Rabbits, Song, Milk, Prohibited, Black, Agape, Dead, Totono, Muramasa, Clown),
checks GitHub Releases for the latest EBOOT.PBP, and updates them cleanly WITHOUT touching
data/ or save files.

Zero copyrighted game assets are included, bundled, or uploaded (MIT License).
"""

from __future__ import annotations

import argparse
import ctypes
import errno
import importlib
import io
import json
import os
import shutil
import ssl
import string
import struct
import subprocess
import sys
import tempfile
import threading
import webbrowser
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.request import Request, urlopen

APP_VERSION = "0.2.6"
GITHUB_OWNER = "nikita-crt"
HUB_REPO = "LuminousHub"

REBUILD_SUPPORTED = (
    "LuminousRabbit",
    "LuminousRabbits",
    "LuminousSong",
    "LuminousMilk",
    "LuminousProhibited",
    "LuminousBlack",
    "LuminousAgape",
    "LuminousDead",
    "YouMeAndLuminous",
    "LuminousMuramasa",
    "LuminousClown",
)


@dataclass(frozen=True)
class LuminousProject:
    slug: str
    title: str
    game_name: str
    accent: str
    min_scripts: int
    has_voices: bool
    has_videos: bool = False


PROJECTS: list[LuminousProject] = [
    LuminousProject("LuminousRabbit",     "Luminous Rabbit",     "Yosuga no Sora",               "#6B9BFF", 300, True,  True),
    LuminousProject("LuminousRabbits",    "Luminous Rabbits",    "Haruka na Sora",               "#9EC5FF", 110, True,  True),
    LuminousProject("LuminousSong",       "Luminous Song",       "Saya no Uta",                  "#D06678", 55,  True,  False),
    LuminousProject("LuminousMilk",       "Luminous Milk",       "Milk inside a bag of milk",    "#DA6AD2", 20,  False, False),
    LuminousProject("LuminousProhibited", "Luminous Prohibited", "euphoria",                     "#6BB8F2", 450, True,  True),
    LuminousProject("LuminousBlack",      "Luminous Black",      "Bible Black",                  "#D4A448", 11,  True,  False),
    LuminousProject("LuminousAgape",      "Luminous Agape",      "Maggot Baits",                 "#E4862A", 170, True,  True),
    LuminousProject("LuminousDead",       "Luminous Dead",       "Dead Days",                    "#56B89A", 200, True,  True),
    LuminousProject("YouMeAndLuminous",   "You Me and Luminous", "You and Me and Her (Totono)",  "#FF5C8A", 671, True,  True),
    LuminousProject("LuminousMuramasa",   "Luminous Muramasa",   "Full Metal Daemon Muramasa",   "#D93848", 883, True,  True),
    LuminousProject("LuminousClown",      "Luminous Clown",      "Gore Screaming Show",          "#CC3044", 15,  True,  False),
]


def _config_path() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "LuminousHub" / "config.json"


def load_config() -> dict:
    p = _config_path()
    try:
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def save_config(cfg: dict) -> None:
    p = _config_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _no_window_kwargs() -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


def _parse_version(tag: str) -> tuple[int, ...]:
    nums: list[int] = []
    for part in tag.lstrip("vV").split("."):
        try:
            nums.append(int(part))
        except ValueError:
            break
    return tuple(nums) or (0,)


def _make_ssl_context() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _is_psp_root(path: Path) -> bool:
    try:
        return (path / "PSP").is_dir() and (
            (path / "PSP" / "GAME").is_dir()
            or (path / "MEMSTICK.IND").is_file()
            or (path / "MSTK_PRO.IND").is_file()
        )
    except OSError:
        return False


def detect_psp_roots() -> list[Path]:
    found: list[Path] = []
    if os.name == "nt":
        # Suppress Windows "Insert a disk into drive X:" system error popups during scan.
        try:
            k32 = ctypes.windll.kernel32
            prev_mode = k32.SetErrorMode(0x0001 | 0x8000)
            mask = int(k32.GetLogicalDrives())
            try:
                for idx, letter in enumerate(string.ascii_uppercase):
                    if not (mask & (1 << idx)):
                        continue
                    drive = f"{letter}:\\"
                    dtype = int(k32.GetDriveTypeW(drive))
                    # 2 = DRIVE_REMOVABLE (USB/SD/PSP), 3 = DRIVE_FIXED (mounted image/disk)
                    if dtype not in (2, 3):
                        continue
                    root = Path(drive)
                    if _is_psp_root(root):
                        found.append(root)
            finally:
                k32.SetErrorMode(prev_mode)
            return found
        except Exception:
            for letter in string.ascii_uppercase:
                root = Path(f"{letter}:\\")
                try:
                    if root.exists() and _is_psp_root(root):
                        found.append(root)
                except OSError:
                    pass
    else:
        for base in (Path("/run/media"), Path("/media"), Path("/mnt")):
            if not base.is_dir():
                continue
            try:
                children = list(base.iterdir())
            except PermissionError:
                continue
            for child in children:
                if _is_psp_root(child):
                    found.append(child)
                elif child.is_dir():
                    try:
                        for sub in child.iterdir():
                            if _is_psp_root(sub):
                                found.append(sub)
                    except PermissionError:
                        pass
    return found


def resolve_psp_game_dir(raw_path: Path) -> Path:
    """Resolve user-chosen PSP path into <root>/PSP/GAME even if volume label is 'PSP'."""
    if _is_psp_root(raw_path):
        return raw_path / "PSP" / "GAME"
    if raw_path.name.upper() == "GAME" and _is_psp_root(raw_path.parent):
        return raw_path.parent / "PSP" / "GAME"
    if raw_path.name.upper() == "PSP" and (raw_path / "GAME").is_dir():
        return raw_path / "GAME"
    if raw_path.name.upper() == "GAME" and raw_path.parent.name.upper() == "PSP":
        return raw_path
    return raw_path


def open_folder(path: Path) -> None:
    if not path.exists():
        return
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def _read_lrpk_count(pak_path: Path) -> int:
    if not pak_path.is_file():
        return 0
    try:
        with pak_path.open("rb") as f:
            hdr = f.read(24)
        if len(hdr) < 24 or hdr[:4] != b"LRPK":
            return 0
        return int(struct.unpack_from("<I", hdr, 8)[0])
    except Exception:
        return 0


def _count_movies(movies_dir: Path) -> int:
    if not movies_dir.is_dir():
        return 0
    return sum(
        1
        for d in movies_dir.iterdir()
        if d.is_dir() and ((d / "video.mpg").is_file() or (d / "video.lrmv").is_file())
    )


def _validate_pc_source(slug: str, cand: Path) -> bool:
    if not cand.is_dir():
        return False
    if slug == "LuminousRabbit":
        return (cand / "data.xp3").is_file()
    if slug == "LuminousRabbits":
        return (cand / "system" / "Haruka.csx").is_file() or (cand / "Haruka.csx").is_file()
    if slug == "LuminousSong":
        return (cand / "nss.npa").is_file()
    if slug == "LuminousMilk":
        return (cand / "game" / "archive.rpa").is_file() or (cand / "archive.rpa").is_file()
    if slug == "LuminousBlack":
        return (cand / "A98SYS.PAK").is_file() or (cand / "BBLACK" / "A98SYS.PAK").is_file()
    if slug == "LuminousProhibited":
        return any((cand / rel).is_file() for rel in ("pac/bn.ypf", "bn.ypf"))
    if slug == "LuminousAgape":
        return any((cand / rel).is_file() for rel in ("pac/script.ypf", "script.ypf", "pac/bn.ypf", "bn.ypf"))
    if slug == "LuminousDead":
        return any((cand / rel).is_file() for rel in ("pac/bn.ypf", "bn.ypf"))
    if slug == "LuminousClown":
        return (cand / "spt").is_dir() and any((cand / "spt").glob("*.spt"))
    if slug in ("YouMeAndLuminous", "LuminousMuramasa"):
        return (cand / "script.npk").is_file()
    return False


def _find_pc_source_in_root(slug: str, search_root: Path) -> Optional[Path]:
    """Locate the user's PC game folder inside a user-selected directory."""
    if not search_root.is_dir():
        return None
    if _validate_pc_source(slug, search_root):
        return search_root
    candidates: dict[str, list[Path]] = {
        "LuminousRabbit": [
            search_root / "01_Yosuga_no_Sora" / "PC_Yosuga_no_Sora" / "Yosuga no Sora",
            search_root / "01_Yosuga_no_Sora" / "Yosuga no Sora",
            search_root / "Yosuga no Sora",
        ],
        "LuminousRabbits": [
            search_root / "06_Haruka_na_Sora" / "Haruka na Sora",
            search_root / "Haruka na Sora",
        ],
        "LuminousSong": [
            search_root / "08_Saya_no_Uta" / "SayanoUta" / "Saya no Uta",
            search_root / "08_Saya_no_Uta" / "Saya no Uta",
            search_root / "SayanoUta" / "Saya no Uta",
            search_root / "Saya no Uta",
        ],
        "LuminousMilk": [
            search_root / "11_Milk" / "milk",
            search_root / "Milk inside a bag of milk inside a bag of milk",
            search_root / "milk",
        ],
        "LuminousProhibited": [
            search_root / "05_Euphoria" / "Euphoria",
            search_root / "Euphoria",
            search_root / "euphoria",
        ],
        "LuminousAgape": [
            search_root / "04_Maggot_Baits" / "Maggot_Baits" / "Maggot Baits",
            search_root / "04_Maggot_Baits" / "Maggot Baits",
            search_root / "Maggot_Baits" / "Maggot Baits",
            search_root / "Maggot Baits",
        ],
        "LuminousDead": [
            search_root / "03_Dead_Days" / "Dead_Days" / "Dead Days",
            search_root / "03_Dead_Days" / "Dead Days",
            search_root / "Dead_Days" / "Dead Days",
            search_root / "Dead Days",
        ],
        "YouMeAndLuminous": [
            search_root / "10_You_and_Me_and_Her" / "You and Me and Her",
            search_root / "You and Me and Her",
            search_root / "Totono",
        ],
        "LuminousMuramasa": [
            search_root / "02_Muramasa" / "Juego_Instalado",
            search_root / "Full Metal Daemon Muramasa",
            search_root / "Muramasa",
        ],
        "LuminousClown": [
            search_root / "Gore Screaming Show" / "Gore Screaming Show",
            search_root / "Gore Screaming Show",
        ],
        "LuminousBlack": [
            search_root / "09_Bible_Black" / "Bible-Black-The-Game_Win_EN-JA_ISO-Version" / "BBLACK",
            search_root / "09_Bible_Black" / "Bible-Black-The-Game_Win_EN-JA_ISO-Version",
            search_root / "09_Bible_Black",
            search_root / "BBLACK",
        ],
    }
    for cand in candidates.get(slug, []):
        if _validate_pc_source(slug, cand):
            return cand
    # Bounded 3-level scan matching game-specific folder keywords (handles custom archive/release names).
    keywords: dict[str, tuple[str, ...]] = {
        "LuminousRabbit": ("yosuga",),
        "LuminousRabbits": ("haruka",),
        "LuminousSong": ("saya",),
        "LuminousMilk": ("milk",),
        "LuminousProhibited": ("euphoria",),
        "LuminousAgape": ("maggot",),
        "LuminousDead": ("dead",),
        "YouMeAndLuminous": ("totono", "you and me", "you_and_me"),
        "LuminousMuramasa": ("muramasa",),
        "LuminousClown": ("gore", "screaming", "clown"),
        "LuminousBlack": ("bible", "bblack"),
    }
    kws = keywords.get(slug, ())
    if kws:
        queue: list[tuple[Path, int]] = [(search_root, 0)]
        while queue:
            cur, depth = queue.pop(0)
            if depth >= 3:
                continue
            try:
                subs = sorted(p for p in cur.iterdir() if p.is_dir())
            except OSError:
                continue
            for sub in subs:
                rel_low = str(sub.relative_to(search_root)).lower()
                if any(k in rel_low for k in kws) and _validate_pc_source(slug, sub):
                    return sub
                queue.append((sub, depth + 1))
    return None


def _copy_tree_with_progress(
    src_dir: Path,
    dst_dir: Path,
    label: str,
    progress_cb: Callable[[str], None],
    frac_cb: Optional[Callable[[float], None]] = None,
) -> int:
    files = [p for p in sorted(src_dir.rglob("*")) if p.is_file()]
    total = max(1, len(files))
    copied = 0
    for idx, item in enumerate(files, 1):
        rel = item.relative_to(src_dir)
        dst = dst_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, dst)
        copied += 1
        if idx % 50 == 0 or idx == total:
            progress_cb(f"{label} ({idx:,} / {total:,})...")
            if frac_cb is not None:
                frac_cb(idx / total)
    return copied


def _sync_game_videos_to_psp(
    proj: LuminousProject,
    psp_target: Path,
    pc_dir: Path,
    progress_cb: Callable[[str], None],
) -> int:
    if not shutil.which("ffmpeg"):
        progress_cb("ffmpeg not found in PATH — skipping video conversion.")
        return 0
    out_movies = psp_target / "data" / "movies"
    tmp_root = Path(tempfile.mkdtemp(prefix="lhub_vid_"))
    try:
        if proj.slug in ("LuminousProhibited", "LuminousAgape", "LuminousDead"):
            op_src = next(
                (pc_dir / rel for rel in ("pac/op.ypf", "pac/OP.ypf", "op.ypf", "OP.ypf") if (pc_dir / rel).is_file()),
                None,
            )
            if op_src:
                odir = tmp_root / "opening"
                odir.mkdir(parents=True, exist_ok=True)
                progress_cb(f"Converting {proj.title} opening -> PSP MPEG-1...")
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error", "-i", str(op_src),
                        "-vf", "scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2,fps=24",
                        "-an", "-c:v", "mpeg1video", "-b:v", "500k", "-maxrate", "650k", "-bufsize", "1835k",
                        "-bf", "0", "-g", "48", "-pix_fmt", "yuv420p", "-f", "mpeg", str(odir / "video.mpg"),
                    ],
                    check=True,
                    **_no_window_kwargs(),
                )
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error", "-i", str(op_src),
                        "-vn", "-ar", "44100", "-ac", "2", "-c:a", "libvorbis", "-q:a", "3",
                        "-f", "ogg", str(odir / "audio.ogg"),
                    ],
                    check=False,
                    **_no_window_kwargs(),
                )
                (odir / "meta.txt").write_text("fps=24\nframes=0\nformat=mpeg1\n", encoding="utf-8")

        copied = _copy_tree_with_progress(tmp_root, out_movies, f"Copying {proj.title} videos to PSP", progress_cb)
        return _count_movies(out_movies) if copied else 0
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def _find_bundled_tools_dir(sub: str) -> Optional[Path]:
    """Locate bundled pure-Python compiler modules (works frozen in PyInstaller & from source)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    for cand in (base / "tools" / sub, Path(__file__).resolve().parent / "tools" / sub):
        if cand.is_dir():
            return cand
    return None


def _rebuild_dead_tips_and_scripts(
    psp_target: Path,
    pc_dir: Path,
    progress_cb: Callable[[str], None],
    frac_cb: Optional[Callable[[float], None]] = None,
) -> bool:
    """Convert missing cg/tip/ chat-bubble PNGs (480x272) and recompile bn.ypf -> data/scripts/*.lrvn."""
    from PIL import Image

    pac = pc_dir / "pac" if (pc_dir / "pac").is_dir() else pc_dir
    if not (pac / "cg.ypf").is_file() or not (pac / "bn.ypf").is_file():
        return False

    tools_dir = _find_bundled_tools_dir("dead")
    if not tools_dir:
        return False

    work_dir = Path(tempfile.mkdtemp(prefix="lhub_dead_"))
    stage_bg = work_dir / "bg"
    stage_scripts = work_dir / "scripts"
    stage_bg.mkdir(parents=True, exist_ok=True)
    stage_scripts.mkdir(parents=True, exist_ok=True)

    old_path = list(sys.path)
    for stale in ("ypf_extract", "ystb_compile", "pack_pak", "build_dead_data"):
        sys.modules.pop(stale, None)
    try:
        sys.path.insert(0, str(tools_dir))
        ypf_extract = importlib.import_module("ypf_extract")
        build_dead_data = importlib.import_module("build_dead_data")

        out_bg = psp_target / "data" / "bg"
        out_char = psp_target / "data" / "char"
        out_bgm = psp_target / "data" / "bgm"
        out_se = psp_target / "data" / "se"
        out_scripts = psp_target / "data" / "scripts"
        out_bg.mkdir(parents=True, exist_ok=True)
        out_scripts.mkdir(parents=True, exist_ok=True)

        progress_cb("Checking Dead Days cg/tip/ chat-bubble frames...")
        cg = ypf_extract.YpfArchive(pac / "cg.ypf")
        known_bgs = {p.stem.lower() for p in out_bg.glob("*.png")}
        known_chars = {p.stem.lower() for p in out_char.glob("*.png")} if out_char.is_dir() else set()
        added = 0
        with cg.open_stream() as fh:
            for ent in cg.entries:
                norm = ent.name.replace("\\", "/").lower()
                if not norm.endswith(".png") or "thumb" in norm or not norm.startswith("cg/tip/") or norm.startswith("cg/tip/xxx"):
                    continue
                stem = Path(norm).stem.lower()
                known_bgs.add(stem)
                if (out_bg / f"{stem}.png").exists():
                    continue
                raw = cg.read_entry(ent, fh)
                img = Image.open(io.BytesIO(raw)).convert("RGB")
                if img.size != (480, 272):
                    img = img.resize((480, 272), Image.Resampling.LANCZOS)
                img.save(stage_bg / f"{stem}.png", format="PNG", optimize=False)
                added += 1

        known_bgm = {p.stem.lower() for p in out_bgm.glob("*.ogg")} if out_bgm.is_dir() else set()
        known_se = {p.stem.lower() for p in out_se.glob("*.ogg")} if out_se.is_dir() else set()
        known_voices: set[str] = set()
        for vn in ("vo.ypf", "vof.ypf", "voice.ypf"):
            vp = pac / vn
            if vp.is_file():
                known_voices = {
                    Path(e.name.replace("\\", "/")).stem.lower()
                    for e in ypf_extract.YpfArchive(vp).entries
                    if e.name.lower().endswith(".ogg")
                }
                break
        progress_cb(f"Compiling Dead Days scripts on local disk ({added} new tip frames)...")
        build_dead_data.build_scripts(
            pac / "bn.ypf", stage_scripts, known_bgs, known_chars, known_bgm, known_se, known_voices
        )
        if added:
            _copy_tree_with_progress(stage_bg, out_bg, "Copying Dead Days tip frames to PSP", progress_cb)
        _copy_tree_with_progress(stage_scripts, out_scripts, "Copying Dead Days scripts to PSP", progress_cb, frac_cb)
        return True
    finally:
        sys.path[:] = old_path
        shutil.rmtree(work_dir, ignore_errors=True)


def _rebuild_black_chars_and_scripts(
    psp_target: Path,
    pc_dir: Path,
    progress_cb: Callable[[str], None],
    frac_cb: Optional[Callable[[float], None]] = None,
) -> bool:
    """Extract missing K*.EDT character sprites -> data/char/ and recompile bb01..bb11.lrvn."""
    gdir = pc_dir
    if not (gdir / "A98SYS.PAK").is_file() and (gdir / "BBLACK" / "A98SYS.PAK").is_file():
        gdir = gdir / "BBLACK"
    if not (gdir / "A98SYS.PAK").is_file():
        return False

    tools_dir = _find_bundled_tools_dir("black")
    if not tools_dir:
        return False

    work_dir = Path(tempfile.mkdtemp(prefix="lhub_black_"))
    stage_char = work_dir / "char"
    stage_scripts = work_dir / "scripts"
    stage_char.mkdir(parents=True, exist_ok=True)
    stage_scripts.mkdir(parents=True, exist_ok=True)

    old_path = list(sys.path)
    for stale in ("a98_extract", "edt_decode", "hgo_compile", "pack_pak", "build_black_data"):
        sys.modules.pop(stale, None)
    try:
        sys.path.insert(0, str(tools_dir))
        a98_extract = importlib.import_module("a98_extract")
        hgo_compile = importlib.import_module("hgo_compile")
        build_black_data = importlib.import_module("build_black_data")

        out_data = psp_target / "data"
        out_bg = out_data / "bg"
        out_char = out_data / "char"
        out_bgm = out_data / "bgm"
        out_se = out_data / "se"
        out_scripts = out_data / "scripts"
        out_char.mkdir(parents=True, exist_ok=True)
        out_scripts.mkdir(parents=True, exist_ok=True)

        progress_cb("Reading Bible Black A98SYS.PAK...")
        sys_pak = a98_extract.read_all(gdir / "A98SYS.PAK")
        _ref_bgs, ref_voices = build_black_data.scan_refs(sys_pak)
        pic_raw = sys_pak.get("PIC.HGO") or sys_pak.get("pic.hgo") or b""
        pic_map = hgo_compile.parse_pic_map(pic_raw) if pic_raw else {}

        progress_cb("Extracting Bible Black sprites on local disk...")
        n_ch, valid_chars = build_black_data.build_chars(sys_pak, stage_char, 4)

        valid_bgs = {p.stem.lower() for p in out_bg.glob("*.png")} if out_bg.is_dir() else set()
        valid_bgms = {p.stem.lower() for p in out_bgm.glob("*.ogg")} if out_bgm.is_dir() else set()
        valid_ses = {p.stem.lower() for p in out_se.glob("*.ogg")} if out_se.is_dir() else set()

        progress_cb(f"Compiling Bible Black scripts ({n_ch} sprites)...")
        build_black_data.build_scripts(
            sys_pak, stage_scripts, valid_bgs, valid_ses, valid_bgms, ref_voices, valid_chars, pic_map
        )
        _copy_tree_with_progress(stage_char, out_char, "Copying Bible Black sprites to PSP", progress_cb)
        _copy_tree_with_progress(stage_scripts, out_scripts, "Copying Bible Black scripts to PSP", progress_cb, frac_cb)
        return True
    finally:
        sys.path[:] = old_path
        shutil.rmtree(work_dir, ignore_errors=True)


def _rebuild_yuris_scripts(
    proj: LuminousProject,
    psp_target: Path,
    pc_dir: Path,
    sub: str,
    mod_name: str,
    ypf_candidates: tuple[str, ...],
    progress_cb: Callable[[str], None],
    frac_cb: Optional[Callable[[float], None]] = None,
) -> bool:
    """Recompile YU-RIS scripts (euphoria / Maggot Baits) with full ysl.ybn choice branching & FX."""
    pac = pc_dir / "pac" if (pc_dir / "pac").is_dir() else pc_dir
    src_ypf = next((pac / c for c in ypf_candidates if (pac / c).is_file()), None)
    if src_ypf is None:
        return False
    tools_dir = _find_bundled_tools_dir(sub)
    if not tools_dir:
        return False

    work_dir = Path(tempfile.mkdtemp(prefix=f"lhub_{sub}_"))
    stage_scripts = work_dir / "scripts"
    stage_scripts.mkdir(parents=True, exist_ok=True)
    old_path = list(sys.path)
    for stale in ("ypf_extract", "ystb_compile", "pack_pak", mod_name):
        sys.modules.pop(stale, None)
    try:
        sys.path.insert(0, str(tools_dir))
        ypf_extract = importlib.import_module("ypf_extract")
        mod = importlib.import_module(mod_name)
        out_data = psp_target / "data"
        known_bgs = {p.stem.lower() for p in (out_data / "bg").glob("*.png")} if (out_data / "bg").is_dir() else set()
        known_chars = {p.stem.lower() for p in (out_data / "char").glob("*.png")} if (out_data / "char").is_dir() else set()
        known_bgm = {p.stem.lower() for p in (out_data / "bgm").glob("*.ogg")} if (out_data / "bgm").is_dir() else set()
        known_se = {p.stem.lower() for p in (out_data / "se").glob("*.ogg")} if (out_data / "se").is_dir() else set()
        known_voices: set[str] = set()
        for vn in ("vo.ypf", "vof.ypf", "voice.ypf"):
            vp = pac / vn
            if vp.is_file():
                known_voices = {
                    Path(e.name.replace("\\", "/")).stem.lower()
                    for e in ypf_extract.YpfArchive(vp).entries
                    if e.name.lower().endswith(".ogg")
                }
                break
        progress_cb(f"Compiling {proj.title} scripts on local disk...")
        mod.build_scripts(src_ypf, stage_scripts, known_bgs, known_chars, known_bgm, known_se, known_voices)
        _copy_tree_with_progress(stage_scripts, out_data / "scripts", f"Copying {proj.title} scripts to PSP", progress_cb, frac_cb)
        return True
    finally:
        sys.path[:] = old_path
        shutil.rmtree(work_dir, ignore_errors=True)


def _rebuild_clown_scripts(
    psp_target: Path,
    pc_dir: Path,
    progress_cb: Callable[[str], None],
    frac_cb: Optional[Callable[[float], None]] = None,
) -> bool:
    """Recompile Gore Screaming Show SPT scripts with real story-VM choice branching & FX."""
    spt_dir = pc_dir / "spt"
    if not spt_dir.is_dir():
        return False
    tools_dir = _find_bundled_tools_dir("clown")
    if not tools_dir:
        return False
    work_dir = Path(tempfile.mkdtemp(prefix="lhub_clown_"))
    stage_scripts = work_dir / "scripts"
    stage_scripts.mkdir(parents=True, exist_ok=True)
    old_path = list(sys.path)
    for stale in ("gpk_extract", "spt_compile", "pack_pak", "build_clown_data"):
        sys.modules.pop(stale, None)
    try:
        sys.path.insert(0, str(tools_dir))
        gpk_extract = importlib.import_module("gpk_extract")
        spt_compile = importlib.import_module("spt_compile")
        build_clown_data = importlib.import_module("build_clown_data")
        out_data = psp_target / "data"
        known_bgs = {p.stem.lower() for p in (out_data / "bg").glob("*.png")} if (out_data / "bg").is_dir() else set()
        known_cgs = set(known_bgs)
        char_map: dict[str, str] = {}
        dwq_dir = pc_dir / "dwq"
        if dwq_dir.is_dir():
            for pack_name, is_cg in (("bg0", False), ("ev0", True)):
                gpk, gtb = dwq_dir / f"{pack_name}.gpk", dwq_dir / f"{pack_name}.gtb"
                if gpk.is_file() and gtb.is_file():
                    for e in gpk_extract.read_gtb_entries(gtb, gpk.stat().st_size):
                        stem = spt_compile.ascii_stem(e.name, is_char=False)
                        if stem:
                            (known_cgs if is_cg else known_bgs).add(stem)
            ta_gpk, ta_gtb = dwq_dir / "ta0.gpk", dwq_dir / "ta0.gtb"
            if ta_gpk.is_file() and ta_gtb.is_file():
                for e in gpk_extract.read_gtb_entries(ta_gtb, ta_gpk.stat().st_size):
                    astem = spt_compile.ascii_stem(e.name, is_char=True)
                    if astem:
                        char_map[e.name.lower()] = astem
        known_bgm = {p.stem.lower() for p in (out_data / "bgm").glob("*.ogg")} if (out_data / "bgm").is_dir() else set()
        known_se = {p.stem.lower() for p in (out_data / "se").glob("*.ogg")} if (out_data / "se").is_dir() else set()
        known_voices: set[str] = set()
        cdvaw_dir = pc_dir / "cdvaw"
        if cdvaw_dir.is_dir():
            for vtb in sorted(cdvaw_dir.glob("*.vtb")):
                vpk = vtb.with_suffix(".vpk")
                if vpk.is_file():
                    for e in gpk_extract.read_vtb_entries(vtb, vpk.stat().st_size):
                        known_voices.add(e.name)
        progress_cb("Compiling Gore Screaming Show scripts on local disk...")
        build_clown_data.build_scripts(
            spt_dir, stage_scripts, known_bgs, known_cgs, char_map, known_bgm, known_se, known_voices
        )
        _copy_tree_with_progress(stage_scripts, out_data / "scripts", "Copying Luminous Clown scripts to PSP", progress_cb, frac_cb)
        return True
    finally:
        sys.path[:] = old_path
        shutil.rmtree(work_dir, ignore_errors=True)


def _rebuild_rabbit_scripts(
    psp_target: Path,
    pc_dir: Path,
    progress_cb: Callable[[str], None],
    frac_cb: Optional[Callable[[float], None]] = None,
) -> bool:
    """Recompile Yosuga no Sora KAG .ks scripts directly from data.xp3 + patch.xp3."""
    if not (pc_dir / "data.xp3").is_file():
        return False
    tools_dir = _find_bundled_tools_dir("rabbit")
    if not tools_dir:
        return False
    work_dir = Path(tempfile.mkdtemp(prefix="lhub_rabbit_"))
    stage_scripts = work_dir / "scripts"
    stage_scripts.mkdir(parents=True, exist_ok=True)
    old_path = list(sys.path)
    for stale in ("xp3_extract", "kag_compile"):
        sys.modules.pop(stale, None)
    try:
        sys.path.insert(0, str(tools_dir))
        xp3_extract = importlib.import_module("xp3_extract")
        kag_compile = importlib.import_module("kag_compile")
        progress_cb("Reading Yosuga no Sora XP3 scenarios...")
        ks_sources: dict[str, tuple[str, str]] = {}
        for xp_name in ("data.xp3", "patch.xp3"):
            xp = pc_dir / xp_name
            if not xp.is_file():
                continue
            with xp.open("rb") as fp:
                for ent in xp3_extract.open_xp3(xp):
                    if not ent.name.lower().endswith(".ks"):
                        continue
                    raw = xp3_extract.read_entry(fp, ent)
                    if raw.startswith(b"\xff\xfe"):
                        txt = raw.decode("utf-16le", errors="replace").lstrip("\ufeff")
                    elif raw.startswith(b"\xef\xbb\xbf"):
                        txt = raw.decode("utf-8-sig", errors="replace")
                    else:
                        txt = raw.decode("cp932", errors="replace")
                    stem = Path(ent.name.replace("\\", "/")).stem
                    ks_sources[stem.lower()] = (stem, txt)
        if not ks_sources:
            return False
        progress_cb(f"Compiling {len(ks_sources)} Yosuga no Sora scripts on local disk...")
        order: list[str] = []
        for key in sorted(ks_sources):
            stem, txt = ks_sources[key]
            ops, strings = kag_compile.compile_script(txt)
            (stage_scripts / f"{stem}.lrvn").write_bytes(kag_compile.encode_lrvn(ops, strings))
            order.append(stem)
        existing_order = psp_target / "data" / "scripts" / "order.txt"
        if not existing_order.is_file():
            (stage_scripts / "order.txt").write_text("\n".join(order) + "\n", encoding="utf-8")
        _copy_tree_with_progress(stage_scripts, psp_target / "data" / "scripts", "Copying Luminous Rabbit scripts to PSP", progress_cb, frac_cb)
        return True
    finally:
        sys.path[:] = old_path
        shutil.rmtree(work_dir, ignore_errors=True)


def _rebuild_rabbits_scripts(
    psp_target: Path,
    pc_dir: Path,
    progress_cb: Callable[[str], None],
    frac_cb: Optional[Callable[[float], None]] = None,
) -> bool:
    """Recompile Haruka na Sora Haruka.csx scripts with real transitions, flashes, shakes & scrolls."""
    csx_path = pc_dir / "system" / "Haruka.csx"
    if not csx_path.is_file():
        csx_path = pc_dir / "Haruka.csx"
    if not csx_path.is_file():
        return False
    tools_dir = _find_bundled_tools_dir("rabbits")
    if not tools_dir:
        return False
    work_dir = Path(tempfile.mkdtemp(prefix="lhub_rabbits_"))
    stage_scripts = work_dir / "scripts"
    stage_scripts.mkdir(parents=True, exist_ok=True)
    old_path = list(sys.path)
    for stale in ("kag_compile", "csx_compile"):
        sys.modules.pop(stale, None)
    try:
        sys.path.insert(0, str(tools_dir))
        csx_compile = importlib.import_module("csx_compile")
        progress_cb("Compiling Haruka na Sora Haruka.csx on local disk...")
        sections = csx_compile.parse_csx_sections(csx_path.read_bytes())
        img = sections["image"]
        funcs = csx_compile.parse_functions(sections["function"])
        sc_indices = [idx for idx, (_, name) in enumerate(funcs) if csx_compile.is_scenario_func(name)]
        known = {csx_compile.norm_scene_id(funcs[idx][1]): csx_compile.norm_scene_id(funcs[idx][1]) for idx in sc_indices}
        order: list[str] = []
        for pos_i, fi in enumerate(sc_indices):
            start, name = funcs[fi]
            end = funcs[fi + 1][0] if fi + 1 < len(funcs) else len(img)
            sid = csx_compile.norm_scene_id(name)
            next_scene = ""
            if pos_i + 1 < len(sc_indices):
                nxt = funcs[sc_indices[pos_i + 1]][1]
                if nxt[:6] == name[:6]:
                    next_scene = csx_compile.norm_scene_id(nxt)
            calls = csx_compile.extract_calls_in_range(img, start, end)
            ops, st, _stats = csx_compile.compile_scenario(name, calls, known, next_scene)
            (stage_scripts / f"{sid}.lrvn").write_bytes(csx_compile.encode_lrvn(ops, st))
            order.append(sid)
        (stage_scripts / "order.txt").write_text("\n".join(order) + "\n", encoding="utf-8")
        _copy_tree_with_progress(stage_scripts, psp_target / "data" / "scripts", "Copying Luminous Rabbits scripts to PSP", progress_cb, frac_cb)
        return True
    finally:
        sys.path[:] = old_path
        shutil.rmtree(work_dir, ignore_errors=True)


def _rebuild_song_scripts(
    psp_target: Path,
    pc_dir: Path,
    progress_cb: Callable[[str], None],
    frac_cb: Optional[Callable[[float], None]] = None,
) -> bool:
    """Recompile Saya no Uta nss.npa scripts with real WIPE timings, LAYER_COLOR & FLASH_N."""
    nss_npa = pc_dir / "nss.npa"
    if not nss_npa.is_file():
        return False
    tools_dir = _find_bundled_tools_dir("song")
    if not tools_dir:
        return False
    work_dir = Path(tempfile.mkdtemp(prefix="lhub_song_"))
    stage_scripts = work_dir / "scripts"
    stage_scripts.mkdir(parents=True, exist_ok=True)
    old_path = list(sys.path)
    for stale in ("npa_extract", "nss_compile"):
        sys.modules.pop(stale, None)
    try:
        sys.path.insert(0, str(tools_dir))
        npa_extract = importlib.import_module("npa_extract")
        nss_compile = importlib.import_module("nss_compile")
        progress_cb("Compiling Saya no Uta nss.npa on local disk...")
        files = npa_extract.read_all(nss_npa)
        story_names = sorted(n for n in files if n.lower().startswith("sy") and not n.lower().startswith("sys_"))
        known = {nss_compile.norm_scene_id(n) for n in story_names}
        order: list[str] = []
        for name in story_names:
            txt = files[name].decode("cp932", errors="replace")
            sid = nss_compile.norm_scene_id(name)
            ops, st, _stats = nss_compile.compile_nss_scenario(name, txt, known)
            (stage_scripts / f"{sid}.lrvn").write_bytes(nss_compile.encode_lrvn(ops, st))
            order.append(sid)
        (stage_scripts / "order.txt").write_text("\n".join(order) + "\n", encoding="utf-8")
        _copy_tree_with_progress(stage_scripts, psp_target / "data" / "scripts", "Copying Luminous Song scripts to PSP", progress_cb, frac_cb)
        return True
    finally:
        sys.path[:] = old_path
        shutil.rmtree(work_dir, ignore_errors=True)


def _rebuild_milk_scripts(
    psp_target: Path,
    pc_dir: Path,
    progress_cb: Callable[[str], None],
    frac_cb: Optional[Callable[[float], None]] = None,
) -> bool:
    """Recompile Milk inside a bag of milk archive.rpa scripts (preserving EN/ES language)."""
    rpa_path = pc_dir / "game" / "archive.rpa"
    if not rpa_path.is_file():
        rpa_path = pc_dir / "archive.rpa"
    if not rpa_path.is_file():
        return False
    tools_dir = _find_bundled_tools_dir("milk")
    if not tools_dir:
        return False
    work_dir = Path(tempfile.mkdtemp(prefix="lhub_milk_"))
    stage_scripts = work_dir / "scripts"
    stage_scripts.mkdir(parents=True, exist_ok=True)
    old_path = list(sys.path)
    for stale in ("rpa_extract", "rpy_compile", "build_milk_data"):
        sys.modules.pop(stale, None)
    try:
        sys.path.insert(0, str(tools_dir))
        build_milk_data = importlib.import_module("build_milk_data")
        lang = "english"
        existing_start = psp_target / "data" / "scripts" / "start.lrvn"
        if existing_start.is_file():
            raw_s = existing_start.read_bytes()
            if b"Chica" in raw_s or b"leche" in raw_s:
                lang = "spanish"
        progress_cb(f"Compiling Luminous Milk ({lang}) scripts on local disk...")
        build_milk_data.build_scripts(rpa_path, stage_scripts, lang)
        _copy_tree_with_progress(stage_scripts, psp_target / "data" / "scripts", "Copying Luminous Milk scripts to PSP", progress_cb, frac_cb)
        return True
    finally:
        sys.path[:] = old_path
        shutil.rmtree(work_dir, ignore_errors=True)


def _rebuild_scripts_to_psp(
    proj: LuminousProject,
    psp_target: Path,
    pc_dir: Path,
    progress_cb: Callable[[str], None],
    frac_cb: Optional[Callable[[float], None]] = None,
) -> bool:
    """Recompile data/scripts/*.lrvn on fast local disk first, then bulk-copy to PSP."""
    if proj.slug == "LuminousDead":
        return _rebuild_dead_tips_and_scripts(psp_target, pc_dir, progress_cb, frac_cb)
    if proj.slug == "LuminousBlack":
        return _rebuild_black_chars_and_scripts(psp_target, pc_dir, progress_cb, frac_cb)
    if proj.slug == "LuminousProhibited":
        return _rebuild_yuris_scripts(proj, psp_target, pc_dir, "prohibited", "build_euphoria_data", ("bn.ypf",), progress_cb, frac_cb)
    if proj.slug == "LuminousAgape":
        return _rebuild_yuris_scripts(proj, psp_target, pc_dir, "agape", "build_maggot_data", ("script.ypf", "bn.ypf"), progress_cb, frac_cb)
    if proj.slug == "LuminousClown":
        return _rebuild_clown_scripts(psp_target, pc_dir, progress_cb, frac_cb)
    if proj.slug == "LuminousRabbit":
        return _rebuild_rabbit_scripts(psp_target, pc_dir, progress_cb, frac_cb)
    if proj.slug == "LuminousRabbits":
        return _rebuild_rabbits_scripts(psp_target, pc_dir, progress_cb, frac_cb)
    if proj.slug == "LuminousSong":
        return _rebuild_song_scripts(psp_target, pc_dir, progress_cb, frac_cb)
    if proj.slug == "LuminousMilk":
        return _rebuild_milk_scripts(psp_target, pc_dir, progress_cb, frac_cb)

    spec = {
        "YouMeAndLuminous": ("totono", "build_totono_data"),
        "LuminousMuramasa": ("muramasa", "build_muramasa_data"),
    }.get(proj.slug)
    if not spec or not (pc_dir / "script.npk").is_file():
        return False

    sub, mod_name = spec
    tools_dir = _find_bundled_tools_dir(sub)
    if not tools_dir:
        return False

    work_dir = Path(tempfile.mkdtemp(prefix="lhub_scr_"))
    stage_data = work_dir / "stage_data"
    stage_scripts = stage_data / "scripts"
    stage_bg = stage_data / "bg"
    stage_scripts.mkdir(parents=True, exist_ok=True)
    stage_bg.mkdir(parents=True, exist_ok=True)

    old_path = list(sys.path)
    old_argv = list(sys.argv)
    for stale in ("npk3_extract", "sq_compile", "pack_pak", "build_totono_data", "build_muramasa_data"):
        sys.modules.pop(stale, None)
    try:
        sys.path.insert(0, str(tools_dir))
        mod = importlib.import_module(mod_name)
        progress_cb(f"Compiling {proj.title} scripts on local disk...")
        sys.argv = [
            f"{mod_name}.py",
            "--game-dir", str(pc_dir),
            "--work", str(work_dir / "work"),
            "--scripts-only",
            "--out-scripts", str(stage_scripts),
        ]
        rc = mod.main()
        if rc != 0:
            return False

        # Bulk-copy compiled scripts + derived FX assets (fx_loading.png, fx_crt.png, meta_lines.txt) to PSP.
        psp_data = psp_target / "data"
        _copy_tree_with_progress(
            stage_scripts,
            psp_data / "scripts",
            f"Copying {proj.title} scripts to PSP",
            progress_cb,
            frac_cb,
        )
        for extra in stage_bg.glob("fx_*.png"):
            dst_bg = psp_data / "bg"
            dst_bg.mkdir(parents=True, exist_ok=True)
            shutil.copy2(extra, dst_bg / extra.name)
        meta_txt = stage_data / "meta_lines.txt"
        if meta_txt.is_file():
            shutil.copy2(meta_txt, psp_data / "meta_lines.txt")
        return True
    finally:
        sys.argv = old_argv
        sys.path[:] = old_path
        shutil.rmtree(work_dir, ignore_errors=True)


def scan_project(psp_game_dir: Path, proj: LuminousProject) -> dict:
    target = psp_game_dir / proj.slug
    eboot = target / "EBOOT.PBP"
    data = target / "data"
    scripts_dir = data / "scripts"
    sc_count = sum(1 for p in scripts_dir.iterdir() if p.is_file() and p.suffix.lower() == ".lrvn") if scripts_dir.is_dir() else 0
    voices = _read_lrpk_count(data / "voice.pak") if proj.has_voices else 0
    movies = _count_movies(data / "movies") if proj.has_videos else 0
    installed = target.is_dir() and (eboot.is_file() or sc_count > 0)
    eboot_bytes = eboot.stat().st_size if eboot.is_file() else 0
    return {
        "project": proj,
        "target": target,
        "installed": installed,
        "eboot_ok": eboot.is_file(),
        "eboot_bytes": eboot_bytes,
        "eboot_mb": (eboot_bytes / 1048576.0) if eboot_bytes else 0.0,
        "scripts": sc_count,
        "data_ok": sc_count >= proj.min_scripts,
        "voices": voices,
        "movies": movies,
    }


def fetch_latest_eboot_info(proj: LuminousProject, timeout: float = 10.0) -> dict:
    url = f"https://api.github.com/repos/{GITHUB_OWNER}/{proj.slug}/releases/latest"
    req = Request(url, headers={"User-Agent": f"LuminousHub/{APP_VERSION}"})
    with urlopen(req, timeout=timeout, context=_make_ssl_context()) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    tag = data.get("tag_name", "?")
    eboot_url = None
    eboot_size = 0
    for asset in data.get("assets", []):
        if asset.get("name") == "EBOOT.PBP":
            eboot_url = asset.get("browser_download_url")
            eboot_size = int(asset.get("size", 0))
            break
    return {"slug": proj.slug, "tag": tag, "eboot_url": eboot_url, "eboot_size": eboot_size}


def _sync_disk() -> None:
    """Flush pending writes on POSIX so FAT32 SD cards don't keep a dirty bit."""
    try:
        if hasattr(os, "sync"):
            os.sync()
    except OSError:
        pass


def detect_mount_info(psp_game_dir: Path) -> dict:
    """Inspect mount point, block device, filesystem type, read-only state, and free space."""
    info = {
        "mount_point": str(psp_game_dir),
        "device": "",
        "fstype": "",
        "read_only": False,
        "free_gb": 0.0,
        "total_gb": 0.0,
    }
    try:
        du = shutil.disk_usage(psp_game_dir)
        info["free_gb"] = du.free / (1024 ** 3)
        info["total_gb"] = du.total / (1024 ** 3)
    except OSError:
        pass

    if os.name == "nt":
        drive = str(psp_game_dir.resolve())[:2]
        info["device"] = drive
        info["mount_point"] = drive + "\\"
    else:
        target = str(psp_game_dir.resolve())
        best_len = -1
        try:
            for line in Path("/proc/mounts").read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split()
                if len(parts) < 4:
                    continue
                dev, mnt, fstype, opts = parts[0], parts[1].replace("\\040", " "), parts[2], parts[3].split(",")
                if target == mnt or target.startswith(mnt.rstrip("/") + "/"):
                    if len(mnt) > best_len:
                        best_len = len(mnt)
                        info["device"] = dev
                        info["mount_point"] = mnt
                        info["fstype"] = fstype
                        info["read_only"] = "ro" in opts
        except OSError:
            pass

    if not info["read_only"] and psp_game_dir.is_dir():
        probe = psp_game_dir / ".luminous_rw_probe"
        try:
            probe.write_bytes(b"ok")
            probe.unlink(missing_ok=True)
        except OSError as exc:
            if exc.errno in (errno.EROFS, errno.EACCES):
                info["read_only"] = True
    return info


def verify_eboot_integrity(eboot_path: Path) -> tuple[bool, str]:
    """Validate EBOOT.PBP magic, table offsets, PARAM.SFO (PSF), and DATA.PSP (ELF)."""
    if not eboot_path.is_file():
        return False, "EBOOT.PBP missing"
    try:
        sz = eboot_path.stat().st_size
        if sz == 0:
            return False, "EBOOT.PBP is 0 bytes (corrupt/truncated FAT32 entry)"
        if sz < 40:
            return False, f"EBOOT.PBP truncated ({sz} B)"
        with eboot_path.open("rb") as f:
            hdr = f.read(40)
            if hdr[:4] != b"\x00PBP":
                return False, f"Invalid PBP magic ({hdr[:4]!r})"
            offs = struct.unpack_from("<8I", hdr, 8)
            if any(o > sz for o in offs):
                return False, "PBP table offset past end of file"
            f.seek(offs[0])
            sfo = f.read(4)
            if sfo != b"\x00PSF":
                return False, f"Invalid PARAM.SFO magic ({sfo!r})"
            f.seek(offs[6])
            psp = f.read(4)
            if psp != b"\x7fELF":
                return False, f"Invalid DATA.PSP magic ({psp!r})"
        return True, "OK"
    except OSError as exc:
        return False, f"Read error: {exc}"


def check_psp_health(psp_game_dir: Path, release_cache: Optional[dict[str, dict]] = None) -> dict:
    """Run a full non-destructive health check on the PSP SD card and all installed Luminous ports."""
    mount = detect_mount_info(psp_game_dir)
    issues: list[str] = []
    games: list[dict] = []

    if mount["read_only"]:
        dev_label = f" ({mount['device']})" if mount["device"] else ""
        issues.append(f"SD card{dev_label} is mounted READ-ONLY (dirty bit or FAT32 error).")
    if mount["total_gb"] > 0 and mount["free_gb"] < 0.25:
        issues.append(f"Low free space on PSP SD card ({mount['free_gb']:.2f} GB free).")

    for proj in PROJECTS:
        target = psp_game_dir / proj.slug
        if not target.is_dir():
            continue
        eb_path = target / "EBOOT.PBP"
        eb_ok, eb_msg = verify_eboot_integrity(eb_path)
        eb_sz = eb_path.stat().st_size if eb_path.is_file() else 0
        outdated = False
        remote_tag = ""
        if release_cache and proj.slug in release_cache:
            rinfo = release_cache[proj.slug]
            remote_tag = str(rinfo.get("tag") or "")
            rem_sz = int(rinfo.get("eboot_size") or 0)
            if eb_ok and rem_sz > 0 and eb_sz != rem_sz:
                outdated = True
                issues.append(f"{proj.slug}: outdated EBOOT.PBP ({eb_sz:,} B vs {remote_tag} {rem_sz:,} B).")
        if not eb_ok:
            issues.append(f"{proj.slug}: {eb_msg}.")

        bad_lrvn = 0
        total_lrvn = 0
        sdir = target / "data" / "scripts"
        if sdir.is_dir():
            for lf in sdir.glob("*.lrvn"):
                total_lrvn += 1
                try:
                    d = lf.read_bytes()
                    if len(d) < 16:
                        bad_lrvn += 1
                        continue
                    magic, ver, _oc, stb = struct.unpack_from("<4sIII", d, 0)
                    if magic != b"LRVN" or ver != 1 or 16 + stb > len(d):
                        bad_lrvn += 1
                except OSError:
                    bad_lrvn += 1
            if bad_lrvn:
                issues.append(f"{proj.slug}: {bad_lrvn}/{total_lrvn} corrupt .lrvn script(s).")

        voice_bad = False
        vpak = target / "data" / "voice.pak"
        if proj.has_voices and vpak.is_file():
            try:
                with vpak.open("rb") as f:
                    vh = f.read(24)
                if len(vh) < 24 or vh[:4] != b"LRPK":
                    voice_bad = True
                    issues.append(f"{proj.slug}: corrupt voice.pak header.")
            except OSError:
                voice_bad = True
                issues.append(f"{proj.slug}: unreadable voice.pak.")

        games.append({
            "slug": proj.slug,
            "title": proj.title,
            "eboot_ok": eb_ok,
            "eboot_msg": eb_msg,
            "eboot_bytes": eb_sz,
            "outdated": outdated,
            "remote_tag": remote_tag,
            "scripts": total_lrvn,
            "bad_scripts": bad_lrvn,
            "voice_bad": voice_bad,
        })

    return {
        "mount": mount,
        "games": games,
        "issues": issues,
        "healthy": len(issues) == 0,
    }


def repair_psp_filesystem(
    psp_game_dir: Path,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> tuple[bool, str]:
    """Safely repair FAT32 dirty-bit / read-only PSP SD card issues without erasing saves or data."""
    mount = detect_mount_info(psp_game_dir)
    dev = mount["device"]
    if not dev:
        return False, "Could not detect the PSP block device / drive letter."

    if os.name == "nt":
        drive = dev[:2]
        if progress_cb:
            progress_cb(f"Requesting administrator repair (chkdsk {drive} /f)...")
        try:
            ps_cmd = f"Start-Process chkdsk -ArgumentList '{drive}','/f' -Verb RunAs -Wait"
            res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], check=False, **_no_window_kwargs())
            if res.returncode == 0:
                return True, f"Ran chkdsk {drive} /f. Re-check PSP Health and update any flagged EBOOT.PBP files."
            return False, f"chkdsk exited with code {res.returncode}. You can also run 'chkdsk {drive} /f' in an Admin terminal."
        except Exception as exc:
            return False, f"Could not launch chkdsk: {exc}"

    if not shutil.which("fsck.vfat"):
        return False, f"fsck.vfat not found. Install dosfstools and run:\n  sudo umount {dev} && sudo fsck.vfat -a {dev}"

    _sync_disk()
    if progress_cb:
        progress_cb(f"Unmounting {dev}...")
    um = subprocess.run(["udisksctl", "unmount", "-b", dev], capture_output=True, text=True)
    if um.returncode != 0:
        return False, f"Could not unmount {dev} (close any open folders/apps using the PSP first):\n{(um.stderr or um.stdout).strip()}"

    if progress_cb:
        progress_cb(f"Repairing FAT32 on {dev} (fsck.vfat -a)...")
    fsck_cmd = ["pkexec", "fsck.vfat", "-a", dev] if shutil.which("pkexec") else ["sudo", "fsck.vfat", "-a", dev]
    fk = subprocess.run(fsck_cmd, capture_output=True, text=True)
    fsck_out = ((fk.stdout or "") + "\n" + (fk.stderr or "")).strip()

    if progress_cb:
        progress_cb(f"Remounting {dev}...")
    subprocess.run(["udisksctl", "mount", "-b", dev], capture_output=True, text=True)
    if fk.returncode not in (0, 1):
        return False, f"fsck.vfat failed (exit {fk.returncode}):\n{fsck_out}"
    return True, f"FAT32 repaired on {dev} and remounted.\n\n{fsck_out[-600:]}"


def download_and_install_eboot(
    target_dir: Path,
    eboot_url: str,
    progress_cb: Optional[Callable[[str], None]] = None,
    frac_cb: Optional[Callable[[float], None]] = None,
) -> Path:
    tmp_path = target_dir / "EBOOT.PBP.tmp"
    final_path = target_dir / "EBOOT.PBP"
    if progress_cb:
        progress_cb(f"Downloading {eboot_url.rsplit('/', 1)[-1]} for {target_dir.name}...")
    req = Request(eboot_url, headers={"User-Agent": f"LuminousHub/{APP_VERSION}"})
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        with urlopen(req, timeout=60.0, context=_make_ssl_context()) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            with tmp_path.open("wb") as out:
                while True:
                    chunk = resp.read(131072)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if frac_cb is not None and total > 0:
                        frac_cb(min(1.0, done / total))
        with tmp_path.open("rb") as f:
            magic = f.read(4)
        if magic != b"\x00PBP":
            tmp_path.unlink(missing_ok=True)
            raise ValueError(f"Downloaded file is not a valid PSP EBOOT.PBP (magic={magic!r})")
        tmp_path.replace(final_path)
        _sync_disk()
    except OSError as exc:
        if exc.errno == errno.EROFS:
            raise OSError(
                errno.EROFS,
                "PSP SD card is mounted read-only (dirty bit / FAT32 error). Click 'PSP Health' to repair it.",
            ) from exc
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    if progress_cb:
        progress_cb(f"Updated {target_dir.name}/EBOOT.PBP ({final_path.stat().st_size / 1048576:.2f} MB)")
    return final_path


def launch_gui() -> int:
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except ImportError as exc:
        print(
            f"Luminous Hub GUI requires Tk/tkinter ({exc}).\n"
            "Use the prebuilt AppImage/Windows release, install system tk/python3-tk, "
            "or run CLI mode: --list / --scan <PSP> / --update-all <PSP>",
            file=sys.stderr,
        )
        return 1

    BG = "#0B0C12"
    PANEL = "#141622"
    PANEL_ALT = "#1A1E2E"
    HEADER = "#1E2235"
    BORDER = "#2B324D"
    TEXT = "#F4F6FC"
    MUTED = "#A6B0C8"
    MINT = "#7FD8A8"
    GOLD = "#E4B85A"
    DANGER = "#E06C75"

    UI_FONT = "Segoe UI" if os.name == "nt" else "Noto Sans"

    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    cfg = load_config()
    pc_dirs: dict[str, str] = dict(cfg.get("pc_dirs") or {})

    root = tk.Tk()
    root.title(f"Luminous Hub v{APP_VERSION} — PSP Series Updater")
    root.geometry("880x700")
    root.minsize(760, 520)
    root.configure(bg=BG)

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure("Hub.Horizontal.TProgressbar", troughcolor=PANEL, background="#5C7CFA", bordercolor=BG, lightcolor="#5C7CFA", darkcolor="#5C7CFA")

    try:
        base_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        icon_path = base_dir / "logo_120.png"
        if not icon_path.is_file():
            icon_path = Path(__file__).resolve().parent / "assets" / "logo_120.png"
        if icon_path.is_file():
            from PIL import Image, ImageTk
            icon_img = ImageTk.PhotoImage(Image.open(icon_path).convert("RGBA"))
            root.iconphoto(True, icon_img)
            root._icon_ref = icon_img  # type: ignore[attr-defined]
    except Exception:
        pass

    hdr = tk.Frame(root, bg=HEADER, height=70)
    hdr.pack(fill="x", side="top")
    hdr.pack_propagate(False)
    tb = tk.Frame(hdr, bg=HEADER)
    tb.pack(side="left", padx=18, pady=10)
    tk.Label(tb, text=f"Luminous Hub  v{APP_VERSION}", font=(UI_FONT, 15, "bold"), fg="#FFFFFF", bg=HEADER).pack(anchor="w")
    tk.Label(
        tb,
        text="All-in-one PSP EBOOT.PBP updater for all 11 Luminous Series ports  ·  Never touches saves or data/",
        font=(UI_FONT, 9),
        fg=MUTED,
        bg=HEADER,
    ).pack(anchor="w")

    upd_hub_btn = tk.Button(
        hdr, text="Update Hub", bg="#315E9E", fg="#FFFFFF", activebackground="#3E74C2", activeforeground="#FFFFFF",
        relief="flat", font=(UI_FONT, 9, "bold"), padx=12, pady=5, cursor="hand2",
    )
    upd_hub_btn.pack(side="right", padx=18)

    top = tk.Frame(root, bg=BG, padx=18, pady=10)
    top.pack(fill="x", side="top")
    psp_var = tk.StringVar(value=str(cfg.get("last_psp_dir") or ""))
    tk.Label(top, text="PSP / GAME:", font=(UI_FONT, 9, "bold"), fg=TEXT, bg=BG).pack(side="left")
    tk.Entry(
        top, textvariable=psp_var, font=(UI_FONT, 9), bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
        highlightthickness=1, highlightbackground=BORDER, highlightcolor="#5C7CFA",
    ).pack(side="left", fill="x", expand=True, padx=8, ipady=4)

    detect_btn = tk.Button(top, text="Detect PSP", bg="#2B6E4E", fg="#FFFFFF", activebackground="#368760", activeforeground="#FFFFFF", relief="flat", font=(UI_FONT, 9), padx=10, pady=4, cursor="hand2")
    detect_btn.pack(side="left", padx=(0, 6))
    browse_btn = tk.Button(top, text="Browse...", bg=PANEL_ALT, fg=TEXT, activebackground="#272D45", activeforeground=TEXT, relief="flat", font=(UI_FONT, 9), padx=10, pady=4, cursor="hand2")
    browse_btn.pack(side="left", padx=(0, 6))
    open_btn = tk.Button(top, text="Open", bg=PANEL_ALT, fg=TEXT, activebackground="#272D45", activeforeground=TEXT, relief="flat", font=(UI_FONT, 9), padx=10, pady=4, cursor="hand2")
    open_btn.pack(side="left")

    # Pack bottom bar BEFORE the scrollable list so controls stay anchored on resize.
    status_var = tk.StringVar(value="Detecting PSP & checking GitHub Releases...")
    bot = tk.Frame(root, bg=BG, padx=18, pady=10)
    bot.pack(fill="x", side="bottom")
    prog_bar = ttk.Progressbar(bot, style="Hub.Horizontal.TProgressbar", mode="determinate", maximum=100)
    prog_bar.pack(fill="x", pady=(0, 6))
    tk.Label(bot, textvariable=status_var, font=(UI_FONT, 9), fg=MUTED, bg=BG).pack(anchor="w", pady=(0, 8))
    btn_row = tk.Frame(bot, bg=BG)
    btn_row.pack(fill="x")

    scan_btn = tk.Button(btn_row, text="Scan PSP", bg=PANEL_ALT, fg=TEXT, activebackground="#272D45", activeforeground=TEXT, relief="flat", font=(UI_FONT, 9), padx=14, pady=6, cursor="hand2")
    scan_btn.pack(side="left")
    check_btn = tk.Button(btn_row, text="Check Releases", bg="#315E9E", fg="#FFFFFF", activebackground="#3E74C2", activeforeground="#FFFFFF", relief="flat", font=(UI_FONT, 9), padx=14, pady=6, cursor="hand2")
    check_btn.pack(side="left", padx=8)
    health_btn = tk.Button(btn_row, text="PSP Health", bg="#266C7A", fg="#FFFFFF", activebackground="#308496", activeforeground="#FFFFFF", relief="flat", font=(UI_FONT, 9), padx=12, pady=6, cursor="hand2")
    health_btn.pack(side="left")
    update_all_btn = tk.Button(btn_row, text="Update Outdated", bg="#2B6E4E", fg="#FFFFFF", activebackground="#368760", activeforeground="#FFFFFF", relief="flat", font=(UI_FONT, 9, "bold"), padx=14, pady=6, cursor="hand2")
    update_all_btn.pack(side="right")
    videos_btn = tk.Button(btn_row, text="Update & Add Videos", bg="#6A4498", fg="#FFFFFF", activebackground="#7E52B3", activeforeground="#FFFFFF", relief="flat", font=(UI_FONT, 9), padx=12, pady=6, cursor="hand2")
    videos_btn.pack(side="right", padx=(0, 8))
    rebuild_btn = tk.Button(btn_row, text="Rebuild Scripts", bg="#8A5A28", fg="#FFFFFF", activebackground="#A46B30", activeforeground="#FFFFFF", relief="flat", font=(UI_FONT, 9), padx=12, pady=6, cursor="hand2")
    rebuild_btn.pack(side="right", padx=(0, 8))

    list_wrap = tk.Frame(root, bg=BG, padx=18)
    list_wrap.pack(fill="both", expand=True)
    canvas = tk.Canvas(list_wrap, bg=BG, highlightthickness=0, bd=0)
    scrollbar = tk.Scrollbar(list_wrap, orient="vertical", command=canvas.yview)
    cards_frame = tk.Frame(canvas, bg=BG)
    cards_window = canvas.create_window((0, 0), window=cards_frame, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)

    def _on_frame_configure(_event=None):
        canvas.configure(scrollregion=canvas.bbox("all"))

    def _on_canvas_configure(event):
        canvas.itemconfigure(cards_window, width=event.width)

    def _on_mousewheel(event):
        if event.delta:
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        elif event.num == 4:
            canvas.yview_scroll(-2, "units")
        elif event.num == 5:
            canvas.yview_scroll(2, "units")

    cards_frame.bind("<Configure>", _on_frame_configure)
    canvas.bind("<Configure>", _on_canvas_configure)
    canvas.bind_all("<MouseWheel>", _on_mousewheel)
    canvas.bind_all("<Button-4>", _on_mousewheel)
    canvas.bind_all("<Button-5>", _on_mousewheel)
    scrollbar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)

    release_cache: dict[str, dict] = {}
    scan_cache: dict[str, dict] = {}
    row_widgets: dict[str, dict] = {}
    busy_flag = {"active": False}

    action_buttons = [upd_hub_btn, detect_btn, browse_btn, scan_btn, check_btn, health_btn, update_all_btn, videos_btn, rebuild_btn]

    def _set_busy(active: bool, indeterminate: bool = False) -> None:
        busy_flag["active"] = active
        st_str = "disabled" if active else "normal"
        for b in action_buttons:
            b.configure(state=st_str)
        for rw in row_widgets.values():
            if active:
                rw["btn"].configure(state="disabled")
            else:
                # Re-enable row button only when release info is present
                slug = rw["slug"]
                rw["btn"].configure(state="normal" if release_cache.get(slug, {}).get("eboot_url") else "disabled")
        if active and indeterminate:
            prog_bar.configure(mode="indeterminate")
            prog_bar.start(12)
        else:
            prog_bar.stop()
            prog_bar.configure(mode="determinate", value=0)

    def _set_progress(frac: float) -> None:
        prog_bar.stop()
        prog_bar.configure(mode="determinate", value=int(max(0.0, min(1.0, frac)) * 100))

    for proj in PROJECTS:
        row = tk.Frame(cards_frame, bg=PANEL, bd=0, highlightthickness=1, highlightbackground=BORDER)
        row.pack(fill="x", pady=3)
        tk.Frame(row, bg=proj.accent, width=6).pack(side="left", fill="y")
        info = tk.Frame(row, bg=PANEL, padx=10, pady=5)
        info.pack(side="left", fill="x", expand=True)
        tk.Label(info, text=f"{proj.title}  —  {proj.game_name}", font=(UI_FONT, 10, "bold"), fg=TEXT, bg=PANEL).pack(anchor="w")
        local_lbl = tk.Label(info, text="Not scanned yet", font=(UI_FONT, 9), fg=MUTED, bg=PANEL)
        local_lbl.pack(anchor="w")
        rel_lbl = tk.Label(row, text="Latest: —", font=(UI_FONT, 9, "bold"), fg=GOLD, bg=PANEL, padx=8)
        rel_lbl.pack(side="left")
        btn = tk.Button(
            row, text="Update EBOOT", bg="#28314A", fg="#FFFFFF", activebackground="#364466", activeforeground="#FFFFFF",
            relief="flat", font=(UI_FONT, 9), padx=10, pady=4, state="disabled", cursor="hand2",
            command=lambda p=proj: _update_one(p),
        )
        btn.pack(side="right", padx=10, pady=5)
        row_widgets[proj.slug] = {"slug": proj.slug, "local": local_lbl, "rel": rel_lbl, "btn": btn}

    def _remember_psp(path_str: str) -> None:
        cfg["last_psp_dir"] = path_str
        save_config(cfg)

    def _remember_pc_dir(slug: str, path: Path) -> None:
        pc_dirs[slug] = str(path)
        cfg["pc_dirs"] = pc_dirs
        save_config(cfg)

    def _detect(silent: bool = False):
        roots = detect_psp_roots()
        if not roots:
            if not silent:
                messagebox.showinfo("Luminous Hub", "No PSP drive detected. Connect your PSP in USB mode and try again.")
            elif psp_var.get().strip() and Path(psp_var.get().strip()).is_dir():
                _scan()
            else:
                status_var.set("No PSP detected yet — connect your PSP in USB mode or click Browse...")
            return
        gdir_str = str(roots[0] / "PSP" / "GAME")
        psp_var.set(gdir_str)
        _remember_psp(gdir_str)
        _scan()

    def _browse():
        d = filedialog.askdirectory(title="Select PSP Drive or PSP/GAME Folder")
        if d:
            resolved = str(resolve_psp_game_dir(Path(d)))
            psp_var.set(resolved)
            _remember_psp(resolved)
            _scan()

    def _open_psp():
        raw = psp_var.get().strip()
        if not raw:
            return
        gdir = resolve_psp_game_dir(Path(raw))
        if gdir.is_dir():
            open_folder(gdir)
        else:
            messagebox.showwarning("Luminous Hub", f"Folder does not exist:\n{gdir}")

    def _refresh_badge(proj: LuminousProject) -> tuple[int, int]:
        w = row_widgets[proj.slug]
        st = scan_cache.get(proj.slug)
        info = release_cache.get(proj.slug)
        if not info:
            return (0, 0)
        tag = info["tag"]
        mb = info["eboot_size"] / 1048576.0
        can_dl = bool(info.get("eboot_url")) and not busy_flag["active"]
        if st and st["installed"]:
            if st["eboot_ok"] and info["eboot_size"] > 0 and st["eboot_bytes"] == info["eboot_size"]:
                w["rel"].configure(text=f"✓ Up to date ({tag})", fg=MINT)
                w["btn"].configure(text="Reinstall", state="normal" if can_dl else "disabled")
                return (1, 0)
            w["rel"].configure(text=f"↑ Update available ({tag})", fg=GOLD)
            w["btn"].configure(text="Update EBOOT", state="normal" if can_dl else "disabled")
            return (0, 1)
        w["rel"].configure(text=f"{tag} ({mb:.2f} MB)" if info["eboot_size"] else tag, fg=MUTED)
        w["btn"].configure(text="Install EBOOT", state="normal" if can_dl else "disabled")
        return (0, 0)

    def _scan():
        raw = psp_var.get().strip()
        if not raw:
            return
        gdir = resolve_psp_game_dir(Path(raw))
        found = 0
        up_to_date = 0
        outdated = 0
        for proj in PROJECTS:
            st = scan_project(gdir, proj)
            scan_cache[proj.slug] = st
            w = row_widgets[proj.slug]
            if st["installed"]:
                found += 1
                eb = f"EBOOT {st['eboot_mb']:.2f} MB" if st["eboot_ok"] else "EBOOT MISSING"
                dt = f"{st['scripts']} scenes" + (f" · {st['voices']:,} voices" if st["voices"] else "")
                if proj.has_videos:
                    dt += f" · {st['movies']} video(s)" if st["movies"] else " · No video"
                w["local"].configure(text=f"Installed  ·  {eb}  ·  {dt}", fg=MINT if st["data_ok"] and st["eboot_ok"] else GOLD)
            else:
                w["local"].configure(text="Not installed on this PSP", fg=MUTED)
            u, o = _refresh_badge(proj)
            up_to_date += u
            outdated += o
        if release_cache:
            status_var.set(f"Scanned {gdir} — {found} installed  ·  {up_to_date} up to date  ·  {outdated} update(s) available.")
        else:
            status_var.set(f"Scanned {gdir} — found {found} / {len(PROJECTS)} Luminous games installed.")

    def _update_hub():
        if busy_flag["active"]:
            return
        _set_busy(True, indeterminate=True)
        status_var.set("Checking GitHub Releases for Luminous Hub updates...")

        def work():
            url = f"https://api.github.com/repos/{GITHUB_OWNER}/{HUB_REPO}/releases/latest"
            req = Request(url, headers={"User-Agent": f"LuminousHub/{APP_VERSION}"})
            try:
                with urlopen(req, timeout=15, context=_make_ssl_context()) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            except Exception as e:
                err = str(e)
                root.after(0, lambda: (
                    _set_busy(False),
                    status_var.set(f"Hub update check failed: {err}"),
                    messagebox.showerror("Luminous Hub", f"Could not check for updates:\n{err}"),
                ))
                return

            tag = data.get("tag_name") or ""
            html_url = data.get("html_url") or f"https://github.com/{GITHUB_OWNER}/{HUB_REPO}/releases/latest"
            if not tag or _parse_version(tag) <= _parse_version(APP_VERSION):
                root.after(0, lambda: (
                    _set_busy(False),
                    status_var.set(f"Luminous Hub is up to date (v{APP_VERSION})."),
                    messagebox.showinfo("Luminous Hub", f"You already have the latest version (v{APP_VERSION})."),
                ))
                return

            assets = {a.get("name", ""): a.get("browser_download_url", "") for a in data.get("assets", [])}
            appimage_path = os.environ.get("APPIMAGE")
            if appimage_path and assets.get("LuminousHub-x86_64.AppImage"):
                try:
                    dl_url = assets["LuminousHub-x86_64.AppImage"]
                    root.after(0, lambda: status_var.set(f"Downloading Luminous Hub {tag}..."))
                    req2 = Request(dl_url, headers={"User-Agent": f"LuminousHub/{APP_VERSION}"})
                    tmp = Path(appimage_path + ".new")
                    with urlopen(req2, timeout=60, context=_make_ssl_context()) as r2:
                        total = int(r2.headers.get("Content-Length") or 0)
                        done = 0
                        with tmp.open("wb") as out:
                            while True:
                                chunk = r2.read(131072)
                                if not chunk:
                                    break
                                out.write(chunk)
                                done += len(chunk)
                                if total > 0:
                                    frac = done / total
                                    root.after(0, lambda f=frac: _set_progress(f))
                    os.chmod(tmp, 0o755)
                    os.replace(tmp, appimage_path)
                    root.after(0, lambda: (
                        _set_busy(False),
                        status_var.set(f"Updated to Luminous Hub {tag}! Restart to use it."),
                        messagebox.showinfo("Luminous Hub", f"Updated to {tag}!\nPlease close and reopen Luminous Hub."),
                    ))
                    return
                except Exception as e:
                    err = str(e)
                    root.after(0, lambda: (_set_busy(False), messagebox.showerror("Hub Update Failed", err)))
                    return

            if getattr(sys, "frozen", False) and os.name == "nt" and assets.get("LuminousHub-Windows.zip"):
                try:
                    dl_url = assets["LuminousHub-Windows.zip"]
                    exe_path = Path(sys.executable).resolve()
                    app_dir = exe_path.parent
                    tmp_dir = Path(tempfile.mkdtemp(prefix="lhub_upd_"))
                    zip_path = tmp_dir / "LuminousHub-Windows.zip"
                    root.after(0, lambda: status_var.set(f"Downloading Luminous Hub {tag} for Windows..."))
                    req2 = Request(dl_url, headers={"User-Agent": f"LuminousHub/{APP_VERSION}"})
                    with urlopen(req2, timeout=120, context=_make_ssl_context()) as r2:
                        total = int(r2.headers.get("Content-Length") or 0)
                        done = 0
                        with zip_path.open("wb") as out:
                            while True:
                                chunk = r2.read(131072)
                                if not chunk:
                                    break
                                out.write(chunk)
                                done += len(chunk)
                                if total > 0:
                                    frac = done / total
                                    root.after(0, lambda f=frac: _set_progress(f))
                    extract_dir = tmp_dir / "extract"
                    with zipfile.ZipFile(zip_path, "r") as zf:
                        zf.extractall(extract_dir)
                    new_dir = extract_dir / "LuminousHub"
                    if not new_dir.is_dir():
                        new_dir = extract_dir
                    bat_path = tmp_dir / "apply_update.bat"
                    bat_path.write_text(
                        "@echo off\r\n"
                        "setlocal\r\n"
                        "timeout /t 2 /nobreak > nul\r\n"
                        f'robocopy "{new_dir}" "{app_dir}" /E /MOVE /R:15 /W:1 > nul\r\n'
                        f'start "" "{exe_path}"\r\n'
                        f'rmdir /s /q "{tmp_dir}" > nul 2>&1\r\n',
                        encoding="utf-8",
                    )
                    flags = (
                        getattr(subprocess, "DETACHED_PROCESS", 0)
                        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                        | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
                    )
                    subprocess.Popen(["cmd", "/c", str(bat_path)], creationflags=flags, close_fds=True)
                    root.after(0, lambda: (
                        status_var.set(f"Installing Luminous Hub {tag}... restarting."),
                        root.destroy(),
                    ))
                    return
                except Exception as e:
                    err = str(e)
                    root.after(0, lambda: (_set_busy(False), messagebox.showerror("Hub Update Failed", err)))
                    return

            webbrowser.open(html_url)
            root.after(0, lambda: (
                _set_busy(False),
                status_var.set(f"Opened Luminous Hub {tag} release page in browser."),
            ))

        threading.Thread(target=work, daemon=True).start()

    def _check_releases():
        if busy_flag["active"]:
            return
        _set_busy(True, indeterminate=True)
        status_var.set(f"Checking GitHub Releases for all {len(PROJECTS)} Luminous projects...")

        def work():
            with ThreadPoolExecutor(max_workers=6) as ex:
                for proj, fut in [(p, ex.submit(fetch_latest_eboot_info, p)) for p in PROJECTS]:
                    try:
                        info = fut.result()
                        release_cache[proj.slug] = info
                        root.after(0, lambda p=proj: _refresh_badge(p))
                    except Exception:
                        root.after(0, lambda p=proj: row_widgets[p.slug]["rel"].configure(text="Error", fg=DANGER))

            def finish():
                _set_busy(False)
                up_to_date = 0
                outdated = 0
                for p in PROJECTS:
                    u, o = _refresh_badge(p)
                    up_to_date += u
                    outdated += o
                if scan_cache:
                    status_var.set(f"Releases checked — {up_to_date} up to date  ·  {outdated} update(s) available.")
                else:
                    status_var.set("Latest releases loaded! Click Scan PSP to compare against your PSP.")

            root.after(0, finish)

        threading.Thread(target=work, daemon=True).start()

    def _update_one(proj: LuminousProject):
        if busy_flag["active"]:
            return
        raw = psp_var.get().strip()
        if not raw:
            messagebox.showwarning("Luminous Hub", "Select a PSP/GAME folder first.")
            return
        info = release_cache.get(proj.slug)
        if not info or not info.get("eboot_url"):
            messagebox.showwarning("Luminous Hub", "Click Check Releases first.")
            return
        gdir = resolve_psp_game_dir(Path(raw))
        target = gdir / proj.slug
        _set_busy(True)

        def work():
            try:
                download_and_install_eboot(
                    target,
                    info["eboot_url"],
                    lambda m: root.after(0, lambda msg=m: status_var.set(msg)),
                    lambda f: root.after(0, lambda fr=f: _set_progress(fr)),
                )
                root.after(0, lambda: (
                    _set_busy(False),
                    _scan(),
                    messagebox.showinfo("Luminous Hub", f"Updated {proj.title} to {info['tag']}!"),
                ))
            except Exception as e:
                err = str(e)
                root.after(0, lambda: (_set_busy(False), status_var.set(f"Update failed: {err}"), messagebox.showerror("Update Failed", err)))

        threading.Thread(target=work, daemon=True).start()

    def _update_all():
        if busy_flag["active"]:
            return
        raw = psp_var.get().strip()
        if not raw or not release_cache:
            messagebox.showwarning("Luminous Hub", "Scan your PSP and click Check Releases first.")
            return
        gdir = resolve_psp_game_dir(Path(raw))
        _set_busy(True)

        def work():
            updated = 0
            skipped = 0
            errors: list[str] = []
            todo: list[tuple[LuminousProject, dict, dict]] = []
            for proj in PROJECTS:
                st = scan_project(gdir, proj)
                info = release_cache.get(proj.slug)
                if not (st["installed"] and info and info.get("eboot_url")):
                    continue
                if st["eboot_ok"] and info["eboot_size"] > 0 and st["eboot_bytes"] == info["eboot_size"]:
                    skipped += 1
                    continue
                todo.append((proj, st, info))

            total = max(1, len(todo))
            for idx, (proj, st, info) in enumerate(todo):
                try:
                    download_and_install_eboot(
                        st["target"],
                        info["eboot_url"],
                        lambda m: root.after(0, lambda msg=m: status_var.set(msg)),
                        lambda f, i=idx: root.after(0, lambda fr=(i + f) / total: _set_progress(fr)),
                    )
                    updated += 1
                except Exception as exc:
                    errors.append(f"{proj.title}: {exc}")

            msg = f"Updated: {updated}\nAlready up to date: {skipped}"
            if errors:
                msg += "\n\nFailed:\n• " + "\n• ".join(errors)
            root.after(0, lambda: (
                _set_busy(False),
                _scan(),
                messagebox.showinfo("Luminous Hub", msg),
            ))

        threading.Thread(target=work, daemon=True).start()

    def _pick_pc_source(proj: LuminousProject, shared_root: Optional[Path] = None) -> Optional[Path]:
        saved = pc_dirs.get(proj.slug)
        if saved and _validate_pc_source(proj.slug, Path(saved)):
            return Path(saved)
        if shared_root is not None:
            found = _find_pc_source_in_root(proj.slug, shared_root)
            if found:
                _remember_pc_dir(proj.slug, found)
                return found
        picked = filedialog.askdirectory(title=f"Select your PC copy folder for {proj.game_name}")
        if not picked:
            return None
        cand = Path(picked)
        found = _find_pc_source_in_root(proj.slug, cand)
        if not found:
            messagebox.showwarning("Luminous Hub", f"Required PC game files not found in:\n{cand}\n\nSkipping {proj.title}.")
            return None
        _remember_pc_dir(proj.slug, found)
        return found

    def _update_and_add_videos():
        if busy_flag["active"]:
            return
        raw = psp_var.get().strip()
        if not raw:
            messagebox.showwarning("Luminous Hub", "Connect your PSP or select your PSP/GAME folder first.")
            return
        picked_root = filedialog.askdirectory(title="Select Folder Containing Your PC Game Copies (for Videos)")
        if not picked_root:
            return
        search_root = Path(picked_root)
        gdir = resolve_psp_game_dir(Path(raw))
        _set_busy(True, indeterminate=True)

        def work():
            updated = 0
            vid_games = 0
            errors: list[str] = []
            for proj in PROJECTS:
                st = scan_project(gdir, proj)
                if not st["installed"]:
                    continue
                info = release_cache.get(proj.slug)
                if info and info.get("eboot_url") and not (
                    st["eboot_ok"] and info["eboot_size"] > 0 and st["eboot_bytes"] == info["eboot_size"]
                ):
                    try:
                        download_and_install_eboot(
                            st["target"],
                            info["eboot_url"],
                            lambda m: root.after(0, lambda msg=m: status_var.set(msg)),
                        )
                        updated += 1
                    except Exception as exc:
                        errors.append(f"{proj.title} EBOOT: {exc}")
                if proj.has_videos and proj.slug not in ("LuminousRabbit", "LuminousRabbits") and st["movies"] == 0:
                    pc_dir = _find_pc_source_in_root(proj.slug, search_root)
                    if pc_dir:
                        try:
                            nv = _sync_game_videos_to_psp(
                                proj,
                                st["target"],
                                pc_dir,
                                lambda m: root.after(0, lambda msg=m: status_var.set(msg)),
                            )
                            if nv > 0:
                                vid_games += 1
                        except Exception as exc:
                            errors.append(f"{proj.title} videos: {exc}")
            summary = f"Updated EBOOTs: {updated}\nAdded PSP MPEG-1 videos to {vid_games} game(s)."
            if errors:
                summary += "\n\nErrors:\n• " + "\n• ".join(errors)
            root.after(0, lambda: (
                _set_busy(False),
                _scan(),
                messagebox.showinfo("Luminous Hub", summary),
            ))

        threading.Thread(target=work, daemon=True).start()

    def _rebuild_scripts():
        if busy_flag["active"]:
            return
        raw = psp_var.get().strip()
        if not raw:
            messagebox.showwarning("Luminous Hub", "Connect your PSP or select your PSP/GAME folder first.")
            return
        gdir = resolve_psp_game_dir(Path(raw))

        targets: list[tuple[LuminousProject, dict, Path]] = []
        shared_roots: list[Path] = []
        for proj in PROJECTS:
            if proj.slug not in REBUILD_SUPPORTED:
                continue
            st = scan_project(gdir, proj)
            if not st["installed"]:
                continue
            pc_dir = None
            for sr in shared_roots:
                pc_dir = _find_pc_source_in_root(proj.slug, sr)
                if pc_dir:
                    _remember_pc_dir(proj.slug, pc_dir)
                    break
            if pc_dir is None:
                pc_dir = _pick_pc_source(proj)
            if pc_dir:
                for anc in (pc_dir.parent, pc_dir.parent.parent):
                    if anc.is_dir() and anc not in shared_roots:
                        shared_roots.append(anc)
                targets.append((proj, st, pc_dir))

        if not targets:
            messagebox.showinfo(
                "Luminous Hub",
                "No installed Luminous Series games selected for script rebuild.",
            )
            return

        _set_busy(True)

        def work():
            rebuilt: list[str] = []
            errors: list[str] = []
            total = max(1, len(targets))
            for idx, (proj, st, pc_dir) in enumerate(targets):
                try:
                    ok = _rebuild_scripts_to_psp(
                        proj,
                        st["target"],
                        pc_dir,
                        lambda m: root.after(0, lambda msg=m: status_var.set(msg)),
                        lambda f, i=idx: root.after(0, lambda fr=(i + f) / total: _set_progress(fr)),
                    )
                    if ok:
                        rebuilt.append(proj.title)
                    else:
                        errors.append(proj.title)
                except Exception as exc:
                    errors.append(f"{proj.title}: {exc}")
            parts = []
            if rebuilt:
                parts.append("Recompiled scripts/*.lrvn for:\n• " + "\n• ".join(rebuilt))
            if errors:
                parts.append("Failed:\n• " + "\n• ".join(errors))
            summary = "\n\n".join(parts) or "No scripts rebuilt."
            root.after(0, lambda: (
                _set_busy(False),
                _scan(),
                status_var.set("Script rebuild finished."),
                messagebox.showinfo("Luminous Hub", summary),
            ))

        threading.Thread(target=work, daemon=True).start()

    def _check_health():
        if busy_flag["active"]:
            return
        raw = psp_var.get().strip()
        if not raw:
            messagebox.showwarning("Luminous Hub", "Connect your PSP or select your PSP/GAME folder first.")
            return
        gdir = resolve_psp_game_dir(Path(raw))
        _set_busy(True, indeterminate=True)
        status_var.set("Checking PSP SD card health & verifying all installed Luminous files...")

        def work():
            rep = check_psp_health(gdir, release_cache)
            mnt = rep["mount"]
            lines = [
                f"Mount: {mnt['mount_point']} ({mnt['device'] or 'unknown'} · {mnt['fstype'] or 'FAT32'})",
                f"Mode: {'READ-ONLY (NEEDS REPAIR)' if mnt['read_only'] else 'Read/Write OK'}",
                f"Free space: {mnt['free_gb']:.1f} GB / {mnt['total_gb']:.1f} GB",
                f"Installed ports checked: {len(rep['games'])}",
            ]
            if rep["healthy"]:
                lines.append("\nAll EBOOT.PBP headers, scripts (.lrvn), and voice.pak archives are healthy!")
                msg = "\n".join(lines)
                root.after(0, lambda: (
                    _set_busy(False),
                    status_var.set("PSP Health: OK — SD card and all installed ports look healthy."),
                    messagebox.showinfo("PSP Health — OK", msg),
                ))
                return

            lines.append("\nIssues found:")
            for iss in rep["issues"]:
                lines.append(f"• {iss}")
            msg = "\n".join(lines)

            def finish():
                _set_busy(False)
                status_var.set(f"PSP Health: {len(rep['issues'])} issue(s) found.")
                if mnt["read_only"] and mnt["device"]:
                    if messagebox.askyesno(
                        "PSP Health — Read-Only SD Card",
                        msg + "\n\nAttempt automatic FAT32 repair now (does NOT erase saves or data)?",
                    ):
                        _set_busy(True, indeterminate=True)
                        status_var.set(f"Repairing FAT32 on {mnt['device']}...")

                        def do_repair():
                            ok, rmsg = repair_psp_filesystem(
                                gdir, lambda m: root.after(0, lambda s=m: status_var.set(s))
                            )
                            root.after(0, lambda: (
                                _set_busy(False),
                                _scan(),
                                status_var.set("FAT32 repair finished." if ok else "FAT32 repair failed."),
                                (messagebox.showinfo if ok else messagebox.showerror)("PSP Repair", rmsg),
                            ))

                        threading.Thread(target=do_repair, daemon=True).start()
                else:
                    messagebox.showwarning("PSP Health — Issues Found", msg)

            root.after(0, finish)

        threading.Thread(target=work, daemon=True).start()

    upd_hub_btn.configure(command=_update_hub)
    detect_btn.configure(command=_detect)
    browse_btn.configure(command=_browse)
    open_btn.configure(command=_open_psp)
    scan_btn.configure(command=_scan)
    check_btn.configure(command=_check_releases)
    health_btn.configure(command=_check_health)
    update_all_btn.configure(command=_update_all)
    videos_btn.configure(command=_update_and_add_videos)
    rebuild_btn.configure(command=_rebuild_scripts)

    # Auto-detect PSP and fetch latest GitHub releases right after the window appears.
    root.after(180, lambda: (_detect(silent=True), _check_releases()))
    root.mainloop()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Luminous Hub — PSP Series EBOOT Updater & Script Rebuilder")
    ap.add_argument("--version", action="version", version=f"Luminous Hub {APP_VERSION}")
    ap.add_argument("--list", action="store_true", help="List all Luminous Series projects & latest GitHub releases")
    ap.add_argument("--scan", type=Path, help="Scan a PSP drive or PSP/GAME folder")
    ap.add_argument("--update-all", type=Path, help="Update outdated EBOOT.PBP files for installed Luminous games")
    ap.add_argument("--health", type=Path, help="Check PSP SD card read/write state, EBOOT/script/voice integrity")
    ap.add_argument("--repair", action="store_true", help="Attempt FAT32 repair if --health detects a read-only SD card")
    ap.add_argument("--rebuild-scripts", type=Path, help="Rebuild data/scripts/*.lrvn for installed Luminous games on a PSP folder")
    ap.add_argument("--pc-root", type=Path, help="Folder containing your local PC game copies (used with --rebuild-scripts)")
    ap.add_argument("--force", action="store_true", help="Force re-download even when EBOOT size already matches")
    args = ap.parse_args()

    if args.list:
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = [(p, ex.submit(fetch_latest_eboot_info, p)) for p in PROJECTS]
            for p, f in futs:
                try:
                    info = f.result()
                    print(f"{p.slug:20s}  {info['tag']:8s}  EBOOT={info['eboot_size']/1048576:.2f} MB  ({p.game_name})")
                except Exception as exc:
                    print(f"{p.slug:20s}  {'(pending)':8s}  —  ({p.game_name}) [{exc}]")
        return 0

    if args.scan:
        gdir = resolve_psp_game_dir(args.scan)
        print(f"Scanning {gdir}:")
        for p in PROJECTS:
            st = scan_project(gdir, p)
            status = "INSTALLED" if st["installed"] else "—"
            print(f"  {p.slug:20s}  {status:9s}  eboot={st['eboot_mb']:.2f}MB  scripts={st['scripts']:3d}  voices={st['voices']:,}")
        return 0

    if args.health:
        gdir = resolve_psp_game_dir(args.health)
        rcache = {}
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = [(p, ex.submit(fetch_latest_eboot_info, p)) for p in PROJECTS]
            for p, f in futs:
                try:
                    rcache[p.slug] = f.result()
                except Exception:
                    pass
        rep = check_psp_health(gdir, rcache)
        m = rep["mount"]
        print(f"PSP Mount: {m['mount_point']} ({m['device'] or '?'} · {m['fstype'] or 'FAT32'})  mode={'RO!' if m['read_only'] else 'RW'}  free={m['free_gb']:.1f}/{m['total_gb']:.1f} GB")
        for g in rep["games"]:
            tag = f" [OUTDATED vs {g['remote_tag']}]" if g["outdated"] else ""
            sc = f"bad_lrvn={g['bad_scripts']}" if g["bad_scripts"] else f"lrvn={g['scripts']}"
            vp = "VOICE_BAD!" if g["voice_bad"] else "voice=OK"
            print(f"  {g['slug']:20s}  eboot={'OK' if g['eboot_ok'] else 'BAD!'} ({g['eboot_bytes']:,} B){tag}  {sc}  {vp}")
        if rep["issues"]:
            print("ISSUES:")
            for iss in rep["issues"]:
                print(f"  - {iss}")
            if args.repair and m["read_only"] and m["device"]:
                ok, rmsg = repair_psp_filesystem(gdir, print)
                print(rmsg)
                return 0 if ok else 1
            return 1
        print("HEALTH: OK")
        return 0

    if args.update_all:
        gdir = resolve_psp_game_dir(args.update_all)
        for p in PROJECTS:
            st = scan_project(gdir, p)
            if not st["installed"]:
                continue
            try:
                info = fetch_latest_eboot_info(p)
                if not info.get("eboot_url"):
                    continue
                if not args.force and st["eboot_ok"] and info["eboot_size"] > 0 and st["eboot_bytes"] == info["eboot_size"]:
                    print(f"  {p.slug:20s}  already up to date ({info['tag']})")
                    continue
                download_and_install_eboot(st["target"], info["eboot_url"], print)
            except Exception as exc:
                print(f"  {p.slug:20s}  ERROR: {exc}")
        return 0

    if args.rebuild_scripts:
        if not args.pc_root or not args.pc_root.is_dir():
            print("ERROR: --rebuild-scripts requires --pc-root <folder>", file=sys.stderr)
            return 2
        gdir = resolve_psp_game_dir(args.rebuild_scripts)
        rebuilt = 0
        for p in PROJECTS:
            if p.slug not in REBUILD_SUPPORTED:
                continue
            st = scan_project(gdir, p)
            if not st["installed"]:
                continue
            pc_dir = _find_pc_source_in_root(p.slug, args.pc_root)
            if not pc_dir:
                print(f"  {p.slug:20s}  skipped (PC source not found under {args.pc_root})")
                continue
            ok = _rebuild_scripts_to_psp(p, st["target"], pc_dir, lambda m, slug=p.slug: print(f"  [{slug}] {m}"))
            print(f"  {p.slug:20s}  {'OK' if ok else 'FAILED'}")
            if ok:
                rebuilt += 1
        print(f"Rebuilt scripts for {rebuilt} game(s).")
        return 0

    return launch_gui()


if __name__ == "__main__":
    raise SystemExit(main())
