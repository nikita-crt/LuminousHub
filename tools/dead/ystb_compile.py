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
OP_ADD_SELECT = 16
OP_START_SELECT = 17
OP_IF = 20
OP_JUMP = 21
OP_CAMERA = 27
OP_ZOOM = 29
OP_FADE_IN = 32
OP_SHAKE = 33

# Repeating 4-byte XOR key verified from 0x00 padding alignment in Dead Days YSTB v555.
YSTB_KEY = bytes([0x51, 0x24, 0x1E, 0x25])

SPEAKER_RE = re.compile(r'^([^:\r\n]{1,40}?):\s*(.+)$')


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
        .replace("\u2014", "—")
        .replace("==", "—")
        .replace("--", "—")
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


def parse_yslb(raw: bytes) -> Dict[str, Tuple[str, int]]:
    """Parse YU-RIS ysl.ybn (YSLB) label table -> {label_lower: (yst_stem, cmd_idx)}."""
    out: Dict[str, Tuple[str, int]] = {}
    if len(raw) < 1040 or raw[:4] != b"YSLB":
        return out
    cnt = struct.unpack_from("<I", raw, 8)[0]
    pos = 16 + 256 * 4
    for _ in range(cnt):
        if pos + 1 > len(raw):
            break
        nlen = raw[pos]
        pos += 1
        if pos + nlen + 12 > len(raw):
            break
        lname = raw[pos : pos + nlen].decode("cp932", errors="replace")
        pos += nlen
        _lhash, cmd_idx, scr_id, _p1, _p2 = struct.unpack_from("<IIHBB", raw, pos)
        pos += 12
        out[lname.lower()] = (f"yst{scr_id:05d}", cmd_idx)
    return out


