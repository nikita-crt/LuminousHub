#!/usr/bin/env python3
"""Compile Saya no Uta Nitroplus NSS scripts into compact LRVN v1 bytecode (MIT License).

Handles all 57 story scripts (sy00_00..sy20_02ending_koji), BG/CG/BG_SHADE4/BG_COLOR,
StL/StC/StR character sprites, BGM_VOL/BGM_LOOP, SE_PLAY (SFX & ambient loop), VC_PLAY,
FLASH_N, <voice> tags, both story choices (sy10_00, sy17_00), and $badend branching
so all 3 endings (White End, Ryoko/Bad End, Koji/Bloom End) are playable.
"""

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
OP_UPDATE = 6
OP_BGM = 7
OP_STOP_BGM = 8
OP_SE = 9
OP_STOP_SE = 10
OP_BLACKOUT = 11
OP_CHANGE = 12
OP_WAIT = 13
OP_HIDE = 15
OP_ADD_SELECT = 16
OP_START_SELECT = 17
OP_ON_FLAG = 18
OP_IF = 20
OP_JUMP = 21
OP_FLASH = 22
OP_ENV_SE = 23
OP_STOP_ENV_SE = 24
OP_CAMERA = 27

SPEAKER_MAP = {
    "郁紀": "Fuminori",
    "沙耶": "Saya",
    "耕司": "Koji",
    "凉子": "Ryoko",
    "涼子": "Ryoko",
    "瑶": "Yoh",
    "洋佑": "Yosuke",
    "青海": "Omi",
    "妻": "Wife",
    "博美": "Hiromi",
    "鈴見": "Suzumi",
}

STR_ARG_RE = re.compile(r'"([^"]*)"')
PRE_SPLIT_RE = re.compile(r'(<PRE[^>]*>.*?</PRE>)', re.S | re.I)
VOICE_TAG_FULL_RE = re.compile(r'<voice\b([^>]*)>', re.I)
ATTR_NAME_RE = re.compile(r'\bname="([^"]*)"', re.I)
ATTR_SRC_RE = re.compile(r'\bsrc="([^"]*)"', re.I)
CMD_RE = re.compile(r'\b([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)')
COMMENT_RE = re.compile(r'//[^\n]*')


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
        b = s.encode("utf-8", errors="replace")
        if len(b) > 65535:
            b = b[:65535]
        st_bytes += struct.pack("<H", len(b)) + b
    out = bytearray(struct.pack("<4sIII", b"LRVN", 1, len(ops), len(st_bytes)))
    for op, args in ops:
        out += struct.pack("<BBH", op, len(args), 0)
        for a in args:
            out += struct.pack("<I", a)
    out += st_bytes
    return bytes(out)


def clean_nss_text(raw: str) -> str:
    txt = re.sub(r'\{[^{}]*\}', '', raw)
    txt = txt.replace("&.", ".").replace("&,", ",")
    txt = re.sub(r'\[text\d+\]', '', txt, flags=re.I)
    txt = re.sub(r'</?(?:I|B|U|A|FONT|RUBY|CENTER|PRE)[^>]*>', '', txt, flags=re.I)
    txt = re.sub(r'<[^>]+>', '', txt)
    txt = txt.replace("\u3000", " ").replace("\r", "")
    # Join wrapped lines cleanly with single spaces.
    lines = [ln.strip() for ln in txt.split("\n")]
    joined = " ".join(ln for ln in lines if ln)
    joined = re.sub(r'\s{2,}', ' ', joined).strip()
    # Normalize smart punctuation to clean ASCII for PSP bitmap/TTF consistency.
    joined = (
        joined.replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u2026", "...")
        .replace("\u2013", "-")
    )
    return joined


def norm_voice_id(src: str) -> str:
    s = src.strip().replace("\\", "/").lower()
    if s.endswith(".ogg"):
        s = s[:-4]
    if s.startswith("voice/"):
        s = s[6:]
    return s.replace("/", "_")


def norm_scene_id(nss_name: str) -> str:
    s = Path(nss_name).name.lower()
    if s.endswith(".nss"):
        s = s[:-4]
    return s


def norm_img_stem(path_or_name: str) -> str:
    return Path(path_or_name.replace("\\", "/")).stem.lower()


