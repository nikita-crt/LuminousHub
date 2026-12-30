#!/usr/bin/env python3
"""Pure-Python Black Cyc (System-nnn) SPT (^0xFF) -> LRVN v1 bytecode compiler (MIT License).

Decodes bitwise-inverted SPT files and walks the exact uint32-length-prefixed VM bytecode
to emit clean LRVN v1 scripts containing:
  - Dialogue & speaker names (cmd=6, 0x22220001 -> msg_tbl -> OP_TEXT + OP_HITRET)
  - Choice menus (cmd=6, 0x22220006 -> str_tbl -> OP_ADD_SELECT + OP_START_SELECT)
  - BGM cues (cmd=7, 0x33330007 -> bgmlist.xtx -> OP_BGM / OP_STOP_BGM)
  - Voice cues (cmd=7, 0x33330008 -> str_tbl -> attached to OP_TEXT)
  - SE cues (cmd=7, 0x33330009 -> selist.xtx -> OP_SE)
  - Backgrounds / Event CGs / Standing sprites (cmd=7, 0x33330015 -> str_tbl -> OP_CG / OP_CHAR)
  - Clear sprites (cmd=7, 0x33330011 -> OP_CLEAR_CHAR)
  - Scenario chaining (OP_CHANGE)
"""

from __future__ import annotations

import re
import struct
import zlib
from typing import Dict, List, Optional, Set, Tuple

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
OP_ADD_SELECT = 16
OP_START_SELECT = 17
OP_ON_FLAG = 18
OP_IF = 20
OP_JUMP = 21
OP_FLASH = 22
OP_CAMERA = 27
OP_TONE = 28
OP_SHAKE = 32
OP_ZOOM = 33
OP_TRANSITION = 35

SAFE_LEAD = "abdefghijklmnopqrstuvwxyz"  # excludes 'c' for 4-char char_slot_key()
ASSET_NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")
VOICE_RE = re.compile(r"^[a-z]{2}\d{6}$")
SPEAKER_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 .'\-]{0,24}):\s*(.+)$")


