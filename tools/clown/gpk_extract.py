#!/usr/bin/env python3
"""Pure-Python Black Cyc / AIL archive reader for Gore Screaming Show (MIT License).

Supports:
  - dwq/*.gtb + *.gpk  (PACKTYPE=0 BMP, PACKTYPE=2A BMP+MASK, PACKTYPE=5 JPEG)
  - cdvaw/*.vtb + *.vpk (PACKTYPE=2 Ogg Vorbis voice clips after 108-byte header)
  - wgq/*.wgq           (Ogg Vorbis BGM after 64-byte header)
  - vaw/se/*.vaw        (RIFF WAV SE after 64-byte header)
"""

from __future__ import annotations

import io
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image


@dataclass
class GpkEntry:
    name: str
    offset: int
    size: int


def read_gtb_entries(gtb_path: Path, gpk_size: int) -> List[GpkEntry]:
    data = gtb_path.read_bytes()
    if len(data) < 4:
        return []
    count = struct.unpack_from("<I", data, 0)[0]
    if 4 + count * 8 > len(data):
        return []
    name_offs = struct.unpack_from(f"<{count}I", data, 4)
    data_offs = struct.unpack_from(f"<{count}I", data, 4 + count * 4)
    names_base = 4 + count * 8

    # Sort offsets to compute exact entry sizes.
    order = sorted(range(count), key=lambda i: data_offs[i])
    size_by_idx: Dict[int, int] = {}
    for k, idx in enumerate(order):
        end = data_offs[order[k + 1]] if k + 1 < count else gpk_size
        size_by_idx[idx] = max(0, end - data_offs[idx])

    entries: List[GpkEntry] = []
    for i in range(count):
        p = names_base + name_offs[i]
        nul = data.find(b"\x00", p)
        if nul == -1:
            nul = len(data)
        name = data[p:nul].decode("cp932", errors="replace").strip()
        entries.append(GpkEntry(name=name, offset=data_offs[i], size=size_by_idx[i]))
    return entries


def decode_gpk_image(raw: bytes) -> Optional[Image.Image]:
    """Decode one raw GPK entry (64-byte header + BMP / BMP+MASK / JPEG)."""
    if len(raw) < 68:
        return None
    hdr = raw[:64]
    payload = raw[64:]
    try:
        if b"PACKTYPE=2A" in hdr:
            rgb_sz = struct.unpack_from("<I", hdr, 0x20)[0]
            if rgb_sz <= 0 or rgb_sz >= len(payload):
                return None
            im_rgb = Image.open(io.BytesIO(payload[:rgb_sz])).convert("RGB")
            # Black Cyc PACKTYPE=2A stores sprite BMP rows top-down in BGR byte order.
            ch_r, ch_g, ch_b = im_rgb.split()
            im_rgb = Image.merge("RGB", (ch_b, ch_g, ch_r)).transpose(Image.Transpose.FLIP_TOP_BOTTOM).convert("RGBA")
            mask_raw = payload[rgb_sz:]
            if len(mask_raw) >= 14 and mask_raw[:2] == b"BM":
                try:
                    im_mask = Image.open(io.BytesIO(mask_raw)).convert("L").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                    if im_mask.size == im_rgb.size:
                        im_rgb.putalpha(im_mask)
                        return im_rgb
                except Exception:
                    pass
            # Fallback: border-seeded flood-fill transparency from top-left corner key color.
            w, h = im_rgb.size
            px = im_rgb.load()
            bg = px[0, 0][:3]
            tol = 16
            visited = bytearray(w * h)
            stack: List[Tuple[int, int]] = []
            for x in range(w):
                for y in (0, h - 1):
                    r, g, b = px[x, y][:3]
                    if abs(r - bg[0]) <= tol and abs(g - bg[1]) <= tol and abs(b - bg[2]) <= tol:
                        stack.append((x, y))
                        visited[y * w + x] = 1
            for y in range(1, h - 1):
                for x in (0, w - 1):
                    r, g, b = px[x, y][:3]
                    if abs(r - bg[0]) <= tol and abs(g - bg[1]) <= tol and abs(b - bg[2]) <= tol:
                        stack.append((x, y))
                        visited[y * w + x] = 1
            while stack:
                x, y = stack.pop()
                px[x, y] = (0, 0, 0, 0)
                if x > 0 and not visited[y * w + x - 1]:
                    r, g, b = px[x - 1, y][:3]
                    if abs(r - bg[0]) <= tol and abs(g - bg[1]) <= tol and abs(b - bg[2]) <= tol:
                        visited[y * w + x - 1] = 1
                        stack.append((x - 1, y))
                if x + 1 < w and not visited[y * w + x + 1]:
                    r, g, b = px[x + 1, y][:3]
                    if abs(r - bg[0]) <= tol and abs(g - bg[1]) <= tol and abs(b - bg[2]) <= tol:
                        visited[y * w + x + 1] = 1
                        stack.append((x + 1, y))
                if y > 0 and not visited[(y - 1) * w + x]:
                    r, g, b = px[x, y - 1][:3]
                    if abs(r - bg[0]) <= tol and abs(g - bg[1]) <= tol and abs(b - bg[2]) <= tol:
                        visited[(y - 1) * w + x] = 1
                        stack.append((x, y - 1))
                if y + 1 < h and not visited[(y + 1) * w + x]:
                    r, g, b = px[x, y + 1][:3]
                    if abs(r - bg[0]) <= tol and abs(g - bg[1]) <= tol and abs(b - bg[2]) <= tol:
                        visited[(y + 1) * w + x] = 1
                        stack.append((x, y + 1))
            return im_rgb
        if b"PACKTYPE=5" in hdr or payload[:3] == b"\xff\xd8\xff":
            return Image.open(io.BytesIO(payload)).convert("RGB")
        if payload[:2] == b"BM" or payload[:8] == b"\x89PNG\r\n\x1a\n":
            return Image.open(io.BytesIO(payload)).convert("RGB")
        # Fallback: let Pillow try directly.
        return Image.open(io.BytesIO(payload)).convert("RGB")
    except Exception:
        return None


