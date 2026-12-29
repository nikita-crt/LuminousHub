#!/usr/bin/env python3
"""Luminous Hub — All-in-one PSP EBOOT updater & health checker for the Luminous Series.

Detects your PSP Memory Stick / SD card, scans all 11 Luminous Series ports
(Rabbit, Rabbits, Song, Milk, Prohibited, Black), checks GitHub Releases for
the latest EBOOT.PBP, and updates them cleanly WITHOUT touching data/ or saves!

Zero copyrighted game assets are included, bundled, or uploaded (MIT License).
"""

from __future__ import annotations

import argparse
import json
import os
import ssl
import string
import struct
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.request import Request, urlopen

APP_VERSION = "0.1.26"
GITHUB_OWNER = "nikita-crt"
HUB_REPO = "LuminousHub"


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


def _make_ssl_context() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _is_psp_root(path: Path) -> bool:
    return (path / "PSP").is_dir() and (
        (path / "PSP" / "GAME").is_dir()
        or (path / "MEMSTICK.IND").is_file()
        or (path / "MSTK_PRO.IND").is_file()
    )


def detect_psp_roots() -> list[Path]:
    found: list[Path] = []
    if os.name == "nt":
        for letter in string.ascii_uppercase:
            root = Path(f"{letter}:\\")
            if root.exists() and _is_psp_root(root):
                found.append(root)
    else:
        for base in (Path("/run/media"), Path("/media"), Path("/mnt")):
            if not base.is_dir():
                continue
            for child in base.iterdir():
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


def _find_pc_video_sources(slug: str, search_root: Path) -> Optional[Path]:
    """Locate the user's PC game folder containing op.ypf or dx.npk for video conversion."""
    candidates: dict[str, list[Path]] = {
        "LuminousProhibited": [
            search_root / "05_Euphoria" / "Euphoria",
            search_root / "Euphoria-00f15a8e1LO-xd" / "Euphoria",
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
            search_root / "Muramasa",
            search_root,
        ],
        "LuminousClown": [
            search_root / "Gore Screaming Show" / "Gore Screaming Show",
            search_root / "Gore Screaming Show",
        ],
        "LuminousBlack": [
            search_root / "09_Bible_Black" / "Bible-Black-The-Game_Win_EN-JA_ISO-Version",
            search_root / "09_Bible_Black" / "Bible-Black-The-Game_Win_EN-JA_ISO-Version" / "BBLACK",
            search_root / "09_Bible_Black",
            search_root / "BBLACK",
        ],
    }
    for cand in candidates.get(slug, []):
        if slug == "LuminousBlack":
            if (cand / "A98SYS.PAK").is_file() or (cand / "BBLACK" / "A98SYS.PAK").is_file():
                return cand
        if slug in ("LuminousProhibited", "LuminousAgape", "LuminousDead"):
            if any((cand / rel).is_file() for rel in ("pac/op.ypf", "pac/OP.ypf", "op.ypf", "OP.ypf")):
                return cand
        else:
            if (cand / "dx.npk").is_file() and (cand / "script.npk").is_file():
                return cand
    return None