def compile_ystb(
    raw: bytes,
    known_bgs: set[str],
    known_chars: set[str],
    known_bgm: set[str],
    known_se: set[str],
    known_voices: set[str],
    next_scenario: Optional[str] = None,
    cur_stem: str = "",
    label_map: Optional[Dict[str, Tuple[str, int]]] = None,
    valid_scenarios: Optional[set[str]] = None,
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
    stats = {"lines": 0, "voices": 0, "bgs": 0, "chars": 0, "bgm": 0, "se": 0, "choices": 0, "fx": 0}
    pending_voice = ""
    pending_sel_targets: List[str] = []
    hitret_id = 1
    last_scene_label = ""
    sp_has_bg = False
    sp_x_cur = 0
    sp_y_cur = 0
    last_shake_inst = -99
    inst_to_op: Dict[int, int] = {}
    pending_jumps: List[Tuple[int, int]] = []
    inline_branch_starts: set[int] = set()
    inline_merge_targets: set[int] = set()
    in_inline_choice_branch = False
    apos = 0

    def emit(op: int, *args: str) -> int:
        idx_o = len(ops)
        ops.append((op, [st.intern(str(a)) for a in args]))
        return idx_o

    for i in range(inst):
        inst_to_op[i] = len(ops)
        if i in inline_branch_starts:
            in_inline_choice_branch = True
        elif i in inline_merge_targets:
            in_inline_choice_branch = False

        op, nargs = cmd[i * 4], cmd[i * 4 + 1]
        vals: List[Tuple[Optional[str], Optional[int]]] = []
        for _ in range(nargs):
            if apos + 12 > len(arg):
                break
            _aid, _at, al, ao = struct.unpack_from("<HHII", arg, apos)
            apos += 12
            v = res[ao : ao + al] if ao + al <= len(res) else b""
            vals.append(_decode_arg_val(v))

        # YSTB v555 GOTO (op=42) inside inline choice branches.
        if op == 42 and in_inline_choice_branch and label_map and len(vals) == 1 and vals[0][0]:
            tgt_lbl = clean_str(vals[0][0]).lower()
            hit = label_map.get(tgt_lbl)
            if hit:
                t_stem, t_cmd = hit
                if t_stem == cur_stem and t_cmd > i:
                    j_idx = emit(OP_JUMP, "0")
                    pending_jumps.append((j_idx, t_cmd))
                    inline_merge_targets.add(t_cmd)
                elif t_stem != cur_stem and (valid_scenarios is None or t_stem in valid_scenarios):
                    emit(OP_CHANGE, t_stem)

        # YSTB v555 macro call (op=43).
        elif op == 43 and vals and vals[0][0]:
            macro = vals[0][0]
            if macro in ("MAC.BG", "MAC.EV") and len(vals) >= 2 and vals[1][0] is not None:
                img = Path(vals[1][0].replace("\\", "/")).stem.lower()
                if img in ("black", ""):
                    emit(OP_CLEAR_CHAR, "")
                    emit(OP_BLACKOUT, "450")
                    sp_has_bg = False
                elif img == "white":
                    emit(OP_FLASH, "white", "320")
                elif img in known_bgs:
                    if macro == "MAC.EV":
                        emit(OP_CLEAR_CHAR, "")
                    emit(OP_CG, img)
                    stats["bgs"] += 1
                    sp_has_bg = True
                    sp_x_cur = 0
                    sp_y_cur = 0
            elif macro == "es.SP.CG.SET" and len(vals) >= 3 and vals[2][0]:
                norm_cg = vals[2][0].replace("\\", "/").lower()
                # Skip transparent curved eyelid/transition masks (e.g. tip/xxx01, tip/xxx02) so they
                # never render as opaque white/grey semicircles over black screens.
                if "tip/xxx" in norm_cg:
                    continue
                stem = Path(norm_cg).stem.lower()
                if stem in known_bgs:
                    emit(OP_CLEAR_CHAR, "")
                    emit(OP_CG, stem)
                    stats["bgs"] += 1
                    sp_has_bg = True
                    sp_x_cur = 0
                    sp_y_cur = 0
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
                elif chan == 21 and (not known_voices or snd in known_voices):
                    pending_voice = snd
            elif macro == "MAC.FLASH":
                emit(OP_FLASH, "white", "220")
                stats["fx"] += 1
            elif macro == "MAC.FOUT":
                emit(OP_CLEAR_CHAR, "")
                emit(OP_BLACKOUT, "450")
                sp_has_bg = False
            elif macro == "MAC.FIN":
                emit(OP_FADE_IN, "450")
                stats["fx"] += 1
            elif macro == "es.SP.Z.SET" and len(vals) >= 3 and vals[2][1] is not None:
                z_raw = vals[2][1]
                z_ms = vals[3][1] if len(vals) >= 4 and vals[3][1] is not None else 400
                if 100 <= z_raw <= 400:
                    # Dead Days baseline z=200 (100%). Clamp >=100% so zoom-out never leaves black borders.
                    pct = max(100, min(160, round(z_raw * 100 / 200)))
                    emit(OP_ZOOM, str(pct), str(max(0, z_ms)))
                    stats["fx"] += 1
            elif macro == "es.SP.X.SET" and sp_has_bg and len(vals) >= 4:
                x_val = vals[2][1]
                dur_ms = vals[3][1] or 0
                if x_val is not None:
                    nx = max(-240, min(240, x_val))
                    if dur_ms > 0 and nx != sp_x_cur:
                        emit(OP_CAMERA, str(nx), str(sp_y_cur), str(min(dur_ms, 12000)))
                        stats["fx"] += 1
                    sp_x_cur = nx
            elif macro == "es.SP.Y.SET" and sp_has_bg and len(vals) >= 4:
                y_val = vals[2][1]
                dur_ms = vals[3][1] or 0
                if y_val is not None:
                    ny = max(-180, min(180, y_val))
                    if dur_ms > 0 and ny != sp_y_cur:
                        emit(OP_CAMERA, str(sp_x_cur), str(ny), str(min(dur_ms, 12000)))
                        stats["fx"] += 1
                    sp_y_cur = ny
            elif macro in ("es.SP.QX.SET", "es.SP.QY.SET") and len(vals) >= 3:
                amp = vals[1][1]
                dur_ms = vals[2][1]
                if amp is not None and amp > 0 and dur_ms is not None and dur_ms > 0 and i - last_shake_inst > 2:
                    emit(OP_SHAKE, str(max(2, min(14, round(amp * 0.55)))), str(max(120, min(2200, dur_ms))))
                    last_shake_inst = i
                    stats["fx"] += 1
            elif macro == "MAC.BG.CMXYZ" and len(vals) >= 4:
                cx = vals[1][1] if vals[1][1] is not None else 0
                cy = vals[2][1] if vals[2][1] is not None else 0
                emit(OP_CAMERA, str(cx), str(cy), "450")
                stats["fx"] += 1
            elif macro == "ES.SEL.GO":
                pending_sel_targets = [
                    clean_str(v[0]) if v[0] else "" for v in vals[1:11]
                ]
            elif macro == "ES.SEL.SET":
                pairs: List[Tuple[str, str]] = []
                for idx_c, v in enumerate(vals[1:11]):
                    opt = clean_str(v[0]) if v[0] else ""
                    if opt in ("", "''", '""'):
                        continue
                    hint = pending_sel_targets[idx_c] if idx_c < len(pending_sel_targets) else ""
                    pairs.append((opt, hint))
                pending_sel_targets = []
                if pairs:
                    for opt, hint in pairs:
                        emit(OP_ADD_SELECT, opt, hint)
                    emit(OP_START_SELECT, "")
                    stats["choices"] += 1
                    if label_map:
                        resolved: List[Tuple[int, str, int]] = []
                        for k_sel, (_opt, hint) in enumerate(pairs, 1):
                            hit = label_map.get(hint.lower()) if hint else None
                            if hit and (hit[0] == cur_stem or valid_scenarios is None or hit[0] in valid_scenarios):
                                resolved.append((k_sel, hit[0], hit[1]))
                        if resolved:
                            for k_sel, t_stem, t_cmd in resolved:
                                if_idx = emit(OP_IF, f"ChkSelect({k_sel})", "0")
                                if t_stem == cur_stem:
                                    inline_branch_starts.add(t_cmd)
                                    j_idx = emit(OP_JUMP, "0")
                                    pending_jumps.append((j_idx, t_cmd))
                                else:
                                    emit(OP_CHANGE, t_stem)
                                ops[if_idx] = (OP_IF, [st.intern(f"ChkSelect({k_sel})"), st.intern(str(len(ops)))])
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
            if ms and (line.startswith('"') or "\uff0f" in ms.group(1) or ms.group(1).strip().startswith("?") or ms.group(2).strip().startswith(('"', "'", "("))):
                raw_sp = ms.group(1).strip()
                # YU-RIS Dead Days uses "DisplayName／InternalName:dialogue" (spoiler-free PC display name).
                if "\uff0f" in raw_sp:
                    speaker = raw_sp.split("\uff0f", 1)[0].strip()
                elif len(raw_sp) <= 28 and re.match(r"^[?\uff1fA-Za-z][?\uff1fA-Za-z0-9 .'\-/]*$", raw_sp):
                    speaker = raw_sp
                if speaker:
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

    for j_idx, t_cmd in pending_jumps:
        tgt_pc = inst_to_op.get(t_cmd, len(ops))
        ops[j_idx] = (OP_JUMP, [st.intern(str(tgt_pc))])

    if next_scenario:
        emit(OP_CHANGE, next_scenario)

    stats["scene_label"] = last_scene_label
    return ops, st, stats
