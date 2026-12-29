#!/usr/bin/env python3
"""Pure-Python YU-RIS YSTB v555 -> LRVN v1 compiler for Dead Days (MIT License)."""

from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Dict, List, Optional, Tuple

OP_TEXT = 1
OP_HITRET = 2
OP_CG = 3
OP_CHAR = 4
OP_CLEAR_CHAR = 5
OP_BGM = 7
OP_STOP_BGM = 8
OP_SE = 9
OP_BLACKOUT = 11
OP_CHANGE = 12
OP_FLASH = 22

# Repeating 4-byte XOR key verified from 0x00 padding alignment in Dead Days YSTB v555.
YSTB_KEY = bytes([0x51, 0x24, 0x1E, 0x25])

SPEAKER_RE = re.compile(r'^([A-Za-z][A-Za-z0-9 .\'\-]{0,24}):\s*(.+)$')


class StrTab:
    def __init__(self) -> None:
        self.items: List[str] = []
        self.idx: Dict[str, int] = {}

    def intern(self, s: str) -> int:
        if s not in self.idx:
            self.idx[s] = len(self.items)
            self.items.append(s)
        return self.idx[s]


def encode_lrvn(ops: List[Tuple[int, List[int]]], st: StrTab) -> bytes:
    st_bytes = bytearray(struct.pack("<I", len(st.items)))
    for s in st.items:
        b = s.encode("utf-8", errors="replace")[:65535]
        st_bytes += struct.pack("<H", len(b)) + b
    out = bytearray(struct.pack("<4sIII", b"LRVN", 1, len(ops), len(st_bytes)))
    for op, args in ops:
        out += struct.pack("<BBH", op, len(args), 0)
        for a in args:
            out += struct.pack("<I", a)
    out += st_bytes
    return bytes(out)