def _sync_game_videos_to_psp(
    proj: LuminousProject,
    psp_target: Path,
    search_root: Path,
    progress_cb: Callable[[str], None],
) -> int:
    import shutil
    import subprocess
    import sys
    import tempfile

    if not shutil.which("ffmpeg"):
        progress_cb("ffmpeg not installed — cannot convert videos.")
        return 0
    pc_dir = _find_pc_video_sources(proj.slug, search_root)
    if not pc_dir:
        return 0
    out_movies = psp_target / "data" / "movies"
    stage_parent = search_root if search_root.is_dir() else None
    tmp_root = Path(tempfile.mkdtemp(prefix="lhub_vid_", dir=str(stage_parent) if stage_parent else None))
    try:
        # Delegate to the project's own build_movies.py when available alongside search_root.
        bm_path = Path("/mnt/BIG_GAMES/Dev/Luminous/Repos") / proj.slug / "tools" / "build_movies.py"
        if not bm_path.is_file():
            bm_path = Path("/mnt/BIG_GAMES") / proj.slug / "tools" / "build_movies.py"
        py_exe = shutil.which("python3") or shutil.which("python") or ("" if getattr(sys, "frozen", False) else sys.executable)
        ran_bm = False
        if bm_path.is_file() and py_exe:
            progress_cb(f"Converting {proj.title} video(s) -> PSP MPEG-1...")
            res = subprocess.run(
                [py_exe, str(bm_path), "--game", proj.slug, "--game-dir", str(pc_dir), "--out", str(tmp_root)],
                check=False,
            )
            ran_bm = res.returncode == 0
        if not ran_bm and proj.slug in ("LuminousProhibited", "LuminousAgape", "LuminousDead"):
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
                )
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error", "-i", str(op_src),
                        "-vn", "-ar", "44100", "-ac", "2", "-c:a", "libvorbis", "-q:a", "3",
                        "-f", "ogg", str(odir / "audio.ogg"),
                    ],
                    check=False,
                )
                (odir / "meta.txt").write_text("fps=24\nframes=0\nformat=mpeg1\n", encoding="utf-8")

        copied = 0
        for item in sorted(tmp_root.rglob("*")):
            if item.is_file():
                rel = item.relative_to(tmp_root)
                dst = out_movies / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, dst)
                copied += 1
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
) -> bool:
    """Convert missing cg/tip/ chat-bubble PNGs (480x272) and recompile bn.ypf -> data/scripts/*.lrvn."""
    import io
    from PIL import Image

    pac = pc_dir / "pac" if (pc_dir / "pac").is_dir() else pc_dir
    if not (pac / "cg.ypf").is_file() or not (pac / "bn.ypf").is_file():
        return False

    tools_dir = _find_bundled_tools_dir("dead")
    if not tools_dir:
        return False

    old_path = list(sys.path)
    for stale in ("ypf_extract", "ystb_compile", "pack_pak", "build_dead_data"):
        sys.modules.pop(stale, None)
    try:
        import importlib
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

        progress_cb("Adding Dead Days cg/tip/ chat-bubble frames...")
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
                dst = out_bg / f"{stem}.png"
                if dst.exists():
                    continue
                raw = cg.read_entry(ent, fh)
                img = Image.open(io.BytesIO(raw)).convert("RGB")
                if img.size != (480, 272):
                    img = img.resize((480, 272), Image.Resampling.LANCZOS)
                img.save(dst, format="PNG", optimize=False)
                added += 1

        known_bgm = {p.stem.lower() for p in out_bgm.glob("*.ogg")} if out_bgm.is_dir() else set()
        known_se = {p.stem.lower() for p in out_se.glob("*.ogg")} if out_se.is_dir() else set()
        known_voices: set[str] = set()
        progress_cb(f"Added {added} tip frames — recompiling Dead Days scripts...")
        build_dead_data.build_scripts(
            pac / "bn.ypf", out_scripts, known_bgs, known_chars, known_bgm, known_se, known_voices
        )
        return True
    finally:
        sys.path[:] = old_path


