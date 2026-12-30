#!/usr/bin/env python3
"""Build a complete PSP/PC-ready data/ pack for Gore Screaming Show (Luminous Clown).

Pure Python Black Cyc GPK/GTB + VPK/VTB + WGQ + SPT converter — zero Mono,
zero copyrighted game assets bundled!
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Set, Tuple

from PIL import Image

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
import gpk_extract
import pack_pak
import spt_compile

PSP_W, PSP_H = 480, 272

STORY_ORDER = [
    "op1", "01", "02", "03", "04", "05", "06", "07", "08", "082",
    "akane", "aoi", "kiika", "yamiko", "yuka", "yuka2",
]


def _save_bg(raw: bytes, dst: Path) -> bool:
    im = gpk_extract.decode_gpk_image(raw)
    if im is None:
        return False
    rgb = im.convert("RGB")
    w, h = rgb.size
    if w <= 0 or h <= 0:
        return False
    # Standard 4:3 BGs/CGs (800x600) -> 368x272 (16px GU stride aligned, halves pow2 VRAM vs 480x272).
    # Non-4:3 panning/tall/wide BGs/CGs -> preserve exact aspect ratio within PSP GU 512x512 limit.
    aspect = w / float(h)
    if abs(aspect - (4.0 / 3.0)) < 0.05:
        target = (368, 272)
    else:
        scale = min(512.0 / w, 512.0 / h, 1.0)
        nw = max(16, round(w * scale))
        nh = max(16, round(h * scale))
        target = (min(512, nw), min(512, nh))
    if rgb.size != target:
        rgb = rgb.resize(target, Image.Resampling.LANCZOS)
    rgb.save(dst, format="PNG", optimize=False)
    return True


def _save_char(raw: bytes, dst: Path) -> bool:
    im = gpk_extract.decode_gpk_image(raw)
    if im is None:
        return False
    rgba = im.convert("RGBA")
    bbox = rgba.getbbox()
    # Wide caption/title overlays (e.g. taopmes01..13: 800x89) fit inside the 362px 4:3 stage.
    if rgba.width >= 600 and rgba.height <= 140:
        scale = 362.0 / rgba.width
        nw = max(1, round(rgba.width * scale))
        nh = max(1, round(rgba.height * scale))
        if (nw, nh) != rgba.size:
            rgba = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
        rgba.save(dst, format="PNG", optimize=False)
        return True
    if bbox:
        rgba = rgba.crop((bbox[0], 0, bbox[2], rgba.height))
    scale = min(PSP_H / rgba.height, PSP_W / rgba.width)
    nw = max(1, round(rgba.width * scale))
    nh = max(1, round(rgba.height * scale))
    if (nw, nh) != rgba.size:
        rgba = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
    rgba.save(dst, format="PNG", optimize=False)
    return True


def build_images(dwq_dir: Path, out_bg: Path, out_char: Path, workers: int) -> Tuple[Set[str], Set[str], Dict[str, str]]:
    out_bg.mkdir(parents=True, exist_ok=True)
    out_char.mkdir(parents=True, exist_ok=True)
    known_bgs: Set[str] = set()
    known_cgs: Set[str] = set()
    char_map: Dict[str, str] = {}

    for pack_name, is_cg in (("bg0", False), ("ev0", True)):
        gpk = dwq_dir / f"{pack_name}.gpk"
        gtb = dwq_dir / f"{pack_name}.gtb"
        if not gpk.is_file() or not gtb.is_file():
            continue
        entries = gpk_extract.read_gtb_entries(gtb, gpk.stat().st_size)
        jobs = []
        with open(gpk, "rb") as fh:
            for e in entries:
                stem = spt_compile.ascii_stem(e.name, is_char=False)
                if not stem:
                    continue
                if is_cg:
                    known_cgs.add(stem)
                else:
                    known_bgs.add(stem)
                dst = out_bg / f"{stem}.png"
                if dst.exists():
                    continue
                fh.seek(e.offset)
                jobs.append((fh.read(e.size), dst))
        print(f"Converting {len(jobs)} images from {pack_name}.gpk ({workers} threads)...")
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(lambda j: _save_bg(j[0], j[1]), jobs))

    ta_gpk = dwq_dir / "ta0.gpk"
    ta_gtb = dwq_dir / "ta0.gtb"
    if ta_gpk.is_file() and ta_gtb.is_file():
        entries = gpk_extract.read_gtb_entries(ta_gtb, ta_gpk.stat().st_size)
        jobs = []
        with open(ta_gpk, "rb") as fh:
            for e in entries:
                astem = spt_compile.ascii_stem(e.name, is_char=True)
                if not astem:
                    continue
                char_map[e.name.lower()] = astem
                dst = out_char / f"{astem}.png"
                if dst.exists():
                    continue
                fh.seek(e.offset)
                jobs.append((fh.read(e.size), dst))
        print(f"Converting {len(jobs)} RGBA sprites from ta0.gpk ({workers} threads)...")
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(lambda j: _save_char(j[0], j[1]), jobs))

    return known_bgs, known_cgs, char_map


def build_bgm(wgq_dir: Path, out_bgm: Path) -> Set[str]:
    out_bgm.mkdir(parents=True, exist_ok=True)
    known: Set[str] = set()
    if not wgq_dir.is_dir():
        return known
    for p in sorted(wgq_dir.glob("*.wgq")):
        stem = p.stem.lower()
        known.add(stem)
        dst = out_bgm / f"{stem}.ogg"
        if dst.exists():
            continue
        ogg = gpk_extract.extract_wgq_ogg(p.read_bytes())
        if ogg:
            dst.write_bytes(ogg)
    return known


def build_se(se_dir: Path, out_se: Path, tmp_dir: Path, workers: int = 8) -> Set[str]:
    out_se.mkdir(parents=True, exist_ok=True)
    known: Set[str] = set()
    if not se_dir.is_dir():
        return known
    ffmpeg = shutil.which("ffmpeg")
    wdir = tmp_dir / "se_wav"
    wdir.mkdir(parents=True, exist_ok=True)
    jobs: List[Tuple[Path, Path]] = []
    for p in sorted(se_dir.glob("*.vaw")):
        stem = p.stem.lower()
        known.add(stem)
        dst = out_se / f"{stem}.ogg"
        if dst.exists():
            continue
        wav = gpk_extract.extract_vaw_wav(p.read_bytes())
        if not wav or not ffmpeg:
            continue
        src_wav = wdir / f"{stem}.wav"
        src_wav.write_bytes(wav)
        jobs.append((src_wav, dst))
    if jobs and ffmpeg:
        def _conv_se(pair: Tuple[Path, Path]) -> None:
            src_wav, dst = pair
            subprocess.run(
                [ffmpeg, "-y", "-v", "error", "-i", str(src_wav), "-c:a", "libvorbis", "-q:a", "3", str(dst)],
                check=False,
            )

        print(f"Converting {len(jobs)} SE clips ({workers} threads)...")
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            list(ex.map(_conv_se, jobs))
    shutil.rmtree(wdir, ignore_errors=True)
    return known


def build_voices(cdvaw_dir: Path, out_pak: Path, tmp_dir: Path) -> Set[str]:
    known: Set[str] = set()
    if not cdvaw_dir.is_dir():
        return known
    vdir = tmp_dir / "voices"
    vdir.mkdir(parents=True, exist_ok=True)
    need_pack = not out_pak.exists()
    for vtb in sorted(cdvaw_dir.glob("*.vtb")):
        vpk = vtb.with_suffix(".vpk")
        if not vpk.is_file():
            continue
        entries = gpk_extract.read_vtb_entries(vtb, vpk.stat().st_size)
        with open(vpk, "rb") as fh:
            for e in entries:
                known.add(e.name)
                if need_pack:
                    fh.seek(e.offset)
                    ogg = gpk_extract.extract_vpk_ogg(fh.read(e.size))
                    if ogg:
                        (vdir / f"{e.name}.ogg").write_bytes(ogg)
    if need_pack:
        pack_pak.pack_dir_to_pak(vdir, out_pak)
        shutil.rmtree(vdir, ignore_errors=True)
    return known


def _read_xtx_ids(path: Path) -> List[str]:
    if not path.is_file():
        return []
    out: List[str] = []
    for line in path.read_bytes().decode("cp932", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        out.append(line.split(",")[0].strip().lower())
    return out


def _emit_082_route_dispatch(ops: List[Tuple[int, List[int]]], st: spt_compile.StrTab) -> None:
    """Append sys.spt's Day 8 -> Akane/Aoi/Kiika route dispatch using live var[0x149]."""
    branches = [
        ("rpn:v149,v12c,==", "cl_akane"),
        ("rpn:v149,v12d,==", "cl_aoi"),
        ("rpn:v149,v12e,==", "cl_kiika"),
    ]
    for cond, tgt in branches:
        if_idx = len(ops)
        ops.append((spt_compile.OP_IF, [st.intern(cond), st.intern("0")]))
        ops.append((spt_compile.OP_CHANGE, [st.intern(tgt)]))
        ops[if_idx] = (spt_compile.OP_IF, [st.intern(cond), st.intern(str(len(ops)))])
    ops.append((spt_compile.OP_CHANGE, [st.intern("cl_akane")]))


