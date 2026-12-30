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
OP_WAIT = 13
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
OP_FX = 34
OP_TRANSITION = 35
OP_SET_VAR = 36
OP_END = 37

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
        .replace("\uff1f", "?")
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
    for cand in (f"{base}_2", f"{base}_1"):
        if cand in known_bgm:
            return cand
    return ""


def _split_speaker_and_line(raw_msg: str) -> Tuple[str, str]:
    """Split System-nnn 'Speaker\\r\\nDialogue' messages into (speaker, line)."""
    parts = [p.strip() for p in re.split(r"\r?\n", raw_msg) if p.strip()]
    if len(parts) >= 2:
        first = clean_str(parts[0]).replace("の母", "'s Mother").replace("の父", "'s Father")
        if 1 <= len(first) <= 26 and not first.startswith(('"', "'", "(")):
            if all(ord(c) < 128 for c in first) and re.fullmatch(r"[A-Za-z0-9?][A-Za-z0-9 .'\-?:]{0,25}", first):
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
            elif op in (OP_FLASH, OP_SHAKE, OP_ZOOM, OP_TRANSITION, OP_CAMERA, OP_TONE):
                if op not in seen_fx:
                    seen_fx.add(op)
                    other.append((op, args))
            elif op == OP_BLACKOUT:
                # Only keep blackout if no subsequent OP_CG replaces it in the same beat.
                if OP_BLACKOUT not in seen_fx:
                    seen_fx.add(OP_BLACKOUT)
                    other.append((op, args))
            else:
                other.append((op, args))
        # A BG/CG loaded in the same beat supersedes any prior blackout wipe (prevents op1 pitch-black beats).
        if last_cg is not None:
            other = [(op, a) for op, a in other if op != OP_BLACKOUT]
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
        if op in (OP_TEXT, OP_HITRET, OP_START_SELECT, OP_ADD_SELECT, OP_CHANGE, OP_ON_FLAG, OP_IF, OP_JUMP,
                  OP_SET_VAR, OP_END, OP_WAIT):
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


_RPN_OPS = {
    0xA500003D: "==",
    0xA5000021: "!=",
    0xA400003C: "<",
    0xA500003C: "<=",
    0xA400003E: ">",
    0xA500003E: ">=",
    0xA3000026: "&&",
    0xA300007C: "||",
    0xA000002B: "+",
    0xA000002D: "-",
}


def _tok_to_rpn(x: int) -> Optional[str]:
    hi = x & 0xFF000000
    if hi == 0x80000000:
        return f"v{x & 0xFFFF:x}"
    if hi == 0x90000000:
        return str(x & 0xFFFFFF)
    return _RPN_OPS.get(x)


def _compile_assign_rpn(w: Tuple[int, ...]) -> Optional[str]:
    """Compile any System-nnn cmd=5 assignment into '<hex_vid>=<rpn>' / '+=' / '-='."""
    if len(w) < 8 or w[3] != 0xA0000000:
        return None
    n = w[4]
    if n < 3 or 5 + n > len(w):
        return None
    expr = w[5 : 5 + n]
    if (expr[0] & 0xFF000000) != 0x80000000:
        return None
    vid = expr[0] & 0xFFFF
    op = expr[-1]
    rhs = expr[1:-1]
    if not rhs:
        return None
    toks: List[str] = []
    for x in rhs:
        t = _tok_to_rpn(x)
        if t is None:
            return None
        toks.append(t)
    if op == 0xA000003D:
        return f"{vid:x}=" + ",".join(toks)
    if op == 0xA200002B:
        return f"{vid:x}+=" + ",".join(toks)
    if op == 0xA200002D:
        return f"{vid:x}-=" + ",".join(toks)
    return None


def _compile_if_rpn(w: Tuple[int, ...]) -> Optional[str]:
    """Compile any System-nnn IF/ELSIF RPN expression into 'rpn:...'."""
    if len(w) < 8 or w[3] != 0xA0000000:
        return None
    n = w[4]
    if n < 3 or 5 + n > len(w):
        return None
    toks: List[str] = []
    for x in w[5 : 5 + n]:
        t = _tok_to_rpn(x)
        if t is None:
            return None
        toks.append(t)
    return "rpn:" + ",".join(toks)