def _rebuild_black_chars_and_scripts(
    psp_target: Path,
    pc_dir: Path,
    progress_cb: Callable[[str], None],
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

    old_path = list(sys.path)
    for stale in ("a98_extract", "edt_decode", "hgo_compile", "pack_pak", "build_black_data"):
        sys.modules.pop(stale, None)
    try:
        import importlib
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

        progress_cb("Extracting K*.EDT character sprites -> data/char/...")
        n_ch, valid_chars = build_black_data.build_chars(sys_pak, out_char, 4)

        valid_bgs = {p.stem.lower() for p in out_bg.glob("*.png")} if out_bg.is_dir() else set()
        valid_bgms = {p.stem.lower() for p in out_bgm.glob("*.ogg")} if out_bgm.is_dir() else set()
        valid_ses = {p.stem.lower() for p in out_se.glob("*.ogg")} if out_se.is_dir() else set()

        progress_cb(f"Extracted {n_ch} sprites — recompiling Bible Black scripts...")
        build_black_data.build_scripts(
            sys_pak, out_scripts, valid_bgs, valid_ses, valid_bgms, ref_voices, valid_chars, pic_map
        )
        return True
    finally:
        sys.path[:] = old_path


def _rebuild_scripts_to_psp(
    proj: LuminousProject,
    psp_target: Path,
    pc_dir: Path,
    progress_cb: Callable[[str], None],
) -> bool:
    """Recompile only data/scripts/*.lrvn in-process using bundled compilers (zero external Python needed)."""
    if proj.slug == "LuminousDead":
        return _rebuild_dead_tips_and_scripts(psp_target, pc_dir, progress_cb)
    if proj.slug == "LuminousBlack":
        return _rebuild_black_chars_and_scripts(psp_target, pc_dir, progress_cb)
    import importlib
    import shutil
    import tempfile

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

    out_scripts = psp_target / "data" / "scripts"
    out_scripts.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="lhub_scr_"))
    old_path = list(sys.path)
    old_argv = list(sys.argv)
    # Remove any previously imported sibling modules with the same names (npk3_extract/sq_compile/pack_pak).
    for stale in ("npk3_extract", "sq_compile", "pack_pak", "build_totono_data", "build_muramasa_data"):
        sys.modules.pop(stale, None)
    try:
        sys.path.insert(0, str(tools_dir))
        mod = importlib.import_module(mod_name)
        progress_cb(f"Recompiling {proj.title} scripts/*.lrvn...")
        sys.argv = [
            f"{mod_name}.py",
            "--game-dir", str(pc_dir),
            "--work", str(work_dir),
            "--scripts-only",
            "--out-scripts", str(out_scripts),
        ]
        rc = mod.main()
        return rc == 0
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