def build_scripts(
    spt_dir: Path,
    out_scripts: Path,
    known_bgs: Set[str],
    known_cgs: Set[str],
    char_map: Dict[str, str],
    known_bgm: Set[str],
    known_se: Set[str],
    known_voices: Set[str],
) -> Dict[str, int]:
    out_scripts.mkdir(parents=True, exist_ok=True)
    bgm_list = _read_xtx_ids(spt_dir / "bgmlist.xtx")
    se_list = _read_xtx_ids(spt_dir / "selist.xtx")
    sys_path = spt_dir / "sys.spt"
    sys_init_vars = spt_compile.extract_sys_init_vars(sys_path.read_bytes()) if sys_path.is_file() else []
    available = [s for s in STORY_ORDER if (spt_dir / f"{s}.spt").is_file()]
    route_endings = {"akane", "aoi", "kiika", "yamiko", "yuka", "yuka2"}
    totals = {
        "scenarios": 0, "lines": 0, "voices": 0, "bgs": 0, "cgs": 0,
        "chars": 0, "bgm": 0, "se": 0, "choices": 0,
    }
    order: List[str] = []
    for i, sid in enumerate(available):
        if sid in route_endings or sid == "082":
            nxt = None
        else:
            nxt = f"cl_{available[i + 1]}" if i + 1 < len(available) else None
        raw = (spt_dir / f"{sid}.spt").read_bytes()
        iv = sys_init_vars if sid in ("op1", "01") else None
        res = spt_compile.compile_spt(
            raw, known_bgs, known_cgs, char_map, known_bgm, known_se, known_voices, nxt,
            bgm_list=bgm_list, se_list=se_list, init_vars=iv,
        )
        if res is None:
            continue
        ops, st, stats = res
        if sid == "082":
            _emit_082_route_dispatch(ops, st)
        out_name = f"cl_{sid}"
        (out_scripts / f"{out_name}.lrvn").write_bytes(spt_compile.encode_lrvn(ops, st))
        order.append(out_name)
        totals["scenarios"] += 1
        for k in ("lines", "voices", "bgs", "cgs", "chars", "bgm", "se", "choices"):
            totals[k] += stats.get(k, 0)
    (out_scripts / "order.txt").write_text("\n".join(order) + "\n", encoding="utf-8")
    return totals