def clean_str(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        s = s[1:-1]
    s = (
        s.replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u2026", "...")
        .replace("\u2014", "--")
        .replace("==", "--")
        .replace("\u2013", "-")
        .replace("\u00a0", " ")
        .replace("\u3000", " ")
        .replace("\u300c", '"')
        .replace("\u300d", '"')
        .replace("\r", " ")
        .replace("\n", " ")
    )
    return re.sub(r"\s{2,}", " ", s).strip()


def _decode_arg_val(v: bytes) -> Tuple[Optional[str], Optional[int]]:
    if not v:
        return None, None
    tag = v[:1]
    if tag == b"M" and len(v) >= 4:
        return clean_str(v[3:].decode("cp932", errors="replace")), None
    if tag == b"B" and len(v) >= 4:
        return None, v[3]
    if tag == b"W" and len(v) >= 5:
        return None, struct.unpack_from("<H", v, 3)[0]
    if tag == b"I" and len(v) >= 7:
        return None, struct.unpack_from("<i", v, 3)[0]
    return None, None


def compile_ystb(
    raw: bytes,
    known_bgs: set[str],
    known_chars: set[str],
    known_bgm: set[str],
    known_se: set[str],
    known_voices: set[str],
    next_scenario: Optional[str] = None,
) -> Optional[Tuple[List[Tuple[int, List[int]]], StrTab, dict]]:
    if len(raw) < 32 or raw[:4] != b"YSTB":
        return None
    _magic, _yver, inst, sz_cmd, sz_arg, sz_res, _sz_line = struct.unpack_from("<4sIIIIII", raw, 0)
    if 32 + sz_cmd + sz_arg + sz_res > len(raw):
        return None

    def dec(buf: bytes) -> bytes:
        return bytes(b ^ YSTB_KEY[i & 3] for i, b in enumerate(buf))

    cmd = dec(raw[32 : 32 + sz_cmd])
    arg = dec(raw[32 + sz_cmd : 32 + sz_cmd + sz_arg])
    res = dec(raw[32 + sz_cmd + sz_arg : 32 + sz_cmd + sz_arg + sz_res])

    st = StrTab()
    ops: List[Tuple[int, List[int]]] = []
    stats = {"lines": 0, "voices": 0, "bgs": 0, "chars": 0, "bgm": 0, "se": 0}
    pending_voice = ""
    hitret_id = 1
    last_scene_label = ""
    apos = 0

    def emit(op: int, *args: str) -> None:
        ops.append((op, [st.intern(str(a)) for a in args]))

    for i in range(inst):
        op, nargs = cmd[i * 4], cmd[i * 4 + 1]
        vals: List[Tuple[Optional[str], Optional[int]]] = []
        for _ in range(nargs):
            if apos + 12 > len(arg):
                break
            _aid, _at, al, ao = struct.unpack_from("<HHII", arg, apos)
            apos += 12
            v = res[ao : ao + al] if ao + al <= len(res) else b""
            vals.append(_decode_arg_val(v))

        # YSTB v555 macro call (op=43).
        if op == 43 and vals and vals[0][0]:
            macro = vals[0][0]
            if macro in ("MAC.BG", "MAC.EV") and len(vals) >= 2 and vals[1][0] is not None:
                img = Path(vals[1][0].replace("\\", "/")).stem.lower()
                if img in ("black", ""):
                    emit(OP_CLEAR_CHAR, "")
                    emit(OP_BLACKOUT, "450")
                elif img == "white":
                    emit(OP_FLASH, "white", "320")
                elif img in known_bgs:
                    if macro == "MAC.EV":
                        emit(OP_CLEAR_CHAR, "")
                    emit(OP_CG, img)
                    stats["bgs"] += 1
            elif macro == "es.SP.CG.SET" and len(vals) >= 3 and vals[2][0]:
                stem = Path(vals[2][0].replace("\\", "/")).stem.lower()
                if stem in known_bgs:
                    emit(OP_CLEAR_CHAR, "")
                    emit(OP_CG, stem)
                    stats["bgs"] += 1
                elif stem in known_chars:
                    emit(OP_CHAR, stem, "0", "0", "1")
                    stats["chars"] += 1
            elif macro == "es.SP.ST.SET" and len(vals) >= 3:
                ch = Path((vals[2][0] or "").replace("\\", "/")).stem.lower()
                if not ch:
                    emit(OP_CLEAR_CHAR, "")
                elif ch in known_chars:
                    emit(OP_CHAR, ch, "0", "0", "1")
                    stats["chars"] += 1
            elif macro == "es.SND" and len(vals) >= 3:
                chan = vals[1][1]
                snd = (vals[2][0] or "").lower()
                if chan in (1, 31):
                    if not snd:
                        emit(OP_STOP_BGM, "500")
                    elif snd in known_bgm:
                        emit(OP_BGM, snd, "400")
                        stats["bgm"] += 1
                elif chan in (11, 41, 42, 43, 44) and snd in known_se:
                    emit(OP_SE, snd, "0")
                    stats["se"] += 1
                elif chan == 21 and snd in known_voices:
                    pending_voice = snd
            elif macro == "MAC.FLASH":
                emit(OP_FLASH, "white", "220")
            elif macro == "MAC.FOUT":
                emit(OP_CLEAR_CHAR, "")
                emit(OP_BLACKOUT, "450")
            elif macro == "es.MakeLog" and len(vals) >= 2 and vals[1][0]:
                m = re.search(r"GO\(([^)]+)\)", vals[1][0])
                if m:
                    last_scene_label = m.group(1)

        # YSTB v555 dialogue text (op=112).
        elif op == 112 and vals and vals[0][0]:
            text = vals[0][0]
            if not text:
                continue
            speaker = ""
            line = text
            ms = SPEAKER_RE.match(text)
            if ms:
                speaker = ms.group(1).strip()
                line = ms.group(2).strip()
            emit(OP_TEXT, speaker, pending_voice, line)
            emit(OP_HITRET, str(hitret_id))
            hitret_id += 1
            stats["lines"] += 1
            if pending_voice:
                stats["voices"] += 1
                pending_voice = ""

    if stats["lines"] == 0:
        return None

    if next_scenario:
        emit(OP_CHANGE, next_scenario)

    stats["scene_label"] = last_scene_label
    return ops, st, stats
