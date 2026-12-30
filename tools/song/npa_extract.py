#!/usr/bin/env python3
"""Pure-Python extractor for unencrypted Nitroplus NPA v1 archives (MIT License).

Format layout matches NpaOpener in morkt/GARbro (MIT):
  0..3   "NPA\\x01"
  7..10  key1 (int32 LE)
  11..14 key2 (int32 LE)
  15     compressed flag (bool)
  16     encrypted flag (bool)
  17..20 total_count (int32 LE)
  21..24 folder_count (int32 LE)
  25..28 file_count (int32 LE)
  37..40 dir_size (uint32 LE)
  41..   index entries, followed by raw file payloads at (41 + dir_size + offset)
"""

from __future__ import annotations

import argparse
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List


@dataclass
class NpaEntry:
    name: str
    offset: int
    size: int
    unpacked_size: int
    compressed: bool


def _decrypt_name_byte(idx: int, curfile: int, arc_key: int) -> int:
    k = 0xFC * idx
    for shift in (24, 16, 8, 0):
        k -= (arc_key >> shift) & 0xFF
    for shift in (24, 16, 8, 0):
        k -= (curfile >> shift) & 0xFF
    return k & 0xFF


def open_npa(path: Path) -> List[NpaEntry]:
    with path.open("rb") as f:
        hdr = f.read(41)
        if len(hdr) < 41 or hdr[:4] != b"NPA\x01":
            raise ValueError(f"{path}: not an NPA\\x01 archive")
        key1, key2 = struct.unpack_from("<ii", hdr, 7)
        compressed = hdr[15] != 0
        encrypted = hdr[16] != 0
        if encrypted:
            raise ValueError(f"{path}: encrypted NPA archives are not supported")
        total_count = struct.unpack_from("<i", hdr, 17)[0]
        dir_size = struct.unpack_from("<I", hdr, 37)[0]
        idx_buf = f.read(dir_size)

    arc_key = (key1 * key2) & 0xFFFFFFFF
    cur = 0
    entries: List[NpaEntry] = []
    for i in range(total_count):
        ns = struct.unpack_from("<i", idx_buf, cur)[0]
        raw = bytearray(idx_buf[cur + 4 : cur + 4 + ns])
        ftype = idx_buf[cur + 4 + ns]
        if ftype != 1:
            for x in range(ns):
                raw[x] = (raw[x] + _decrypt_name_byte(x, i, arc_key)) & 0xFF
            _fid, off, sz, unp = struct.unpack_from("<iIII", idx_buf, cur + 5 + ns)
            name = raw.decode("cp932", errors="replace").replace("\\", "/")
            ext = Path(name).suffix.lower()
            is_img = ext in (".jpg", ".jpeg", ".png", ".bmp", ".tga")
            entries.append(
                NpaEntry(
                    name=name,
                    offset=41 + dir_size + off,
                    size=sz,
                    unpacked_size=unp,
                    compressed=compressed and not is_img,
                )
            )
        cur += 4 + ns + 17
    return entries


def read_entry_bytes(path: Path, entry: NpaEntry) -> bytes:
    with path.open("rb") as f:
        f.seek(entry.offset)
        raw = f.read(entry.size)
    if entry.compressed:
        return zlib.decompress(raw)
    return raw


def read_all(path: Path) -> Dict[str, bytes]:
    entries = open_npa(path)
    out: Dict[str, bytes] = {}
    with path.open("rb") as f:
        for e in entries:
            f.seek(e.offset)
            raw = f.read(e.size)
            out[e.name] = zlib.decompress(raw) if e.compressed else raw
    return out


def extract_all(npa_path: Path, out_dir: Path) -> int:
    entries = open_npa(npa_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    with npa_path.open("rb") as f:
        for e in entries:
            dst = out_dir / e.name.lstrip("/")
            dst.parent.mkdir(parents=True, exist_ok=True)
            f.seek(e.offset)
            raw = f.read(e.size)
            dst.write_bytes(zlib.decompress(raw) if e.compressed else raw)
    return len(entries)


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract unencrypted Nitroplus NPA v1 archives.")
    ap.add_argument("npa", type=Path)
    ap.add_argument("out_dir", type=Path)
    args = ap.parse_args()
    n = extract_all(args.npa, args.out_dir)
    print(f"Extracted {n} files from {args.npa.name} -> {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
