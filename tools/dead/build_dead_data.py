#!/usr/bin/env python3
"""Build a complete PSP/PC-ready data/ pack for Dead Days (Luminous Dead).

Pure Python YU-RIS YPF v500 + YSTB v555 converter — zero Mono, zero ffmpeg,
zero copyrighted game assets bundled!
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Tuple

from PIL import Image

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
import pack_pak
import ypf_extract
import ystb_compile

PSP_W, PSP_H = 480, 272


def resize_bg(raw: bytes, dst: Path) -> bool:
    try:
        with Image.open(io.BytesIO(raw)) as im:
            rgb = im.convert("RGB")
            if rgb.size != (PSP_W, PSP_H):
                rgb = rgb.resize((PSP_W, PSP_H), Image.Resampling.LANCZOS)
            rgb.save(dst, format="PNG", optimize=False)
        return True
    except Exception:
        return False


def resize_char(raw: bytes, dst: Path) -> bool:
    try:
        with Image.open(io.BytesIO(raw)) as im:
            rgba = im.convert("RGBA")
            scale = min(PSP_H / max(1, rgba.height), PSP_W / max(1, rgba.width))
            tw = max(1, round(rgba.width * scale))
            th = max(1, round(rgba.height * scale))
            if (tw, th) != rgba.size:
                rgba = rgba.resize((tw, th), Image.Resampling.LANCZOS)
            rgba.save(dst, format="PNG", optimize=False)
        return True
    except Exception:
        return False


def build_images(cg_path: Path, out_bg: Path, out_char: Path, workers: int) -> Tuple[set[str], set[str]]:
    arc = ypf_extract.YpfArchive(cg_path)
    out_bg.mkdir(parents=True, exist_ok=True)
    out_char.mkdir(parents=True, exist_ok=True)

    bg_jobs: List[Tuple[ypf_extract.YpfEntry, Path]] = []
    ch_jobs: List[Tuple[ypf_extract.YpfEntry, Path]] = []
    known_bgs: set[str] = set()
    known_chars: set[str] = set()

    for ent in arc.entries:
        norm = ent.name.replace("\\", "/").lower()
        if not norm.endswith(".png") or "thumb" in norm:
            continue
        stem = Path(norm).stem.lower()
        if norm.startswith(("cg/bg/", "cg/ev/", "cg/tip/")):
            if norm.startswith("cg/tip/xxx"):
                continue
            known_bgs.add(stem)
            dst = out_bg / f"{stem}.png"
            if not dst.exists():
                bg_jobs.append((ent, dst))
        elif norm.startswith("cg/stand/"):
            known_chars.add(stem)
            dst = out_char / f"{stem}.png"
            if not dst.exists():
                ch_jobs.append((ent, dst))

    print(f"Converting {len(bg_jobs)} BGs/CGs and {len(ch_jobs)} sprites ({workers} threads)...")
    with arc.open_stream() as fh:
        def _run_batch(jobs, fn):
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = []
                for ent, dst in jobs:
                    raw = arc.read_entry(ent, fh)
                    futs.append(ex.submit(fn, raw, dst))
                for f in futs:
                    f.result()

        _run_batch(bg_jobs, resize_bg)
        _run_batch(ch_jobs, resize_char)

    return known_bgs, known_chars


def build_audio(ypf_path: Path, out_dir: Path) -> set[str]:
    arc = ypf_extract.YpfArchive(ypf_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    known: set[str] = set()
    with arc.open_stream() as fh:
        for ent in arc.entries:
            norm = ent.name.replace("\\", "/").lower()
            if not norm.endswith(".ogg"):
                continue
            stem = Path(norm).stem.lower()
            known.add(stem)
            dst = out_dir / f"{stem}.ogg"
            if not dst.exists():
                dst.write_bytes(arc.read_entry(ent, fh))
    return known


def build_voices(vo_paths: List[Path], out_pak: Path, tmp_dir: Path) -> set[str]:
    known: set[str] = set()
    vdir = tmp_dir / "voices"
    vdir.mkdir(parents=True, exist_ok=True)
    for vp in vo_paths:
        if not vp.is_file():
            continue
        arc = ypf_extract.YpfArchive(vp)
        with arc.open_stream() as fh:
            for ent in arc.entries:
                norm = ent.name.replace("\\", "/").lower()
                if not norm.endswith(".ogg"):
                    continue
                stem = Path(norm).stem.lower()
                known.add(stem)
                if not out_pak.exists():
                    (vdir / f"{stem}.ogg").write_bytes(arc.read_entry(ent, fh))
    if not out_pak.exists() and any(vdir.iterdir()):
        pack_pak.pack_dir_to_pak(vdir, out_pak)
        shutil.rmtree(vdir, ignore_errors=True)
    return known


def build_scripts(
    bn_path: Path,
    out_scripts: Path,
    known_bgs: set[str],
    known_chars: set[str],
    known_bgm: set[str],
    known_se: set[str],
    known_voices: set[str],
) -> dict:
    arc = ypf_extract.YpfArchive(bn_path)
    out_scripts.mkdir(parents=True, exist_ok=True)
    story_entries = sorted(
        (
            e
            for e in arc.entries
            if e.name.lower().endswith(".ybn")
            and Path(e.name.replace("\\", "/")).stem.lower().startswith("yst")
        ),
        key=lambda e: Path(e.name.replace("\\", "/")).stem.lower(),
    )

    with arc.open_stream() as fh:
        label_map = {}
        for ent in arc.entries:
            if Path(ent.name.replace("\\", "/")).name.lower() == "ysl.ybn":
                label_map = ystb_compile.parse_yslb(arc.read_entry(ent, fh))
                break
        raw_items = []
        for ent in story_entries:
            stem = Path(ent.name.replace("\\", "/")).stem.lower()
            raw = arc.read_entry(ent, fh)
            res = ystb_compile.compile_ystb(
                raw, known_bgs, known_chars, known_bgm, known_se, known_voices, None
            )
            if res is not None:
                raw_items.append((stem, raw, res[2]))

    valid_scenarios = {stem for stem, _, _ in raw_items}
    totals = {"scenarios": len(raw_items), "lines": 0, "voices": 0, "bgs": 0, "chars": 0, "bgm": 0, "se": 0, "choices": 0, "fx": 0}
    order: List[str] = []
    for idx, (stem, raw, _st0) in enumerate(raw_items):
        nxt = raw_items[idx + 1][0] if idx + 1 < len(raw_items) else None
        ops, st, stats = ystb_compile.compile_ystb(
            raw, known_bgs, known_chars, known_bgm, known_se, known_voices, nxt,
            cur_stem=stem, label_map=label_map, valid_scenarios=valid_scenarios,
        )  # type: ignore[misc]
        (out_scripts / f"{stem}.lrvn").write_bytes(ystb_compile.encode_lrvn(ops, st))
        order.append(stem)
        for k in ("lines", "voices", "bgs", "chars", "bgm", "se", "choices", "fx"):
            totals[k] += stats.get(k, 0)

    (out_scripts / "order.txt").write_text("\n".join(order) + "\n", encoding="utf-8")
    return totals


def main() -> int:
    ap = argparse.ArgumentParser(description="Build Dead Days PSP/PC data pack (HDD-friendly).")
    ap.add_argument("--game-dir", type=Path, required=True, help="Path containing pac/ folder")
    ap.add_argument("--work", type=Path, required=True, help="Output work dir (creates psp_data/)")
    ap.add_argument("--no-voices", action="store_true")
    ap.add_argument("--workers", type=int, default=max(2, os.cpu_count() or 4))
    args = ap.parse_args()

    pac = args.game_dir / "pac" if (args.game_dir / "pac").is_dir() else args.game_dir
    out = args.work / "psp_data"
    tmp = args.work / "_tmp_dd"
    out.mkdir(parents=True, exist_ok=True)
    tmp.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    print("1/4 Converting audio (sn.ypf BGM & se.ypf SE)...")
    known_bgm = build_audio(pac / "sn.ypf", out / "bgm")
    known_se = build_audio(pac / "se.ypf", out / "se")
    print(f"    BGM={len(known_bgm)}, SE={len(known_se)} ({time.time()-t0:.1f}s)")

    print("2/4 Packing voices (vo.ypf + vof.ypf -> voice.pak)...")
    known_voices: set[str] = set()
    if not args.no_voices:
        known_voices = build_voices([pac / "vo.ypf", pac / "vof.ypf"], out / "voice.pak", tmp)
    print(f"    Voices={len(known_voices)} ({time.time()-t0:.1f}s)")

    print("3/4 Converting cg.ypf (BGs, CGs & sprites)...")
    known_bgs, known_chars = build_images(pac / "cg.ypf", out / "bg", out / "char", args.workers)
    print(f"    BGs/CGs={len(known_bgs)}, Sprites={len(known_chars)} ({time.time()-t0:.1f}s)")

    print("4/4 Compiling bn.ypf YSTB v555 scripts...")
    totals = build_scripts(
        pac / "bn.ypf", out / "scripts", known_bgs, known_chars, known_bgm, known_se, known_voices
    )
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"DONE in {time.time()-t0:.1f}s -> {out}")
    print(totals)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