def build_bgm_titles(xtx_path: Path, dst_path: Path, known_bgm: Set[str]) -> int:
    """Map Gore Screaming Show nya/listenbgmlist.xtx OST titles onto bgm/titles.txt."""
    if not xtx_path.is_file() or not known_bgm:
        return 0
    raw = xtx_path.read_bytes().decode("cp932", errors="replace")
    pairs: List[Tuple[str, str]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or "," not in line:
            continue
        parts = line.split(",")
        title = " ".join(parts[0].replace("\u3000", " ").split()).strip()
        key = parts[1].strip().lower()
        if not title or not key:
            continue
        prefix = key.replace("gsstxt", "gss")
        pairs.append((prefix, title))

    mapped: Dict[str, str] = {}
    for stem in sorted(known_bgm):
        for prefix, title in pairs:
            if stem == prefix or stem.startswith(prefix + "_") or (
                stem.startswith(prefix) and len(stem) > len(prefix) and stem[len(prefix)].isalpha()
            ):
                mapped[stem] = title
                break
    if not mapped:
        return 0
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_text("".join(f"{k}\t{v}\n" for k, v in sorted(mapped.items())), encoding="utf-8")
    return len(mapped)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build Gore Screaming Show data pack for Luminous Clown.")
    ap.add_argument("--game-dir", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--skip-voices", action="store_true")
    args = ap.parse_args()

    t0 = time.time()
    g = args.game_dir
    out = args.work / "psp_data"
    tmp = args.work / "_tmp_clown"
    out.mkdir(parents=True, exist_ok=True)
    tmp.mkdir(parents=True, exist_ok=True)

    print("[1/5] Extracting BG/CG/Sprite archives (dwq/)...")
    known_bgs, known_cgs, char_map = build_images(g / "dwq", out / "bg", out / "char", args.workers)
    print(f"      BGs={len(known_bgs)}, CGs={len(known_cgs)}, Sprites={len(char_map)}")

    print("[2/5] Extracting BGM (wgq/*.wgq -> bgm/*.ogg)...")
    known_bgm = build_bgm(g / "wgq", out / "bgm")
    n_titles = build_bgm_titles(g / "nya" / "listenbgmlist.xtx", out / "bgm" / "titles.txt", known_bgm)
    print(f"      BGM={len(known_bgm)}, OST titles mapped={n_titles}")

    print("[3/5] Converting SE (vaw/se/*.vaw -> se/*.ogg)...")
    known_se = build_se(g / "vaw" / "se", out / "se", tmp, args.workers)
    print(f"      SE={len(known_se)}")

    if not args.skip_voices:
        print("[4/5] Packing voices (cdvaw/*.vpk -> voice.pak)...")
        known_voices = build_voices(g / "cdvaw", out / "voice.pak", tmp)
        print(f"      Voices={len(known_voices)}")
    else:
        known_voices = set()
        print("[4/5] Skipping voices.")

    print("[5/5] Compiling SPT scripts (spt/*.spt -> scripts/*.lrvn)...")
    totals = build_scripts(g / "spt", out / "scripts", known_bgs, known_cgs, char_map, known_bgm, known_se, known_voices)
    print(f"      {totals}")

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"DONE in {time.time() - t0:.1f}s -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