def extract_scene_body(full_txt: str, scene_suffix: str = "") -> str:
    pat = re.compile(r'scene\s+[A-Za-z0-9_.\-]+' + re.escape(scene_suffix) + r'\s*\{', re.I)
    m = pat.search(full_txt)
    if not m:
        return ""
    start = m.end()
    depth = 1
    i = start
    in_str = False
    while i < len(full_txt) and depth > 0:
        ch = full_txt[i]
        if ch == '"' and (i == 0 or full_txt[i - 1] != "\\"):
            in_str = not in_str
        elif not in_str:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
        i += 1
    return full_txt[start : i - 1]


def parse_main_transitions(full_txt: str) -> Tuple[Optional[str], Optional[Tuple[str, str]]]:
    """Return (simple_next, (badend_true_next, badend_false_next))."""
    body = extract_scene_body(full_txt, "_MAIN")
    if not body:
        return None, None
    body = COMMENT_RE.sub("", body)
    # Remove SkipOut block.
    m_bad = re.search(
        r'if\s*\(\s*\$badend\s*==\s*1\s*\)\s*\{\s*\$GameName\s*=\s*"([^"]+)"[^}]*\}\s*else\s*\{\s*\$GameName\s*=\s*"([^"]+)"',
        body,
        re.S | re.I,
    )
    if m_bad:
        return None, (norm_scene_id(m_bad.group(1)), norm_scene_id(m_bad.group(2)))
    names = [norm_scene_id(m.group(1)) for m in re.finditer(r'\$GameName\s*=\s*"([^"]*)"', body)]
    if names and names[-1]:
        return names[-1], None
    return None, None