def read_vtb_entries(vtb_path: Path, vpk_size: int) -> List[GpkEntry]:
    """Parse 12-byte VTB records: 8-byte ASCII stem + u32 offset (0-name sentinel at end)."""
    data = vtb_path.read_bytes()
    entries: List[Tuple[str, int]] = []
    pos = 0
    while pos + 12 <= len(data):
        raw_name = data[pos : pos + 8]
        off = struct.unpack_from("<I", data, pos + 8)[0]
        pos += 12
        name = raw_name.split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip().lower()
        if not name:
            break
        entries.append((name, off))

    out: List[GpkEntry] = []
    for i, (name, off) in enumerate(entries):
        end = entries[i + 1][1] if i + 1 < len(entries) else vpk_size
        if end > off:
            out.append(GpkEntry(name=name, offset=off, size=end - off))
    return out


def extract_vpk_ogg(raw_entry: bytes) -> Optional[bytes]:
    """Strip PACKTYPE=2 108-byte header to get raw Ogg Vorbis bytes."""
    if len(raw_entry) < 112:
        return None
    if raw_entry[108:112] == b"OggS":
        return raw_entry[108:]
    idx = raw_entry.find(b"OggS", 0, 256)
    return raw_entry[idx:] if idx != -1 else None


def extract_wgq_ogg(raw: bytes) -> Optional[bytes]:
    """Strip 64-byte WGQ header to get raw Ogg Vorbis bytes."""
    if len(raw) < 68:
        return None
    if raw[64:68] == b"OggS":
        return raw[64:]
    idx = raw.find(b"OggS", 0, 256)
    return raw[idx:] if idx != -1 else None


def extract_vaw_wav(raw: bytes) -> Optional[bytes]:
    """Strip 64-byte VAW header to get raw RIFF WAV bytes."""
    if len(raw) < 68:
        return None
    if raw[64:68] == b"RIFF":
        return raw[64:]
    idx = raw.find(b"RIFF", 0, 256)
    return raw[idx:] if idx != -1 else None