def download_and_install_eboot(
    target_dir: Path,
    eboot_url: str,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = target_dir / "EBOOT.PBP.tmp"
    final_path = target_dir / "EBOOT.PBP"
    if progress_cb:
        progress_cb(f"Downloading {eboot_url} ...")
    req = Request(eboot_url, headers={"User-Agent": f"LuminousHub/{APP_VERSION}"})
    with urlopen(req, timeout=60.0, context=_make_ssl_context()) as resp, tmp_path.open("wb") as out:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            out.write(chunk)
    # Sanity check PSP PBP header (\x00PBP)
    with tmp_path.open("rb") as f:
        magic = f.read(4)
    if magic != b"\x00PBP":
        tmp_path.unlink(missing_ok=True)
        raise ValueError(f"Downloaded file is not a valid PSP EBOOT.PBP (magic={magic!r})")
    tmp_path.replace(final_path)
    if progress_cb:
        progress_cb(f"Updated {final_path} ({final_path.stat().st_size / 1048576:.2f} MB)")
    return final_path


def launch_gui() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox

    BG = "#0B0C12"
    PANEL = "#141622"
    HEADER = "#1E2235"
    TEXT = "#F4F6FC"
    MUTED = "#A6B0C8"
    MINT = "#7FD8A8"
    GOLD = "#E4B85A"

    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    root = tk.Tk()
    root.title(f"Luminous Hub v{APP_VERSION} — PSP Series Updater")
    root.geometry("820x680")
    root.minsize(720, 480)
    root.configure(bg=BG)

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

    hdr = tk.Frame(root, bg=HEADER, height=66)
    hdr.pack(fill="x", side="top")
    hdr.pack_propagate(False)
    tb = tk.Frame(hdr, bg=HEADER)
    tb.pack(side="left", padx=18, pady=10)
    tk.Label(tb, text=f"Luminous Hub  v{APP_VERSION}", font=("Segoe UI", 16, "bold"), fg="#FFFFFF", bg=HEADER).pack(anchor="w")
    tk.Label(tb, text="All-in-one PSP EBOOT.PBP updater for all 11 Luminous Series ports  ·  Never touches saves or data/",
             font=("Segoe UI", 9), fg=MUTED, bg=HEADER).pack(anchor="w")
    tk.Button(hdr, text="Update Hub", bg="#315E9E", fg="#FFFFFF", relief="flat", padx=12, pady=5,
              command=lambda: _update_hub()).pack(side="right", padx=18)

    top = tk.Frame(root, bg=BG, padx=18, pady=8)
    top.pack(fill="x", side="top")
    psp_var = tk.StringVar()
    tk.Label(top, text="PSP / GAME folder:", font=("Segoe UI", 9, "bold"), fg=TEXT, bg=BG).pack(side="left")
    tk.Entry(top, textvariable=psp_var, font=("Segoe UI", 9), bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
             highlightthickness=1, highlightbackground="#2E3552", highlightcolor="#5C7CFA").pack(side="left", fill="x", expand=True, padx=8, ipady=4)
    tk.Button(top, text="Detect PSP", bg="#2B6E4E", fg="#FFFFFF", relief="flat", padx=10, pady=3,
              command=lambda: _detect()).pack(side="left", padx=(0, 6))
    tk.Button(top, text="Browse...", bg=PANEL, fg=TEXT, relief="flat", padx=10, pady=3,
              command=lambda: _browse()).pack(side="left")

    # Pack bottom bar BEFORE the scrollable list so buttons are always visible on smaller screens.
    status_var = tk.StringVar(value="Connect your PSP in USB mode or browse to your PSP/GAME folder.")
    bot = tk.Frame(root, bg=BG, padx=18, pady=10)
    bot.pack(fill="x", side="bottom")
    tk.Label(bot, textvariable=status_var, font=("Segoe UI", 9), fg=MUTED, bg=BG).pack(anchor="w", pady=(0, 6))
    btn_row = tk.Frame(bot, bg=BG)
    btn_row.pack(fill="x")
    tk.Button(btn_row, text="Scan PSP", bg=PANEL, fg=TEXT, relief="flat", padx=14, pady=6, command=lambda: _scan()).pack(side="left")
    tk.Button(btn_row, text="Check Releases", bg="#315E9E", fg="#FFFFFF", relief="flat", padx=14, pady=6,
              command=lambda: _check_releases()).pack(side="left", padx=8)
    tk.Button(btn_row, text="Update All Installed", bg="#2B6E4E", fg="#FFFFFF", relief="flat", padx=14, pady=6,
              command=lambda: _update_all()).pack(side="right")
    tk.Button(btn_row, text="Update & Add Videos", bg="#6A4498", fg="#FFFFFF", relief="flat", padx=12, pady=6,
              command=lambda: _update_and_add_videos()).pack(side="right", padx=(0, 8))
    tk.Button(btn_row, text="Rebuild Scripts", bg="#8A5A28", fg="#FFFFFF", relief="flat", padx=12, pady=6,
              command=lambda: _rebuild_scripts()).pack(side="right", padx=(0, 8))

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
    row_widgets: dict[str, dict] = {}

    for proj in PROJECTS:
        row = tk.Frame(cards_frame, bg=PANEL, bd=0, highlightthickness=1, highlightbackground="#2E3552")
        row.pack(fill="x", pady=3)
        tk.Frame(row, bg=proj.accent, width=6).pack(side="left", fill="y")
        info = tk.Frame(row, bg=PANEL, padx=10, pady=5)
        info.pack(side="left", fill="x", expand=True)
        tk.Label(info, text=f"{proj.title}  —  {proj.game_name}", font=("Segoe UI", 10, "bold"), fg=TEXT, bg=PANEL).pack(anchor="w")
        local_lbl = tk.Label(info, text="Not scanned yet", font=("Segoe UI", 9), fg=MUTED, bg=PANEL)
        local_lbl.pack(anchor="w")
        rel_lbl = tk.Label(row, text="Latest: —", font=("Segoe UI", 9, "bold"), fg=GOLD, bg=PANEL, padx=8)
        rel_lbl.pack(side="left")
        btn = tk.Button(row, text="Update EBOOT", bg="#28314A", fg="#FFFFFF", relief="flat", padx=10, pady=4,
                        state="disabled", command=lambda p=proj: _update_one(p))
        btn.pack(side="right", padx=10, pady=5)
        row_widgets[proj.slug] = {"local": local_lbl, "rel": rel_lbl, "btn": btn}

    def _detect():
        roots = detect_psp_roots()
        if not roots:
            messagebox.showinfo("Luminous Hub", "No PSP drive detected. Connect your PSP in USB mode and try again.")
            return
        psp_var.set(str(roots[0] / "PSP" / "GAME"))
        _scan()

    def _browse():
        d = filedialog.askdirectory(title="Select PSP Drive or PSP/GAME Folder")
        if d:
            psp_var.set(str(resolve_psp_game_dir(Path(d))))
            _scan()

    scan_cache: dict[str, dict] = {}

    def _refresh_badge(proj: LuminousProject) -> tuple[int, int]:
        w = row_widgets[proj.slug]
        st = scan_cache.get(proj.slug)
        info = release_cache.get(proj.slug)
        if not info:
            return (0, 0)
        tag = info["tag"]
        mb = info["eboot_size"] / 1048576.0
        if st and st["installed"]:
            if st["eboot_ok"] and info["eboot_size"] > 0 and st["eboot_bytes"] == info["eboot_size"]:
                w["rel"].configure(text=f"✓ Up to date ({tag})", fg=MINT)
                w["btn"].configure(text="Reinstall", state="normal")
                return (1, 0)
            w["rel"].configure(text=f"↑ Update available ({tag})", fg=GOLD)
            w["btn"].configure(text="Update EBOOT", state="normal")
            return (0, 1)
        w["rel"].configure(text=f"{tag} ({mb:.2f} MB)", fg=MUTED)
        w["btn"].configure(text="Install EBOOT", state="normal")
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
        status_var.set("Checking GitHub Releases for Luminous Hub updates...")

        def work():
            import sys
            import webbrowser
            url = f"https://api.github.com/repos/{GITHUB_OWNER}/{HUB_REPO}/releases/latest"
            req = Request(url, headers={"User-Agent": f"LuminousHub/{APP_VERSION}"})
            try:
                with urlopen(req, timeout=15, context=_make_ssl_context()) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            except Exception as e:
                root.after(0, lambda err=str(e): (
                    status_var.set(f"Hub update check failed: {err}"),
                    messagebox.showerror("Luminous Hub", f"Could not check for updates:\n{err}"),
                ))
                return

            tag = data.get("tag_name") or ""
            html_url = data.get("html_url") or f"https://github.com/{GITHUB_OWNER}/{HUB_REPO}/releases/latest"
            if tag == f"v{APP_VERSION}" or not tag:
                root.after(0, lambda: (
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
                        tmp.write_bytes(r2.read())
                    os.chmod(tmp, 0o755)
                    os.replace(tmp, appimage_path)
                    root.after(0, lambda: (
                        status_var.set(f"Updated to Luminous Hub {tag}! Restart to use it."),
                        messagebox.showinfo("Luminous Hub", f"Updated to {tag}!\nPlease close and reopen Luminous Hub."),
                    ))
                    return
                except Exception as e:
                    root.after(0, lambda err=str(e): messagebox.showerror("Hub Update Failed", err))
                    return

            if getattr(sys, "frozen", False) and os.name == "nt" and assets.get("LuminousHub-Windows.zip"):
                try:
                    import shutil
                    import subprocess
                    import tempfile
                    import zipfile

                    dl_url = assets["LuminousHub-Windows.zip"]
                    exe_path = Path(sys.executable).resolve()
                    app_dir = exe_path.parent
                    tmp_dir = Path(tempfile.mkdtemp(prefix="lhub_upd_"))
                    zip_path = tmp_dir / "LuminousHub-Windows.zip"
                    root.after(0, lambda: status_var.set(f"Downloading Luminous Hub {tag} for Windows..."))
                    req2 = Request(dl_url, headers={"User-Agent": f"LuminousHub/{APP_VERSION}"})
                    with urlopen(req2, timeout=120, context=_make_ssl_context()) as r2:
                        zip_path.write_bytes(r2.read())
                    extract_dir = tmp_dir / "extract"
                    with zipfile.ZipFile(zip_path, "r") as zf:
                        zf.extractall(extract_dir)
                    new_dir = extract_dir / "LuminousHub"
                    if not new_dir.is_dir():
                        new_dir = extract_dir
                    bat_path = tmp_dir / "apply_update.bat"
                    bat_path.write_text(
                        "@echo off\n"
                        "ping 127.0.0.1 -n 2 > nul\n"
                        f'robocopy "{new_dir}" "{app_dir}" /E /MOVE /R:5 /W:1 > nul\n'
                        f'start "" "{exe_path}"\n'
                        f'rmdir /s /q "{tmp_dir}" > nul 2>&1\n',
                        encoding="utf-8",
                    )
                    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                    subprocess.Popen(["cmd", "/c", str(bat_path)], creationflags=flags, close_fds=True)
                    root.after(0, lambda: (
                        status_var.set(f"Installing Luminous Hub {tag}... restarting."),
                        root.destroy(),
                    ))
                    return
                except Exception as e:
                    root.after(0, lambda err=str(e): messagebox.showerror("Hub Update Failed", err))
                    return

            webbrowser.open(html_url)
            root.after(0, lambda: status_var.set(f"Opened Luminous Hub {tag} release page in browser."))

        threading.Thread(target=work, daemon=True).start()

    def _check_releases():
        status_var.set(f"Checking GitHub Releases for all {len(PROJECTS)} Luminous projects...")
        def work():
            with ThreadPoolExecutor(max_workers=6) as ex:
                for proj, fut in [(p, ex.submit(fetch_latest_eboot_info, p)) for p in PROJECTS]:
                    try:
                        info = fut.result()
                        release_cache[proj.slug] = info
                        root.after(0, lambda p=proj: _refresh_badge(p))
                    except Exception:
                        root.after(0, lambda p=proj: row_widgets[p.slug]["rel"].configure(text="Error", fg=GOLD))
            def finish():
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
        def work():
            try:
                download_and_install_eboot(target, info["eboot_url"],
                                           lambda m: root.after(0, lambda msg=m: status_var.set(msg)))
                root.after(0, lambda: (_scan(), messagebox.showinfo("Luminous Hub", f"Updated {proj.title} to {info['tag']}!")))
            except Exception as e:
                root.after(0, lambda err=str(e): messagebox.showerror("Update Failed", err))
        threading.Thread(target=work, daemon=True).start()

    def _update_all():
        raw = psp_var.get().strip()
        if not raw or not release_cache:
            messagebox.showwarning("Luminous Hub", "Scan your PSP and click Check Releases first.")
            return
        gdir = resolve_psp_game_dir(Path(raw))
        def work():
            updated = 0
            for proj in PROJECTS:
                st = scan_project(gdir, proj)
                info = release_cache.get(proj.slug)
                if st["installed"] and info and info.get("eboot_url"):
                    download_and_install_eboot(st["target"], info["eboot_url"],
                                               lambda m: root.after(0, lambda msg=m: status_var.set(msg)))
                    updated += 1
            root.after(0, lambda: (_scan(), messagebox.showinfo("Luminous Hub", f"Updated {updated} installed EBOOT.PBP file(s)!")))
        threading.Thread(target=work, daemon=True).start()

    def _update_and_add_videos():
        raw = psp_var.get().strip()
        if not raw:
            messagebox.showwarning("Luminous Hub", "Connect your PSP or select your PSP/GAME folder first.")
            return
        default_root = Path("/mnt/BIG_GAMES/YosugaNoSoraPSP-work")
        search_root = default_root if default_root.is_dir() else Path(filedialog.askdirectory(title="Select Folder Containing Your PC Game Copies") or "")
        if not str(search_root) or not search_root.is_dir():
            return
        gdir = resolve_psp_game_dir(Path(raw))

        def work():
            updated = 0
            vid_games = 0
            for proj in PROJECTS:
                st = scan_project(gdir, proj)
                if not st["installed"]:
                    continue
                info = release_cache.get(proj.slug)
                if info and info.get("eboot_url"):
                    download_and_install_eboot(st["target"], info["eboot_url"],
                                               lambda m: root.after(0, lambda msg=m: status_var.set(msg)))
                    updated += 1
                if proj.has_videos and proj.slug not in ("LuminousRabbit", "LuminousRabbits") and st["movies"] == 0:
                    nv = _sync_game_videos_to_psp(
                        proj, st["target"], search_root,
                        lambda m: root.after(0, lambda msg=m: status_var.set(msg)),
                    )
                    if nv > 0:
                        vid_games += 1
            root.after(0, lambda: (
                _scan(),
                messagebox.showinfo(
                    "Luminous Hub",
                    f"Done!\nUpdated EBOOTs: {updated}\nAdded PSP MPEG-1 videos to {vid_games} game(s).",
                ),
            ))

        threading.Thread(target=work, daemon=True).start()

    def _rebuild_scripts():
        raw = psp_var.get().strip()
        if not raw:
            messagebox.showwarning("Luminous Hub", "Connect your PSP or select your PSP/GAME folder first.")
            return
        gdir = resolve_psp_game_dir(Path(raw))
        default_root = Path("/mnt/BIG_GAMES/Dev/Luminous/Contenido")
        if not default_root.is_dir():
            default_root = Path("/mnt/BIG_GAMES/YosugaNoSoraPSP-work")

        targets: list[tuple[LuminousProject, dict, Path]] = []
        for proj in PROJECTS:
            if proj.slug not in ("YouMeAndLuminous", "LuminousMuramasa", "LuminousDead", "LuminousBlack"):
                continue
            st = scan_project(gdir, proj)
            if not st["installed"]:
                continue
            pc_dir = _find_pc_video_sources(proj.slug, default_root) if default_root.is_dir() else None
            if not pc_dir:
                picked = filedialog.askdirectory(
                    title=f"Select your PC copy folder for {proj.game_name}"
                )
                if not picked:
                    continue
                cand = Path(picked)
                if proj.slug == "LuminousBlack":
                    ok = (cand / "A98SYS.PAK").is_file() or (cand / "BBLACK" / "A98SYS.PAK").is_file()
                    if not ok:
                        messagebox.showwarning("Luminous Hub", f"Could not find A98SYS.PAK in:\n{cand}\n\nSkipping {proj.title}.")
                        continue
                elif proj.slug == "LuminousDead":
                    ok = (cand / "pac" / "bn.ypf").is_file() or (cand / "bn.ypf").is_file()
                    if not ok:
                        messagebox.showwarning("Luminous Hub", f"Could not find bn.ypf in:\n{cand}\n\nSkipping {proj.title}.")
                        continue
                elif not (cand / "script.npk").is_file():
                    messagebox.showwarning(
                        "Luminous Hub",
                        f"Could not find script.npk in:\n{cand}\n\nSkipping {proj.title}.",
                    )
                    continue
                pc_dir = cand
            targets.append((proj, st, pc_dir))

        if not targets:
            messagebox.showinfo("Luminous Hub", "No installed Totono / Muramasa / Dead Days / Bible Black games selected.")
            return

        def work():
            rebuilt = []
            errors = []
            for proj, st, pc_dir in targets:
                try:
                    if _rebuild_scripts_to_psp(
                        proj, st["target"], pc_dir,
                        lambda m: root.after(0, lambda msg=m: status_var.set(msg)),
                    ):
                        rebuilt.append(proj.title)
                    else:
                        errors.append(proj.title)
                except Exception as exc:
                    errors.append(f"{proj.title}: {exc}")
            parts = []
            if rebuilt:
                parts.append(f"Recompiled scripts/*.lrvn for:\n• " + "\n• ".join(rebuilt))
            if errors:
                parts.append("Failed:\n• " + "\n• ".join(errors))
            summary = "\n\n".join(parts) or "No scripts rebuilt."
            root.after(0, lambda: (
                _scan(),
                status_var.set("Script rebuild finished."),
                messagebox.showinfo("Luminous Hub", summary),
            ))

        threading.Thread(target=work, daemon=True).start()

    root.mainloop()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Luminous Hub — PSP Series EBOOT Updater")
    ap.add_argument("--list", action="store_true", help="List all Luminous Series projects & latest GitHub releases")
    ap.add_argument("--scan", type=Path, help="Scan a PSP drive or PSP/GAME folder")
    ap.add_argument("--update-all", type=Path, help="Update EBOOT.PBP for every installed Luminous game on a PSP")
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

    if args.update_all:
        gdir = resolve_psp_game_dir(args.update_all)
        for p in PROJECTS:
            st = scan_project(gdir, p)
            if st["installed"]:
                info = fetch_latest_eboot_info(p)
                if info.get("eboot_url"):
                    download_and_install_eboot(st["target"], info["eboot_url"], print)
        return 0

    return launch_gui()


if __name__ == "__main__":
    raise SystemExit(main())