def extract_sys_init_vars(raw: bytes) -> List[str]:
    """Extract System-nnn initial variable assignments from sys.spt."""
    if len(raw) < 80:
        return []
    dec = decode_spt(raw)
    if b"SPTHEADER" not in dec[:64]:
        return []
    hdr = struct.unpack_from("<20I", dec, 0)
    code_end = hdr[17] * 4
    if code_end <= 80 or code_end > len(dec):
        return []
    out: List[str] = []
    pos = 0
    while pos + 8 <= code_end:
        n = struct.unpack_from("<I", dec, pos)[0]
        if n < 2 or n > 512 or pos + n * 4 > len(dec):
            break
        w = struct.unpack_from(f"<{n}I", dec, pos)
        if (w[1] >> 16) != 0x6666:
            break
        if (w[1] & 0xFFFF) == 5:
            spec = _compile_assign_rpn(w)
            if spec:
                out.append(spec)
        pos += n * 4
    return out


def _det_flag_id(var_id: int, val: int) -> int:
    """Deterministic cross-SPT LRVN flag ID for System-nnn (var_id, val)."""
    return 1000 + (var_id & 0x3FF) * 8 + (val & 7)


def _dedup_visual_waits(ops: List[Tuple[int, List[int]]], st: StrTab) -> List[Tuple[int, List[int]]]:
    """Eliminate redundant repeated CLR/CG/CHAR/WAIT sequences showing the exact same visual,
    remapping all OP_IF / OP_JUMP targets cleanly so zero jumps ever break.
    """
    out: List[Tuple[int, List[int]]] = []
    old_to_new: List[int] = [0] * (len(ops) + 1)
    last_cg: Optional[int] = None
    last_chars: Tuple[int, ...] = ()
    i = 0
    n = len(ops)
    while i < n:
        old_to_new[i] = len(out)
        op, args = ops[i]
        # Never swallow a jump target boundary (conservative safety for branch labels).
        if op == OP_WAIT and last_cg is not None:
            j = i + 1
            if j < n and ops[j][0] == OP_CLEAR_CHAR:
                j += 1
            if j < n and ops[j][0] == OP_CG and ops[j][1] and ops[j][1][0] == last_cg:
                k = j + 1
                next_chars: List[int] = []
                while k < n and ops[k][0] in (OP_CHAR, OP_TONE, OP_SHAKE, OP_ZOOM, OP_TRANSITION, OP_FLASH):
                    if ops[k][0] == OP_CHAR and ops[k][1]:
                        next_chars.append(ops[k][1][0])
                    k += 1
                if k < n and ops[k][0] == OP_TEXT:
                    i += 1
                    continue
                if tuple(next_chars) == last_chars and k < n and ops[k][0] == OP_WAIT:
                    cur_ms = int(st.items[args[0]]) if args and args[0] < len(st.items) else 0
                    nxt_ms = int(st.items[ops[k][1][0]]) if ops[k][1] and ops[k][1][0] < len(st.items) else 0
                    best_ms = min(3600, max(cur_ms, nxt_ms))
                    ops[k] = (OP_WAIT, [st.intern(str(best_ms))])
                    for m_i in range(i + 1, j + 1):
                        old_to_new[m_i] = len(out)
                    i = j + 1
                    while i < k:
                        old_to_new[i] = len(out)
                        if ops[i][0] in (OP_TONE, OP_SHAKE, OP_ZOOM, OP_TRANSITION, OP_FLASH):
                            out.append(ops[i])
                        i += 1
                    continue
        if op == OP_CG and args:
            last_cg = args[0]
            last_chars = ()
        elif op == OP_CHAR and args:
            last_chars = last_chars + (args[0],)
        elif op == OP_TEXT:
            last_chars = ()
        out.append((op, args))
        i += 1
    old_to_new[n] = len(out)

    # Remap all OP_IF / OP_JUMP targets cleanly.
    for idx_o, (op_o, args_o) in enumerate(out):
        if op_o == OP_IF and len(args_o) >= 2:
            tgt = int(st.items[args_o[1]])
            if 0 <= tgt <= n:
                out[idx_o] = (op_o, [args_o[0], st.intern(str(old_to_new[tgt]))])
        elif op_o == OP_JUMP and args_o:
            tgt = int(st.items[args_o[0]])
            if 0 <= tgt <= n:
                out[idx_o] = (op_o, [st.intern(str(old_to_new[tgt]))])
    return out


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
    init_vars: Optional[List[str]] = None,
    append_ops: Optional[List[Tuple[str, ...]]] = None,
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
    layer_rect_xy: Dict[int, Tuple[int, int]] = {}
    last_char_leaf_idx: Dict[int, int] = {}
    last_bg_leaf_idx: Dict[int, int] = {}
    layer_char_id: Dict[int, str] = {}
    tone_active = False
    next_jumps: List[int] = []
    var_to_flags: Dict[int, Dict[int, int]] = {}

    def alloc_flag(var_id: int, val: int) -> int:
        fid = _det_flag_id(var_id, val)
        var_to_flags.setdefault(var_id, {})[val] = fid
        return fid

    def flush_leaf() -> None:
        if leaf_buf:
            ops.extend(_coalesce_beat_ops(leaf_buf))
            leaf_buf.clear()
        last_char_leaf_idx.clear()
        last_bg_leaf_idx.clear()

    def emit_leaf(op: int, *args: str) -> None:
        leaf_buf.append((op, [st.intern(str(a)) for a in args]))

    def emit_ctrl(op: int, *args: str) -> int:
        flush_leaf()
        idx_o = len(ops)
        ops.append((op, [st.intern(str(a)) for a in args]))
        return idx_o

    def emit_media_or_msg(w: Tuple[int, ...]) -> None:
        nonlocal pending_voice, hitret_id, last_bgm, tone_active
        cmd = w[1] & 0xFFFF
        sub = w[2] if len(w) > 2 else 0

        # Print dialogue message: PRINT (0x22220001), LPRINT (0x22220002), APPEND (0x22220003)
        if cmd == 6 and sub in (0x22220001, 0x22220002, 0x22220003) and len(w) >= 4:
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

        # DRAW(argc, frames) (cmd=6, 0x22220004): hold standalone CG/title cards visibly
        if cmd == 6 and sub == 0x22220004 and len(w) >= 5:
            if any(op_i in (OP_CG, OP_CHAR) for op_i, _ in leaf_buf):
                frames = max(1, min(260, w[4]))
                if frames >= 20:
                    emit_ctrl(OP_WAIT, str(min(4200, frames * 16)))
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

        # PREPAREOVERRAP (0x33330011): saves previous frame for crossfade (do NOT clear sprites!).
        if sub_lo == 0x0011:
            return

        # CLEARALLEFFECT (0x33330012): clear all active layers/sprites and reset active tone.
        if sub_lo == 0x0012:
            emit_leaf(OP_CLEAR_CHAR, "")
            if tone_active:
                emit_leaf(OP_TONE, "none")
                tone_active = False
            layer_rect_xy.clear()
            layer_char_id.clear()
            last_char_leaf_idx.clear()
            last_bg_leaf_idx.clear()
            return

        # CLEAREFFECTLAYER (0x33330014, argc=1, layer): selectively remove sprite on that layer.
        if sub_lo == 0x0014 and len(w) >= 5:
            cl = w[4]
            if cl in layer_char_id:
                emit_leaf(OP_CLEAR_CHAR, layer_char_id.pop(cl))
            layer_rect_xy.pop(cl, None)
            last_char_leaf_idx.pop(cl, None)
            last_bg_leaf_idx.pop(cl, None)
            return

        # SETEFFECTRECT (0x33330016, argc=9, layer, dstFrom x,y,w,h, dstTo x,y,w,h)
        # Note: in System-nnn, SETEFFECTRECT ALWAYS follows LOADDWQ (696:0 in 01.spt),
        # so retroactively patch the just-emitted OP_CHAR for this layer!
        if sub_lo == 0x0016 and len(w) >= 13:
            lr_idx = w[4]
            to_x = struct.unpack("<i", struct.pack("<I", w[9]))[0]
            to_y = struct.unpack("<i", struct.pack("<I", w[10]))[0]
            layer_rect_xy[lr_idx] = (to_x, to_y)
            cidx = last_char_leaf_idx.get(lr_idx)
            if cidx is not None and cidx < len(leaf_buf) and leaf_buf[cidx][0] == OP_CHAR:
                op_c, args_c = leaf_buf[cidx]
                if len(args_c) >= 4:
                    leaf_buf[cidx] = (op_c, [args_c[0], st.intern(str(to_x)), st.intern(str(to_y)), args_c[3]])
            return

        # Screen FX & transitions (0x33330013, argc, layer, mode, ...)
        if sub_lo == 0x0013 and len(w) >= 6:
            argc = w[3]
            fx_layer = w[4]
            mode = w[5]
            if argc == 6 and mode == 54 and len(w) >= 10:
                # EFFECT_FILL (persistent solid fill)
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
            elif mode == 11 and len(w) >= 10:
                # EFFECT_FADEOUT (fade toward RGB color)
                frames = max(6, min(90, w[6]))
                ms = str(frames * 16)
                cr, cg, cb = w[7] & 0xFF, w[8] & 0xFF, w[9] & 0xFF
                if cr == 0 and cg == 0 and cb == 0:
                    emit_leaf(OP_BLACKOUT, ms)
                else:
                    emit_leaf(OP_FLASH, "red" if cr > cg + 40 else "white", ms)
                stats["fx"] += 1
            elif mode == 10:
                # EFFECT_FADEIN fades FROM color TO visible scene (never erase to black!).
                return
            elif mode == 17 and len(w) >= 12:
                # EFFECT_FLASH (real strobe/screen flash: [frames, onTime, offTime, R, G, B])
                frames = max(6, min(90, w[6]))
                cr, cg, cb = w[9] & 0xFF, w[10] & 0xFF, w[11] & 0xFF
                if cr <= 20 and cg <= 20 and cb <= 20:
                    # Dark flash/blink in PC script -> subtle dark fade (never a blinding white flash!)
                    emit_leaf(OP_TRANSITION, "fade", str(min(480, frames * 16)))
                else:
                    emit_leaf(OP_FLASH, "red" if cr > cg + 40 else "white", str(frames * 16))
                stats["fx"] += 1
            elif mode == 20 and len(w) >= 10:
                # EFFECT_LIGHT (additive screen glow)
                frames = max(8, min(90, w[6]))
                cr, cg, cb = w[7] & 0xFF, w[8] & 0xFF, w[9] & 0xFF
                emit_leaf(OP_FLASH, "red" if cr > cg + 40 else "white", str(frames * 16))
                stats["fx"] += 1
            elif mode == 8:
                # EFFECT_TRANS (static layer alpha %, NOT screen shake!)
                return
            elif mode == 100 and len(w) >= 9:
                # EFFECT_HAIKEIYURE (THE REAL SCREEN SHAKE: [frames, ampX, ampY, spdX, spdY, ...])
                frames = max(8, min(120, w[6]))
                ax = abs(struct.unpack("<i", struct.pack("<I", w[7]))[0])
                ay = abs(struct.unpack("<i", struct.pack("<I", w[8]))[0])
                amp = max(2, min(14, max(ax, ay) // 2))
                emit_leaf(OP_SHAKE, str(amp), str(frames * 16))
                stats["fx"] += 1
            elif mode == 52 and len(w) >= 7:
                # EFFECT_MOVE -> smooth fade transition (real fade in vn_render.cpp, no mosaic!)
                frames = max(10, min(90, w[6]))
                emit_leaf(OP_TRANSITION, "fade", str(frames * 16))
                stats["fx"] += 1
            elif mode == 65 and len(w) >= 13 and fx_layer <= 2:
                # EFFECT_STRETCHBLT: para[3]=w[9]=xEnd, para[5]=w[11]=xStart (fixed swap!)
                frames = max(8, min(180, w[6]))
                sx_end = max(60, min(200, w[9]))
                sx_start = max(60, min(200, w[11]))
                if sx_start != sx_end:
                    emit_leaf(OP_ZOOM, str(sx_start), str(sx_end), str(frames * 16))
                    stats["fx"] += 1
            elif mode == 66:
                # EFFECT_BUFFER: hidden preload into buffer layer — drop any just-emitted OP_CG on this layer!
                bidx = last_bg_leaf_idx.pop(fx_layer, None)
                if bidx is not None and bidx < len(leaf_buf) and leaf_buf[bidx][0] == OP_CG:
                    leaf_buf[bidx] = (OP_CLEAR_CHAR, [st.intern("__noop__")])
                    # Remove the sentinel cleanly
                    leaf_buf.pop(bidx)
                    # Adjust tracked indices after pop
                    for k_l, v_i in list(last_char_leaf_idx.items()):
                        if v_i > bidx:
                            last_char_leaf_idx[k_l] = v_i - 1
                    for k_l, v_i in list(last_bg_leaf_idx.items()):
                        if v_i > bidx:
                            last_bg_leaf_idx[k_l] = v_i - 1
                return
            elif mode == 55:
                # EFFECT_OLDFILM -> warm sepia film tone
                emit_leaf(OP_TONE, "sepia")
                tone_active = True
                stats["fx"] += 1
            elif mode == 0 and tone_active and fx_layer in (5, 6):
                # Clearing EFFECT_OLDFILM layer restores normal color tone.
                emit_leaf(OP_TONE, "none")
                tone_active = False
                return
            elif mode == 29 and len(w) >= 7:
                # EFFECT_SUNA -> static/noise transition
                emit_leaf(OP_TRANSITION, "noise", "420")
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
                    # Skip sky cloud strips (bgk*) on secondary layers (EFFECT_CLOUD) so they never replace BG!
                    if layer >= 1 and low.startswith("bgk"):
                        return
                    if tone_active and low.startswith("bg") and not low.startswith("bgop"):
                        emit_leaf(OP_TONE, "none")
                        tone_active = False
                    emit_leaf(OP_CLEAR_CHAR, "")
                    layer_char_id.clear()
                    last_char_leaf_idx.clear()
                    emit_leaf(OP_CG, low)
                    last_bg_leaf_idx[layer] = len(leaf_buf) - 1
                    stats["bgs"] += 1
                elif low in known_cgs:
                    emit_leaf(OP_CLEAR_CHAR, "")
                    layer_char_id.clear()
                    last_char_leaf_idx.clear()
                    emit_leaf(OP_CG, low)
                    last_bg_leaf_idx[layer] = len(leaf_buf) - 1
                    stats["cgs"] += 1
                elif low in char_map and (re.match(r"^ta\d{2}", low) or re.match(r"^taopmes\d+", low)):
                    # Standing sprites (ta01..ta20*) + prologue caption overlays (taopmes01..13, order=12).
                    astem = char_map[low]
                    ord_val = 12 if low.startswith("taopmes") else max(1, min(4, layer))
                    emit_leaf(OP_CHAR, astem, "0", "0", str(ord_val))
                    last_char_leaf_idx[layer] = len(leaf_buf) - 1
                    layer_char_id[layer] = astem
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

    if init_vars:
        # Only initialize System-nnn constants if not yet set (safe on direct chapter jump).
        guard_idx = emit_ctrl(OP_IF, "rpn:v12c,0,==", "0")
        for spec in init_vars:
            emit_ctrl(OP_SET_VAR, spec)
        ops[guard_idx] = (OP_IF, [st.intern("rpn:v12c,0,=="), st.intern(str(len(ops)))])

    if use_story_vm:
        def compile_range(i0: int, i1: int, stack: Set[int], in_case: bool = False) -> None:
            p = i0
            while p < i1:
                _, w = ins[p]
                cmd = w[1] & 0xFFFF
                sub = w[2] if len(w) > 2 else 0

                if cmd == 2 and sub == 0x55560007:
                    # RETURN from current CALL_STORY block
                    break

                if cmd == 2 and sub == 0x55560006:
                    # NEXT: exit this entire SPT script immediately (e.g. op1 CASE 2 "Skip" & end of story[2])
                    if len(stack) > 1 or in_case:
                        next_jumps.append(emit_ctrl(OP_JUMP, "0"))
                    break

                if cmd == 2 and sub == 0x5556000B:
                    # EXIT (real route / bad end termination)
                    emit_ctrl(OP_END)
                    p += 1
                    continue

                if cmd == 2 and sub == 0x55560015 and len(w) >= 4:
                    # SCRIPTJUMP(str_idx) -> jump to target scenario (e.g. yuka, yamiko, yuka2)
                    si = w[3]
                    if 0 <= si < len(strs):
                        tgt = strs[si].strip().lower()
                        if tgt:
                            emit_ctrl(OP_CHANGE, f"cl_{tgt}")
                    p += 1
                    continue

                if cmd == 2 and sub == 0x55560016:
                    # SUBSCRIPT (e.g. _staff credits): skip cleanly until staff scenario is compiled
                    p += 1
                    continue

                if cmd == 2 and sub == 0x55560009 and len(w) >= 4:
                    # CALL_STORY(story_id)
                    sid = w[3]
                    if 0 <= sid < len(story_ranges) and sid not in stack and len(stack) < 8:
                        s0, s1 = story_ranges[sid]
                        if s1 > s0:
                            compile_range(s0, s1, stack | {sid}, in_case=False)
                    p += 1
                    continue

                if cmd == 5:
                    spec = _compile_assign_rpn(w)
                    if spec is not None:
                        emit_ctrl(OP_SET_VAR, spec)
                    p += 1
                    continue

                if cmd == 6 and sub == 0x22220006 and len(w) >= 5:
                    # SELECT(cnt, [prompt?,] opt_0..opt_{cnt-1}, ...) followed by CASE 1..cnt { ... }
                    cnt = min(w[3], len(w) - 4, 8)
                    nargs = len(w) - 4
                    opt_start = 5 if nargs >= cnt + 5 else 4
                    opts = [clean_str(strs[w[opt_start + j]]) for j in range(cnt)
                            if opt_start + j < len(w) and 0 <= w[opt_start + j] < len(strs)]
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
                    branches: List[Tuple[Optional[str], int, int]] = []
                    else_range: Optional[Tuple[int, int]] = None
                    q = p
                    while q < i1:
                        _, qw = ins[q]
                        qcmd, qsub = qw[1] & 0xFFFF, qw[2] if len(qw) > 2 else 0
                        if qcmd == 2 and qsub in (0x55560002, 0x55560003) and (q == p or qsub == 0x55560003):
                            cond_expr = _compile_if_rpn(qw)
                            q += 1
                            if q < i1 and (ins[q][1][1] & 0xFFFF) == 2 and len(ins[q][1]) > 2 and ins[q][1][2] == 0xA000007B:
                                close_q = find_matching_brace(q, i1)
                                branches.append((cond_expr, q + 1, close_q))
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

                    if any(ce is not None for ce, _, _ in branches):
                        end_jumps: List[int] = []
                        for cond_expr, b0, b1 in branches:
                            if cond_expr is None:
                                continue
                            if_idx = emit_ctrl(OP_IF, cond_expr, "0")
                            compile_range(b0, b1, stack, in_case=in_case)
                            end_jumps.append(emit_ctrl(OP_JUMP, "0"))
                            ops[if_idx] = (OP_IF, [st.intern(cond_expr), st.intern(str(len(ops)))])
                        if else_range is not None:
                            compile_range(else_range[0], else_range[1], stack, in_case=in_case)
                        flush_leaf()
                        end_pc = len(ops)
                        for j_idx in end_jumps:
                            ops[j_idx] = (OP_JUMP, [st.intern(str(end_pc))])
                    else:
                        if else_range is not None:
                            compile_range(else_range[0], else_range[1], stack, in_case=in_case)
                    p = q
                    continue

                emit_media_or_msg(w)
                p += 1

        s0, s1 = story_ranges[0]
        compile_range(s0, s1, {0})
        flush_leaf()
        end_script_pc = len(ops)
        for nj in next_jumps:
            ops[nj] = (OP_JUMP, [st.intern(str(end_script_pc))])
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
    if append_ops:
        for aop in append_ops:
            emit_ctrl(int(aop[0]), *aop[1:])
    elif next_scenario:
        emit_ctrl(OP_CHANGE, next_scenario)
    ops = _dedup_visual_waits(ops, st)
    return ops, st, stats
