#!/usr/bin/env python3
"""Pure-Python YU-RIS YPF v474 (0x01DA) archive reader (MIT License).

Reads unencrypted YPF archives used by Euphoria (bn.ypf, sn.ypf, se.ypf, cg.ypf, vo.ypf).
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import Dict, List, NamedTuple

# Symmetric filename-length swap table for YPF v474 (0x01DA).
SWAP_V474: Dict[int, int] = {
    0x06: 0x35, 0x35: 0x06,
    0x09: 0x0B, 0x0B: 0x09,
    0x0C: 0x10, 0x10: 0x0C,
    0x0D: 0x13, 0x13: 0x0D,
    0x11: 0x19, 0x19: 0x11,
    0x15: 0x1B, 0x1B: 0x15,
    0x1C: 0x1E, 0x1E: 0x1C,
    0x20: 0x23, 0x23: 0x20,
    0x26: 0x29, 0x29: 0x26,
    0x2C: 0x2F, 0x2F: 0x2C,
    0x2E: 0x32, 0x32: 0x2E,
}


class YpfEntry(NamedTuple):
    name: str
    ftype: int
    comp: int
    usize: int
    csize: int
    offset: int


class YpfArchive:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.entries: List[YpfEntry] = []
        self.by_name: Dict[str, YpfEntry] = {}
        self.by_stem: Dict[str, YpfEntry] = {}
        with self.path.open("rb") as f:
            hdr = f.read(32)
            if len(hdr) < 32 or hdr[:4] != b"YPF\x00":
                raise ValueError(f"Not a YPF archive: {self.path}")
            self.version, count, tbl_len = struct.unpack_from("<III", hdr, 4)
            tbl = f.read(tbl_len - 32)
        pos = 0
        for _ in range(count):
            raw_len = tbl[pos + 4] ^ 0xFF
            nlen = SWAP_V474.get(raw_len, raw_len)
            name = bytes(c ^ 0xFF for c in tbl[pos + 5 : pos + 5 + nlen]).decode("cp932", "replace")
            ft, cp, us, cs, off, _dc = struct.unpack_from("<BBIIII", tbl, pos + 5 + nlen)
            ent = YpfEntry(name, ft, cp, us, cs, off)
            self.entries.append(ent)
            norm = name.replace("\\", "/").lower()
            self.by_name[norm] = ent
            self.by_stem[Path(norm).stem.lower()] = ent
            pos += 5 + nlen + 18

    def read_entry(self, ent: YpfEntry, fh=None) -> bytes:
        if fh is not None:
            fh.seek(ent.offset)
            raw = fh.read(ent.csize)
        else:
            with self.path.open("rb") as f:
                f.seek(ent.offset)
                raw = f.read(ent.csize)
        if ent.comp == 1:
            return zlib.decompress(raw)
        return raw

    def open_stream(self):
        return self.path.open("rb")