def ascii_stem(raw_name: str, is_char: bool = False) -> str:
    """Convert a CP932/Unicode asset stem into a PSP-safe lowercase ASCII stem."""
    s = raw_name.strip().lower()
    if not s:
        return ""
    if not is_char and ASSET_NAME_RE.match(s):
        return s[:40]
    crc = zlib.crc32(raw_name.encode("utf-8", errors="replace")) & 0xFFFFFFFF
    if is_char:
        m = re.match(r"^(ta\d{2})", s)
        base = m.group(1) if m else s[:4]
        h = zlib.crc32(base.encode("utf-8", errors="replace")) & 0xFFFFFFFF
        lead = SAFE_LEAD[h % len(SAFE_LEAD)]
        b36 = ""
        v = (h >> 5) & 0xFFFFFF
        chars = "0123456789abcdefghijklmnopqrstuvwxyz"
        for _ in range(3):
            b36 += chars[v % 36]
            v //= 36
        return f"{lead}{b36}_{crc:08x}"
    return f"a_{crc:08x}"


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
    s = (
        s.replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u2026", "...")
        .replace("\u2014", "—")
        .replace("\u2013", "-")
        .replace("\u00a0", " ")
        .replace("\u3000", " ")
        .replace("\u300c", '"')
        .replace("\u300d", '"')
        .replace("\r", " ")
        .replace("\n", " ")
    )
    s = re.sub(r"[\x00-\x1f\x7f\ufffd]+", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def decode_spt(raw: bytes) -> bytes:
    """Invert every byte (^ 0xFF) to decrypt Black Cyc SPT."""
    return bytes(b ^ 0xFF for b in raw)


def _read_cstr(dec: bytes, byte_off: int) -> str:
    if byte_off < 0 or byte_off >= len(dec):
        return ""
    end = dec.find(b"\x00", byte_off)
    if end == -1:
        end = len(dec)
    return dec[byte_off:end].decode("cp932", errors="replace")


def _resolve_bgm_key(raw_key: str, known_bgm: Set[str]) -> str:
    k = raw_key.strip().lower()
    if not k:
        return ""
    if k in known_bgm:
        return k
    base = k.replace("gsstxt", "gss")
    if base in known_bgm:
        return base
    for cand in (f"{base}_1", f"{base}_2"):
        if cand in known_bgm:
            return cand
    return ""


def _split_speaker_and_line(raw_msg: str) -> Tuple[str, str]:
    """Split System-nnn 'Speaker\\r\\nDialogue' messages into (speaker, line)."""
    parts = [p.strip() for p in re.split(r"\r?\n", raw_msg) if p.strip()]
    if len(parts) >= 2:
        first = clean_str(parts[0])
        if 1 <= len(first) <= 22 and not first.startswith(('"', "'", "(")):
            if all(ord(c) < 128 for c in first) and re.fullmatch(r"[A-Za-z][A-Za-z0-9 .'\-?]{0,21}", first):
                return first, clean_str(" ".join(parts[1:]))
    cleaned = clean_str(raw_msg)
    ms = SPEAKER_RE.match(cleaned)
    if ms and len(ms.group(1)) <= 22:
        return ms.group(1).strip(), ms.group(2).strip()
    return "", cleaned


def _coalesce_beat_ops(ops: List[Tuple[int, List[int]]]) -> List[Tuple[int, List[int]]]:
    """Keep only the final effective CG, BGM, and char sprites per dialogue beat.

    System-nnn scripts emit many superseded LOADPIC/BGM/SE cues between two dialogue lines
    (up to 26 back-to-back in op1.spt). Coalescing eliminates redundant IMG_Load() PNG decodes
    on PSP Memory Stick, making every X advance instantaneous.
    """
    out: List[Tuple[int, List[int]]] = []
    beat: List[Tuple[int, List[int]]] = []

    def flush_beat() -> None:
        if not beat:
            return
        last_cg: Optional[Tuple[int, List[int]]] = None
        last_cg_arg: Optional[int] = None
        cg_seq: List[Tuple[int, List[int]]] = []
        last_bgm: Optional[Tuple[int, List[int]]] = None
        last_chars: Dict[int, Tuple[int, List[int]]] = {}
        seen_se: Set[int] = set()
        seen_fx: Set[int] = set()
        other: List[Tuple[int, List[int]]] = []
        for idx, (op, args) in enumerate(beat):
            if op == OP_CG and args:
                # Deduplicate consecutive identical OP_CG while preserving distinct prologue beats.
                if args[0] != last_cg_arg:
                    if len(cg_seq) >= 3:
                        cg_seq.pop(0)
                    cg_seq.append((op, args))
                    last_cg_arg = args[0]
                last_cg = (op, args)
                last_chars.clear()
            elif op == OP_CLEAR_CHAR:
                if not last_chars:
                    continue
                last_chars.clear()
            elif op == OP_CHAR and args:
                last_chars[args[0]] = (op, args)
            elif op in (OP_BGM, OP_STOP_BGM):
                last_bgm = (op, args)
            elif op == OP_SE and args:
                if args[0] not in seen_se and len(seen_se) < 2:
                    seen_se.add(args[0])
                    other.append((op, args))
            elif op in (OP_FLASH, OP_BLACKOUT, OP_SHAKE, OP_ZOOM, OP_TRANSITION, OP_CAMERA, OP_TONE):
                if op not in seen_fx:
                    seen_fx.add(op)
                    other.append((op, args))
            else:
                other.append((op, args))
        if last_cg is not None:
            out.append((OP_CLEAR_CHAR, []))
            out.extend(cg_seq)
        if last_bgm is not None:
            out.append(last_bgm)
        for ch_op in last_chars.values():
            out.append(ch_op)
        out.extend(other)
        beat.clear()

    for op, args in ops:
        if op in (OP_TEXT, OP_HITRET, OP_START_SELECT, OP_ADD_SELECT, OP_CHANGE, OP_ON_FLAG, OP_IF, OP_JUMP):
            flush_beat()
            out.append((op, args))
        else:
            beat.append((op, args))
    flush_beat()
    return out


def _parse_assign_var_const(w: Tuple[int, ...]) -> Optional[Tuple[int, int]]:
    """Decode System-nnn cmd=5 simple assignment: var[V] = const_val."""
    if len(w) >= 8 and w[3] == 0xA0000000 and w[4] == 3 and w[7] == 0xA000003D:
        if (w[5] & 0xFF000000) == 0x80000000 and (w[6] & 0xFF000000) == 0x90000000:
            return (w[5] & 0xFFFF, w[6] & 0xFFFF)
    return None


def _parse_assign_affection(w: Tuple[int, ...]) -> Optional[int]:
    """Decode System-nnn cmd=5 heroine affection increment: var[0x132..0x134] += ..."""
    if len(w) >= 10 and w[3] == 0xA0000000 and w[4] == 5 and w[9] == 0xA000003D and w[8] == 0xA000002B:
        if (w[5] & 0xFF000000) == 0x80000000:
            vid = w[5] & 0xFFFF
            if vid in (0x132, 0x133, 0x134):
                return 501 + (vid - 0x132)
    return None


def _parse_if_flag(w: Tuple[int, ...]) -> Optional[Tuple[str, int, int]]:
    """Decode System-nnn IF/ELSIF condition -> ('var_eq', var_id, val) or ('route', flag_id, 0)."""
    if len(w) >= 8 and w[3] == 0xA0000000 and w[4] == 3 and w[7] == 0xA500003D:
        if (w[5] & 0xFF000000) == 0x80000000 and (w[6] & 0xFF000000) == 0x90000000:
            return ("var_eq", w[5] & 0xFFFF, w[6] & 0xFFFF)
        # Route selector: var[0x149] == var[0x12c..0x12e] (Akane / Aoi / Kiika)
        if (w[5] & 0xFF000000) == 0x80000000 and (w[6] & 0xFF000000) == 0x80000000:
            lhs, rhs = w[5] & 0xFFFF, w[6] & 0xFFFF
            if lhs == 0x149 and rhs in (0x12C, 0x12D, 0x12E):
                return ("route", 501 + (rhs - 0x12C), 0)
    # Affection route comparison: var[0x132] > var[0x133] ... (Akane/Aoi highest)
    if len(w) >= 8 and w[3] == 0xA0000000 and (w[5] & 0xFF000000) == 0x80000000:
        lhs = w[5] & 0xFFFF
        if lhs in (0x132, 0x133, 0x134) and w[4] in (3, 7, 11, 15):
            return ("route", 501 + (lhs - 0x132), 0)
    return None


def _det_flag_id(var_id: int, val: int) -> int:
    """Deterministic cross-SPT LRVN flag ID for System-nnn (var_id, val)."""
    return 1000 + (var_id & 0x3FF) * 8 + (val & 7)


def compile_spt(
    raw: bytes,
    known_bgs: Set[str],
    known_cgs: Set[str],
    char_map: Dict[str, str],
    known_bgm: Set[str],
    known_se: Set[str],
    known_voices: Set[str],
    next_scenario: Optional[str] = None,
    bgm_list: Optional[List[str]] = None,
    se_list: Optional[List[str]] = None,
) -> Optional[Tuple[List[Tuple[int, List[int]]], StrTab, Dict[str, int]]]:
    if len(raw) < 80:
        return None
    dec = decode_spt(raw)
    if b"SPTHEADER" not in dec[:64]:
        return None

    hdr = struct.unpack_from("<20I", dec, 0)
    code_end = hdr[17] * 4
    msg_cnt, msg_tbl_off = hdr[4], hdr[5] * 4
    str_cnt, str_tbl_off = hdr[6], hdr[7] * 4
    story_cnt, story_tbl_off = hdr[8], hdr[9] * 4
    if code_end <= 80 or code_end > len(dec):
        return None
    if msg_tbl_off + msg_cnt * 4 > len(dec) or str_tbl_off + str_cnt * 4 > len(dec):
        return None

    msgs = [
        _read_cstr(dec, struct.unpack_from("<I", dec, msg_tbl_off + i * 4)[0] * 4)
        for i in range(msg_cnt)
    ]
    strs = [
        _read_cstr(dec, struct.unpack_from("<I", dec, str_tbl_off + i * 4)[0] * 4)
        for i in range(str_cnt)
    ]

    # Disassemble all instructions in 0..code_end into indexed tuples (word_off, words).
    ins: List[Tuple[int, Tuple[int, ...]]] = []
    woff_to_idx: Dict[int, int] = {}
    pos = 0
    while pos + 8 <= code_end:
        n = struct.unpack_from("<I", dec, pos)[0]
        if n < 2 or n > 512 or pos + n * 4 > len(dec):
            break
        w = struct.unpack_from(f"<{n}I", dec, pos)
        if (w[1] >> 16) != 0x6666:
            break
        woff_to_idx[pos // 4] = len(ins)
        ins.append((pos // 4, w))
        pos += n * 4

    st = StrTab()
    ops: List[Tuple[int, List[int]]] = []
    leaf_buf: List[Tuple[int, List[int]]] = []
    stats = {"lines": 0, "voices": 0, "bgs": 0, "cgs": 0, "chars": 0, "bgm": 0, "se": 0, "choices": 0, "fx": 0}
    pending_voice = ""
    hitret_id = 1
    last_bgm = ""
    var_to_flags: Dict[int, Dict[int, int]] = {}

    def alloc_flag(var_id: int, val: int) -> int:
        fid = _det_flag_id(var_id, val)
        var_to_flags.setdefault(var_id, {})[val] = fid
        return fid

    def flush_leaf() -> None:
        if leaf_buf:
            ops.extend(_coalesce_beat_ops(leaf_buf))
            leaf_buf.clear()

    def emit_leaf(op: int, *args: str) -> None:
        leaf_buf.append((op, [st.intern(str(a)) for a in args]))

    def emit_ctrl(op: int, *args: str) -> int:
        flush_leaf()
        idx_o = len(ops)
        ops.append((op, [st.intern(str(a)) for a in args]))
        return idx_o

    def emit_media_or_msg(w: Tuple[int, ...]) -> None:
        nonlocal pending_voice, hitret_id, last_bgm
        cmd = w[1] & 0xFFFF
        sub = w[2] if len(w) > 2 else 0

        # Print dialogue message (cmd=6, 0x22220001, msg_idx, ...)
        if cmd == 6 and sub == 0x22220001 and len(w) >= 4:
            mi = w[3]
            if mi < len(msgs):
                raw_msg = msgs[mi]
                if raw_msg.strip().lower() == "text":
                    return
                speaker, line = _split_speaker_and_line(raw_msg)
                if not line:
                    return
                emit_leaf(OP_TEXT, speaker, pending_voice, line)
                emit_leaf(OP_HITRET, str(hitret_id))
                hitret_id += 1
                stats["lines"] += 1
                if pending_voice:
                    stats["voices"] += 1
                    pending_voice = ""
            return

        if cmd != 7 or (sub >> 16) != 0x3333:
            return
        sub_lo = sub & 0xFFFF

        # BGM (0x33330007, argc, track_idx)
        if sub_lo == 0x0007 and len(w) >= 5:
            idx = struct.unpack("<i", struct.pack("<I", w[4]))[0]
            if idx < 0:
                if last_bgm:
                    emit_leaf(OP_STOP_BGM, "400")
                    last_bgm = ""
            elif bgm_list and 1 <= idx <= len(bgm_list):
                bk = _resolve_bgm_key(bgm_list[idx - 1], known_bgm)
                if bk and bk != last_bgm:
                    emit_leaf(OP_BGM, bk, "450")
                    last_bgm = bk
                    stats["bgm"] += 1
            return

        # Voice cue (0x33330008, argc, str_idx, ...)
        if sub_lo == 0x0008 and len(w) >= 5:
            si = struct.unpack("<i", struct.pack("<I", w[4]))[0]
            if 0 <= si < len(strs):
                vk = strs[si].strip().lower()
                if vk in known_voices or VOICE_RE.match(vk):
                    pending_voice = vk
            return

        # SE cue (0x33330009, argc, se_idx, ...)
        if sub_lo == 0x0009 and len(w) >= 5:
            idx = struct.unpack("<i", struct.pack("<I", w[4]))[0]
            if se_list and 1 <= idx <= len(se_list):
                sk = se_list[idx - 1].strip().lower()
                if sk in known_se:
                    emit_leaf(OP_SE, sk, "0")
                    stats["se"] += 1
            return

        # Clear screen / sprites (0x33330011)
        if sub_lo == 0x0011:
            emit_leaf(OP_CLEAR_CHAR, "")
            return

        # Screen FX & transitions (0x33330013, argc, layer, mode, ...)
        if sub_lo == 0x0013 and len(w) >= 6:
            argc = w[3]
            mode = w[5]
            if argc == 6 and mode == 54 and len(w) >= 10:
                frames = max(6, min(90, w[6]))
                ms = str(frames * 16)
                cr, cg, cb = w[7] & 0xFF, w[8] & 0xFF, w[9] & 0xFF
                if cr == 0 and cg == 0 and cb == 0:
                    emit_leaf(OP_BLACKOUT, ms)
                elif cr >= 200 and cg >= 200 and cb >= 200:
                    emit_leaf(OP_FLASH, "white", ms)
                else:
                    emit_leaf(OP_FLASH, "red" if cr > cg + 40 else "white", ms)
                stats["fx"] += 1
            elif mode in (10, 11) and len(w) >= 10:
                frames = max(6, min(90, w[6]))
                ms = str(frames * 16)
                cr, cg, cb = w[7] & 0xFF, w[8] & 0xFF, w[9] & 0xFF
                if cr == 0 and cg == 0 and cb == 0:
                    emit_leaf(OP_BLACKOUT, ms)
                else:
                    emit_leaf(OP_FLASH, "red" if cr > cg + 40 else "white", ms)
                stats["fx"] += 1
            elif mode == 20 and len(w) >= 10:
                frames = max(8, min(90, w[6]))
                cr, cg, cb = w[7] & 0xFF, w[8] & 0xFF, w[9] & 0xFF
                emit_leaf(OP_FLASH, "red" if cr > cg + 40 else "white", str(frames * 16))
                stats["fx"] += 1
            elif mode == 8 and len(w) >= 8:
                dx = struct.unpack("<i", struct.pack("<I", w[6]))[0]
                dy = struct.unpack("<i", struct.pack("<I", w[7]))[0]
                amp = max(2, min(14, max(abs(dx), abs(dy)) // 2))
                emit_leaf(OP_SHAKE, str(amp), "360")
                stats["fx"] += 1
            elif mode == 52 and len(w) >= 7:
                frames = max(12, min(100, w[6]))
                emit_leaf(OP_TRANSITION, "fade", str(frames * 16))
                stats["fx"] += 1
            elif mode == 65 and len(w) >= 13:
                frames = max(8, min(180, w[6]))
                sx0 = max(60, min(200, w[9]))
                sx1 = max(60, min(200, w[11]))
                if sx0 != sx1:
                    emit_leaf(OP_ZOOM, str(sx0), str(sx1), str(frames * 16))
                    stats["fx"] += 1
            elif mode == 27 and len(w) >= 7:
                emit_leaf(OP_TRANSITION, "mosaic", "480")
                stats["fx"] += 1
            elif mode in (55, 29) and len(w) >= 7:
                emit_leaf(OP_TRANSITION, "noise", "420")
                stats["fx"] += 1
            elif mode == 17 and len(w) >= 7:
                frames = max(12, min(90, w[6]))
                emit_leaf(OP_TRANSITION, "slide_l", str(frames * 16))
                stats["fx"] += 1
            return

        # Load picture / BG / CG / sprite (0x33330015, layer, str_idx)
        if sub_lo == 0x0015 and len(w) >= 5:
            layer = w[3]
            si = w[4]
            if si < len(strs):
                raw_name = strs[si].strip()
                low = raw_name.lower()
                if low in known_bgs:
                    emit_leaf(OP_CLEAR_CHAR, "")
                    emit_leaf(OP_CG, low)
                    stats["bgs"] += 1
                elif low in known_cgs:
                    emit_leaf(OP_CLEAR_CHAR, "")
                    emit_leaf(OP_CG, low)
                    stats["cgs"] += 1
                elif low in char_map and re.match(r"^ta\d{2}", low):
                    # Only real standing character sprites (ta01..ta20*); skip ta_* UI/BG/FX overlays.
                    emit_leaf(OP_CHAR, char_map[low], "0", "0", str(max(1, min(4, layer))))
                    stats["chars"] += 1

    # Check if valid story table exists (all real System-nnn SPT files have story_cnt >= 2 & story[0] = main()).
    use_story_vm = (
        story_cnt >= 2
        and story_tbl_off + story_cnt * 4 <= len(dec)
        and story_tbl_off >= 80
    )
    story_ranges: List[Tuple[int, int]] = []
    if use_story_vm:
        story_offs = list(struct.unpack_from(f"<{story_cnt}I", dec, story_tbl_off))
        if story_offs[0] in woff_to_idx:
            sorted_starts = sorted(set(woff_to_idx[o] for o in story_offs if o in woff_to_idx))
            next_start_map: Dict[int, int] = {}
            for k_s, s_i in enumerate(sorted_starts):
                next_start_map[s_i] = sorted_starts[k_s + 1] if k_s + 1 < len(sorted_starts) else len(ins)
            for o in story_offs:
                if o in woff_to_idx:
                    si0 = woff_to_idx[o]
                    story_ranges.append((si0, next_start_map[si0]))
                else:
                    story_ranges.append((0, 0))
        else:
            use_story_vm = False

    def find_matching_brace(open_idx: int, limit_idx: int) -> int:
        depth = 0
        q = open_idx
        while q < limit_idx:
            _, qw = ins[q]
            qcmd, qsub = qw[1] & 0xFFFF, qw[2] if len(qw) > 2 else 0
            if qcmd == 2 and qsub == 0xA000007B:
                depth += 1
            elif qcmd == 2 and qsub == 0xA000007D:
                depth -= 1
                if depth == 0:
                    return q
            q += 1
        return limit_idx - 1

    if use_story_vm:
        def compile_range(i0: int, i1: int, stack: Set[int], in_case: bool = False) -> None:
            p = i0
            while p < i1:
                _, w = ins[p]
                cmd = w[1] & 0xFFFF
                sub = w[2] if len(w) > 2 else 0

                if cmd == 2 and sub in (0x55560006, 0x55560007):
                    # EXIT / RET from current story block
                    break

                if cmd == 2 and sub == 0x55560009 and len(w) >= 4:
                    # CALL_STORY(story_id)
                    sid = w[3]
                    if 0 <= sid < len(story_ranges) and sid not in stack and len(stack) < 8:
                        s0, s1 = story_ranges[sid]
                        if s1 > s0:
                            compile_range(s0, s1, stack | {sid}, in_case=False)
                    p += 1
                    continue

                if cmd == 5 and in_case:
                    av = _parse_assign_var_const(w)
                    if av is not None:
                        fid = alloc_flag(av[0], av[1])
                        emit_ctrl(OP_ON_FLAG, str(fid))
                    else:
                        af = _parse_assign_affection(w)
                        if af is not None:
                            emit_ctrl(OP_ON_FLAG, str(af))
                    p += 1
                    continue

                if cmd == 6 and sub == 0x22220006 and len(w) >= 5:
                    # SELECT(cnt, str_idx_0..str_idx_{cnt-1}) followed by CASE 1..cnt { ... }
                    cnt = min(w[3], len(w) - 4, 8)
                    opts = [clean_str(strs[w[4 + j]]) for j in range(cnt) if 0 <= w[4 + j] < len(strs)]
                    opts = [o for o in opts if o]
                    # Collect subsequent CASE k { ... } blocks
                    cases: List[Tuple[int, int, int]] = []
                    q = p + 1
                    while q < i1:
                        _, qw = ins[q]
                        qcmd, qsub = qw[1] & 0xFFFF, qw[2] if len(qw) > 2 else 0
                        if qcmd == 2 and qsub == 0x55560008 and len(qw) >= 4:
                            k_val = qw[3]
                            q += 1
                            if q < i1 and (ins[q][1][1] & 0xFFFF) == 2 and len(ins[q][1]) > 2 and ins[q][1][2] == 0xA000007B:
                                close_q = find_matching_brace(q, i1)
                                cases.append((k_val, q + 1, close_q))
                                q = close_q + 1
                            continue
                        break
                    if opts:
                        for opt in opts:
                            emit_ctrl(OP_ADD_SELECT, opt)
                        emit_ctrl(OP_START_SELECT)
                        stats["choices"] += 1
                        for k_val, c0, c1 in cases:
                            if_idx = emit_ctrl(OP_IF, f"ChkSelect({k_val})", "0")
                            compile_range(c0, c1, stack, in_case=True)
                            flush_leaf()
                            ops[if_idx] = (OP_IF, [st.intern(f"ChkSelect({k_val})"), st.intern(str(len(ops)))])
                    p = q
                    continue

                if cmd == 2 and sub == 0x55560002:
                    # Parse complete IF { ... } [ELSIF { ... }]... [ELSE { ... }] [ENDIF]
                    branches: List[Tuple[Optional[Tuple[str, int, int]], int, int]] = []
                    else_range: Optional[Tuple[int, int]] = None
                    q = p
                    while q < i1:
                        _, qw = ins[q]
                        qcmd, qsub = qw[1] & 0xFFFF, qw[2] if len(qw) > 2 else 0
                        if qcmd == 2 and qsub in (0x55560002, 0x55560003) and (q == p or qsub == 0x55560003):
                            cond = _parse_if_flag(qw)
                            q += 1
                            if q < i1 and (ins[q][1][1] & 0xFFFF) == 2 and len(ins[q][1]) > 2 and ins[q][1][2] == 0xA000007B:
                                close_q = find_matching_brace(q, i1)
                                branches.append((cond, q + 1, close_q))
                                q = close_q + 1
                                continue
                            break
                        if qcmd == 2 and qsub == 0x55560004:
                            q += 1
                            if q < i1 and (ins[q][1][1] & 0xFFFF) == 2 and len(ins[q][1]) > 2 and ins[q][1][2] == 0xA000007B:
                                close_q = find_matching_brace(q, i1)
                                else_range = (q + 1, close_q)
                                q = close_q + 1
                                continue
                            break
                        if qcmd == 2 and qsub == 0x55560013:
                            q += 1
                        break

                    # Choice-driven OR cross-day route/story flag (0x2bc..0x3ff or route 501..503)!
                    def cond_to_fid(c: Optional[Tuple[str, int, int]]) -> Optional[int]:
                        if c is None:
                            return None
                        if c[0] == "route":
                            return c[1]
                        vid, val = c[1], c[2]
                        if vid in var_to_flags and val in var_to_flags[vid]:
                            return var_to_flags[vid][val]
                        # Persistent choice flags set in earlier days live in 0x2bc..0x320!
                        if 0x2BC <= vid <= 0x320 and 1 <= val <= 6:
                            return _det_flag_id(vid, val)
                        return None

                    is_dynamic_if = any(cond_to_fid(c) is not None for c, _, _ in branches)
                    if is_dynamic_if:
                        end_jumps: List[int] = []
                        for cond, b0, b1 in branches:
                            fid = cond_to_fid(cond)
                            if fid is None:
                                continue
                            if_idx = emit_ctrl(OP_IF, f"ChkFlagOn({fid})", "0")
                            compile_range(b0, b1, stack, in_case=in_case)
                            end_jumps.append(emit_ctrl(OP_JUMP, "0"))
                            ops[if_idx] = (OP_IF, [st.intern(f"ChkFlagOn({fid})"), st.intern(str(len(ops)))])
                        if else_range is not None:
                            compile_range(else_range[0], else_range[1], stack, in_case=in_case)
                        flush_leaf()
                        end_pc = len(ops)
                        for j_idx in end_jumps:
                            ops[j_idx] = (OP_JUMP, [st.intern(str(end_pc))])
                    else:
                        # External NG+ clear flag check: take ELSE (authentic fresh playthrough).
                        if else_range is not None:
                            compile_range(else_range[0], else_range[1], stack, in_case=in_case)
                    p = q
                    continue

                emit_media_or_msg(w)
                p += 1

        s0, s1 = story_ranges[0]
        compile_range(s0, s1, {0})
        flush_leaf()
    else:
        # Linear fallback for synthetic / minimal SPT files without a story table (e.g. unit tests).
        for _, w in ins:
            cmd = w[1] & 0xFFFF
            sub = w[2] if len(w) > 2 else 0
            if cmd == 6 and sub == 0x22220006 and len(w) >= 5:
                cnt = min(w[3], len(w) - 4, 8)
                opts = [clean_str(strs[w[4 + j]]) for j in range(cnt) if 0 <= w[4 + j] < len(strs)]
                opts = [o for o in opts if o]
                if opts and stats["lines"] > 0:
                    for opt in opts:
                        emit_ctrl(OP_ADD_SELECT, opt)
                    emit_ctrl(OP_START_SELECT)
                    stats["choices"] += 1
            else:
                emit_media_or_msg(w)
        flush_leaf()

    if stats["lines"] == 0:
        return None
    if next_scenario:
        emit_ctrl(OP_CHANGE, next_scenario)
    return ops, st, stats