def compile_nss_scenario(
    nss_name: str,
    full_txt: str,
    known_scenes: set[str],
) -> Tuple[List[Tuple[int, List[int]]], StrTab, dict]:
    sid = norm_scene_id(nss_name)
    st = StrTab()
    ops: List[Tuple[int, List[int]]] = []
    stats = {"lines": 0, "voices": 0, "bgs": 0, "chars": 0, "bgm": 0, "se": 0}

    def emit(op: int, *args: str) -> int:
        idx = len(ops)
        ops.append((op, [st.intern(str(a)) for a in args]))
        return idx

    # Grab main scene body (avoid matching _MAIN / _SELECT).
    body = ""
    for m in re.finditer(r'scene\s+([A-Za-z0-9_.\-]+)\s*\{', full_txt, re.I):
        sname = m.group(1)
        if sname.upper().endswith("_MAIN") or sname.upper().endswith("_SELECT"):
            continue
        start = m.end()
        depth = 1
        i = start
        in_str = False
        while i < len(full_txt) and depth > 0:
            ch = full_txt[i]
            if ch == '"' and (i == 0 or full_txt[i - 1] != "\\"):
                in_str = not in_str
            elif not in_str:
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
            i += 1
        body = full_txt[start : i - 1]
        break

    pending_voice = ""
    pending_speaker = ""

    def handle_code_chunk(code: str) -> None:
        nonlocal pending_voice, pending_speaker
        code = COMMENT_RE.sub("", code)
        for m in CMD_RE.finditer(code):
            cmd = m.group(1)
            raw_args = m.group(2).strip()
            str_args = STR_ARG_RE.findall(raw_args)

            if cmd == "BG" and str_args:
                stem = norm_img_stem(str_args[0])
                if stem:
                    emit(OP_CG, stem)
                    stats["bgs"] += 1
            elif cmd == "BG_SHADE4" and len(str_args) >= 2:
                stem = norm_img_stem(str_args[1])
                if stem:
                    emit(OP_CG, stem)
                    stats["bgs"] += 1
            elif cmd == "BG_COLOR":
                val = raw_args.lower()
                if "ffffff" in val:
                    emit(OP_FLASH, "white", "350")
                else:
                    emit(OP_BLACKOUT, "350")
            elif cmd == "IMG_CLEAR":
                emit(OP_CLEAR_CHAR, "")
            elif cmd in ("StL", "StC", "StR"):
                x = -200 if cmd == "StL" else (200 if cmd == "StR" else 0)
                if str_args and str_args[0]:
                    stem = norm_img_stem(str_args[0])
                    emit(OP_CHAR, stem, str(x), "0", "1")
                    stats["chars"] += 1
                else:
                    emit(OP_CLEAR_CHAR, "")
            elif cmd == "BGM_VOL":
                parts = [p.strip() for p in raw_args.split(",")]
                name = str_args[0].strip().lower() if str_args else ""
                vol = 100
                if len(parts) >= 3:
                    try:
                        vol = int(parts[2])
                    except ValueError:
                        vol = 100
                if not name or vol <= 0:
                    emit(OP_STOP_BGM, "600")
                elif name == "fuminorihellscape":
                    emit(OP_ENV_SE, name, "0")
                    stats["se"] += 1
                else:
                    emit(OP_BGM, name, "600")
                    stats["bgm"] += 1
            elif cmd == "BGM_LOOP" and str_args:
                name = str_args[0].strip().lower()
                if name:
                    emit(OP_BGM, name, "400")
                    stats["bgm"] += 1
            elif cmd == "SE_PLAY" and str_args:
                name = str_args[0].strip().lower()
                is_loop = "true" in raw_args.lower()
                if name:
                    emit(OP_ENV_SE if is_loop else OP_SE, name, "0")
                    stats["se"] += 1
            elif cmd == "SE_VOL":
                parts = [p.strip() for p in raw_args.split(",")]
                if len(parts) >= 3 and parts[2] == "0":
                    emit(OP_STOP_ENV_SE, "0")
                    emit(OP_STOP_SE)
            elif cmd == "VC_PLAY" and str_args:
                pending_voice = norm_voice_id(str_args[0])
                if len(str_args) >= 2:
                    jp = str_args[1].strip()
                    pending_speaker = SPEAKER_MAP.get(jp, jp)
            elif cmd == "FLASH_N":
                parts = [p.strip().lower() for p in raw_args.split(",")]
                col = "white"
                if parts and parts[0].startswith("0x"):
                    try:
                        hx = int(parts[0], 16)
                        r, g, b = (hx >> 16) & 0xFF, (hx >> 8) & 0xFF, hx & 0xFF
                        if (r, g, b) == (255, 255, 255):
                            col = "white"
                        elif (r, g, b) == (0, 0, 0):
                            col = "black"
                        elif r >= 200 and g <= 40 and b <= 40:
                            col = "red"
                        else:
                            col = f"{r},{g},{b}"
                    except ValueError:
                        col = "white"
                frames = 3
                if len(parts) >= 2:
                    try:
                        frames = max(1, int(parts[1]))
                    except ValueError:
                        frames = 3
                ms = max(140, min(800, frames * 90))
                emit(OP_FLASH, col, str(ms))
            elif cmd == "LAYER_COLOR":
                parts = [p.strip().lower() for p in raw_args.split(",")]
                ms = 500
                if len(parts) >= 3:
                    try:
                        ms = max(150, min(2500, int(parts[2])))
                    except ValueError:
                        ms = 500
                hx = 0
                if len(parts) >= 2:
                    try:
                        hx = int(parts[1], 16) if parts[1].startswith("0x") else int(parts[1])
                    except ValueError:
                        hx = 0
                if hx == 0:
                    emit(OP_BLACKOUT, str(ms))
                else:
                    r, g, b = (hx >> 16) & 0xFF, (hx >> 8) & 0xFF, hx & 0xFF
                    col = "red" if (r >= 200 and g <= 40 and b <= 40) else f"{r},{g},{b}"
                    emit(OP_FLASH, col, str(ms))
            elif cmd == "FadeToBlack":
                emit(OP_BLACKOUT, "600")
            elif cmd == "Move" and str_args and "@img_layer_0" in str_args[0].lower():
                parts = [p.strip() for p in raw_args.split(",")]
                ms = 500
                dx = 0
                dy = 0
                if len(parts) >= 2:
                    try:
                        ms = max(150, min(4000, int(parts[1])))
                    except ValueError:
                        ms = 500
                if len(parts) >= 3:
                    try:
                        dx = int(parts[2].lstrip("@"))
                    except ValueError:
                        dx = 0
                if len(parts) >= 4:
                    try:
                        dy = int(parts[3].lstrip("@"))
                    except ValueError:
                        dy = 0
                emit(OP_CAMERA, str(dx // 3), str(dy // 3), str(ms))
            elif cmd == "WIPE":
                parts = [p.strip() for p in raw_args.split(",")]
                ms = 350
                if len(parts) >= 2:
                    try:
                        ms = max(0, min(3000, int(parts[1])))
                    except ValueError:
                        ms = 350
                rule = str_args[0].strip().lower() if str_args else ""
                if rule == "fade":
                    rule = ""
                emit(OP_UPDATE, str(ms), rule)
            elif cmd == "WaitKey":
                pass

    def handle_pre_chunk(pre_block: str) -> None:
        nonlocal pending_voice, pending_speaker
        inner = re.sub(r'^<PRE[^>]*>|</PRE>$', '', pre_block, flags=re.S | re.I)
        # Split on <K> / <k> click waits.
        segments = re.split(r'<[Kk]\s*/?>', inner)
        hitret_id = 1
        for seg in segments:
            # Execute any inline { ... } NSS commands at the exact dialogue beat!
            inline_cmds = re.findall(r'\{([^{}]*)\}', seg)
            for ic in inline_cmds:
                handle_code_chunk(ic)

            vm = VOICE_TAG_FULL_RE.search(seg)
            speaker = pending_speaker
            voice = pending_voice
            if vm:
                attrs = vm.group(1)
                nm = ATTR_NAME_RE.search(attrs)
                sm = ATTR_SRC_RE.search(attrs)
                if sm and sm.group(1):
                    voice = norm_voice_id(sm.group(1))
                if nm and nm.group(1):
                    v_name = nm.group(1).strip()
                    speaker = SPEAKER_MAP.get(v_name, v_name)
            pending_voice = ""
            pending_speaker = ""

            txt = clean_nss_text(seg)
            if not txt:
                if voice:
                    pending_voice = voice
                    pending_speaker = speaker
                continue
            emit(OP_TEXT, speaker, voice, txt)
            emit(OP_HITRET, str(hitret_id))
            hitret_id += 1
            stats["lines"] += 1
            if voice:
                stats["voices"] += 1

    # Walk code & <PRE> blocks in exact order.
    parts = PRE_SPLIT_RE.split(body)
    for part in parts:
        if part.upper().startswith("<PRE"):
            handle_pre_chunk(part)
        else:
            handle_code_chunk(part)

    # Wire the 2 story choices accurately!
    if sid == "sy10_00":
        emit(OP_ADD_SELECT, "Want it all back", "sy10_01_whiteend")
        emit(OP_ADD_SELECT, "Don't need it anymore", "sy10_01chapterthree")
        emit(OP_START_SELECT)
        if_idx = emit(OP_IF, "ChkSelect(1)", "0")
        emit(OP_CHANGE, "sy10_01_whiteend")
        ops[if_idx] = (OP_IF, [st.intern("ChkSelect(1)"), st.intern(str(len(ops)))])
        emit(OP_CHANGE, "sy10_01chapterthree")
        return ops, st, stats

    if sid == "sy17_00":
        emit(OP_ADD_SELECT, "He calls Fuminori", "sy17_01fuminori")
        emit(OP_ADD_SELECT, "He calls Ryoko", "sy17_01ryoko")
        emit(OP_START_SELECT)
        if_idx = emit(OP_IF, "ChkSelect(1)", "0")
        emit(OP_ON_FLAG, "1")  # $badend = 1
        emit(OP_CHANGE, "sy17_01fuminori")
        ops[if_idx] = (OP_IF, [st.intern("ChkSelect(1)"), st.intern(str(len(ops)))])
        emit(OP_CHANGE, "sy17_01ryoko")
        return ops, st, stats

    # Wire normal next-scene or $badend branch transitions.
    simple_next, branch = parse_main_transitions(full_txt)
    if branch is not None:
        t_true, t_false = branch
        if_idx = emit(OP_IF, "ChkFlagOn(1)", "0")
        if t_true in known_scenes:
            emit(OP_CHANGE, t_true)
        ops[if_idx] = (OP_IF, [st.intern("ChkFlagOn(1)"), st.intern(str(len(ops)))])
        if t_false in known_scenes:
            emit(OP_CHANGE, t_false)
    elif simple_next and simple_next in known_scenes:
        emit(OP_CHANGE, simple_next)
    elif sid in ("sy10_01_whiteend", "sy19_02ending_ryoko", "sy20_02ending_koji"):
        # Cleanly return to end-of-scenario without looping into another ending.
        emit(OP_STOP_BGM, "1500")
        emit(OP_BLACKOUT, "1000")
        emit(OP_TEXT, "", "", "-- THE END --")
        emit(OP_HITRET, "9999")

    return ops, st, stats
