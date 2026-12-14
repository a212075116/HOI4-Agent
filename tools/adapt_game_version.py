"""Automated HOI4 version adaptation, offline witness preflight, and profile generator.

Compresses HOI4 patch adaptation from ~65 minutes to <20 seconds of offline PE analysis
plus parallel live verification, with ZERO C++ edits or DLL recompilation needed for
minor 1.20.x patches (via data-driven `bindings/<sha256>.vprofile`).

Zero third-party dependencies (pure Python 3.11+ standard library).

Usage:
  # 1. Full adaptation from previous supported hoi4.exe -> new hoi4.exe:
  python tools/adapt_game_version.py --old-exe <old/hoi4.exe> --new-exe <new/hoi4.exe> --version 1.20.3.0 --write

  # 2. Fast ~2s offline witness & struct-offset preflight on an adapted hoi4.exe:
  python tools/adapt_game_version.py --verify-exe <hoi4.exe>
"""

from __future__ import annotations

import argparse
import bisect
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "src" / "plugin" / "adapter"
BINDINGS = ROOT / "bindings"

INC_1201_FILES = (
    "equipment_designer_binding.inc",
    "intelligence_agency_binding.inc",
    "invasion_and_paradrop_binding.inc",
    "market_and_aid_binding.inc",
    "occupation_and_dlc_binding.inc",
    "officer_and_mio_binding.inc",
    "peace_binding.inc",
    "plan1_combat_prod_binding.inc",
    "plan1_diplo_market_binding.inc",
    "plan1_navy_air_con_binding.inc",
    "test_fastsim_and_fixture.inc",
)

# Canonical 1.20.1.0 anchor RVAs for core hooks & layout probes
RVA1201_HOUR_TICK = 0x1E57E0
RVA1201_HOUR_GATE = 0x1E5C77
RVA1201_HOUR_ALARM = 0x204910
RVA1201_LOAD_TARGET = 0xE0F240
RVA1201_COMBAT_CTX_FN = 0x16742A0  # A1194(0x16700e0) in 1.20.1.0
RVA1201_COMBAT_CTX_T1 = 0x1481580  # A1194(0x147dc00) in 1.20.1.0
RVA1201_COMBAT_CTX_T2 = 0x120580   # A1194(0x120530) in 1.20.1.0
RVA1201_DESIGNER_INIT = 0x167C5F0  # CDivisionDesignerModel ctor caller / or kRva1201_TemplateDesignerCtor
RVA1201_EQ_COPY_CTOR = 0x10B4DF0   # CEquipmentVariant copy/init helper


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().lower()


class PEImage:
    """Minimal PE32+ x64 reader with .pdata and MSVC RTTI vtable indexing."""

    def __init__(self, path: Path) -> None:
        self.path = path.resolve()
        self.data = self.path.read_bytes()
        self.sha256 = sha256_bytes(self.data)
        e_lfanew = struct.unpack_from("<I", self.data, 0x3C)[0]
        if self.data[e_lfanew : e_lfanew + 4] != b"PE\x00\x00":
            raise ValueError(f"INVALID_PE_SIGNATURE:{path}")
        self.num_sections = struct.unpack_from("<H", self.data, e_lfanew + 6)[0]
        opt_size = struct.unpack_from("<H", self.data, e_lfanew + 20)[0]
        opt_off = e_lfanew + 24
        magic = struct.unpack_from("<H", self.data, opt_off)[0]
        if magic != 0x20B:
            raise ValueError(f"NOT_PE32PLUS:{path}")
        self.image_base = struct.unpack_from("<Q", self.data, opt_off + 24)[0]
        self.image_size = struct.unpack_from("<I", self.data, opt_off + 56)[0]
        self.sections: list[dict] = []
        sec_off = opt_off + opt_size
        for i in range(self.num_sections):
            o = sec_off + i * 40
            name = self.data[o : o + 8].rstrip(b"\x00").decode("latin1")
            vsize, vrva, rsize, roff = struct.unpack_from("<IIII", self.data, o + 8)
            chars = struct.unpack_from("<I", self.data, o + 36)[0]
            self.sections.append({
                "name": name,
                "vsize": vsize,
                "rva": vrva,
                "rsize": rsize,
                "roff": roff,
                "chars": chars,
                "mapped": max(vsize, rsize),
            })
        self.sec_by_name = {s["name"]: s for s in self.sections}
        self._build_pdata()
        self._build_rtti()

    def rva_to_off(self, rva: int) -> int | None:
        for s in self.sections:
            if s["rva"] <= rva < s["rva"] + s["rsize"]:
                return s["roff"] + (rva - s["rva"])
        return None

    def section_of(self, rva: int) -> dict | None:
        for s in self.sections:
            if s["rva"] <= rva < s["rva"] + s["mapped"]:
                return s
        return None

    def read_rva(self, rva: int, n: int) -> bytes | None:
        off = self.rva_to_off(rva)
        if off is None or off + n > len(self.data):
            return None
        return self.data[off : off + n]

    def is_exec(self, rva: int) -> bool:
        s = self.section_of(rva)
        return s is not None and bool(s["chars"] & 0x20000000)

    def is_writable(self, rva: int) -> bool:
        s = self.section_of(rva)
        return s is not None and bool(s["chars"] & 0x80000000)

    def _build_pdata(self) -> None:
        self.pdata: list[tuple[int, int]] = []
        self.pdata_by_begin: dict[int, int] = {}
        sec = self.sec_by_name.get(".pdata")
        if not sec:
            self.pdata_begins: list[int] = []
            return
        raw = self.data[sec["roff"] : sec["roff"] + sec["rsize"]]
        for off in range(0, len(raw) - 11, 12):
            b, e, _u = struct.unpack_from("<III", raw, off)
            if b == 0 and e == 0:
                break
            if e > b:
                self.pdata.append((b, e))
                self.pdata_by_begin[b] = e
        self.pdata.sort()
        self.pdata_begins = [x[0] for x in self.pdata]

    def find_pdata(self, rva: int) -> tuple[int, int] | None:
        idx = bisect.bisect_right(self.pdata_begins, rva) - 1
        if idx >= 0:
            b, e = self.pdata[idx]
            if b <= rva < e:
                return (b, e)
        return None

    def _build_rtti(self) -> None:
        self.rtti_by_key: dict[tuple[str, int], list[int]] = defaultdict(list)
        self.rtti_by_vt: dict[int, tuple[str, int]] = {}
        self.fn_to_vtslots: dict[int, list[tuple[int, int]]] = defaultdict(list)

        locators: dict[int, tuple[str, int]] = {}
        for s in self.sections:
            if s["chars"] & (0x80000000 | 0x20000000):
                continue
            raw = self.data[s["roff"] : s["roff"] + s["rsize"]]
            vrva = s["rva"]
            for i in range(0, len(raw) - 23, 4):
                sig, off_in_obj, cd_off, td_rva, chd_rva, self_rva = struct.unpack_from("<6I", raw, i)
                if sig != 1 or cd_off != 0 or self_rva != vrva + i:
                    continue
                if td_rva > 0x10000000 or chd_rva > 0x10000000:
                    continue
                td_off = self.rva_to_off(td_rva + 16)
                if td_off is None:
                    continue
                end = self.data.find(b"\x00", td_off, td_off + 256)
                if end < 0 or end - td_off < 5:
                    continue
                name_bytes = self.data[td_off:end]
                if not name_bytes.startswith(b".?A"):
                    continue
                try:
                    name = name_bytes.decode("ascii")
                except UnicodeDecodeError:
                    continue
                locators[self_rva] = (name, off_in_obj)

        ib = self.image_base
        for s in self.sections:
            if s["chars"] & (0x80000000 | 0x20000000):
                continue
            raw = self.data[s["roff"] : s["roff"] + s["rsize"]]
            vrva = s["rva"]
            for i in range(0, len(raw) - 15, 8):
                col_va, fn_va = struct.unpack_from("<QQ", raw, i)
                if col_va < ib or col_va - ib > 0xFFFFFFFF:
                    continue
                key = locators.get(col_va - ib)
                if key is None:
                    continue
                if fn_va < ib or fn_va - ib > 0xFFFFFFFF or not self.is_exec(fn_va - ib):
                    continue
                vt_rva = vrva + i + 8
                self.rtti_by_key[key].append(vt_rva)
                self.rtti_by_vt[vt_rva] = key
                for slot in range(128):
                    pos = i + 8 + slot * 8
                    if pos + 8 > len(raw):
                        break
                    sva = struct.unpack_from("<Q", raw, pos)[0]
                    if sva < ib or sva - ib > 0xFFFFFFFF or not self.is_exec(sva - ib):
                        break
                    self.fn_to_vtslots[sva - ib].append((vt_rva, slot))


LEGACY_PREFIXES = frozenset({0xF0, 0xF2, 0xF3, 0x2E, 0x36, 0x3E, 0x26, 0x64, 0x65, 0x66, 0x67})
HAS_MODRM_1B: set[int] = set()
for _r in (
    range(0x00, 0x04), range(0x08, 0x0C), range(0x10, 0x14), range(0x18, 0x1C),
    range(0x20, 0x24), range(0x28, 0x2C), range(0x30, 0x34), range(0x38, 0x3C),
    [0x63, 0x69, 0x6B], range(0x80, 0x90), [0xC0, 0xC1, 0xC4, 0xC5, 0xC6, 0xC7],
    [0xD0, 0xD1, 0xD2, 0xD3], range(0xD8, 0xE0), [0xF6, 0xF7, 0xFE, 0xFF],
):
    HAS_MODRM_1B.update(_r)

NO_MODRM_0F = frozenset({
    0x05, 0x06, 0x07, 0x08, 0x09, 0x0B, 0x0E,
    0x30, 0x31, 0x32, 0x33, 0x34, 0x35, 0x37,
    *range(0x80, 0x90), 0xA0, 0xA1, 0xA2, 0xA8, 0xA9, 0xAA, *range(0xC8, 0xD0),
})


def decode_insn_x64(buf: bytes, off: int, rva: int) -> tuple[int, int | None, int | None]:
    """Decode one x64 instruction; returns (length, rel32_offset_or_None, target_rva_or_None)."""
    n = len(buf)
    p = off
    has_66 = False
    rex = 0
    while p < n and buf[p] in LEGACY_PREFIXES:
        if buf[p] == 0x66:
            has_66 = True
        p += 1
    if p >= n:
        return 1, None, None

    if buf[p] in (0xC4, 0xC5) and p + 2 < n:
        if buf[p] == 0xC5:
            p += 2
            mm = 1
        else:
            mm = buf[p + 1] & 0x1F
            p += 3
        if p >= n:
            return 1, None, None
        op = buf[p]
        p += 1
        if p >= n:
            return max(1, p - off), None, None
        modrm = buf[p]
        p += 1
        mod = (modrm >> 6) & 3
        rm = modrm & 7
        rel_off = None
        if mod != 3 and rm == 4 and p < n:
            sib = buf[p]
            p += 1
            if mod == 0 and (sib & 7) == 5:
                p += 4
        elif mod == 0 and rm == 5:
            rel_off = p - off
            p += 4
        if mod == 1:
            p += 1
        elif mod == 2:
            p += 4
        if mm == 3 or op in (0xC2, 0xC4, 0xC5, 0xC6, 0x70, 0x71, 0x72, 0x73):
            p += 1
        length = min(max(1, p - off), n - off)
        target = None
        if rel_off is not None and off + rel_off + 4 <= n:
            disp = struct.unpack_from("<i", buf, off + rel_off)[0]
            target = rva + length + disp
        return length, rel_off, target

    if 0x40 <= buf[p] <= 0x4F:
        rex = buf[p]
        p += 1
        if p >= n:
            return 1, None, None

    rex_w = bool(rex & 8)
    op = buf[p]
    p += 1

    if op in (0xE8, 0xE9):
        if p + 4 <= n:
            rel_off = p - off
            disp = struct.unpack_from("<i", buf, p)[0]
            length = (p + 4) - off
            return length, rel_off, rva + length + disp
        return max(1, n - off), None, None

    if op == 0x0F:
        if p >= n:
            return p - off, None, None
        op2 = buf[p]
        p += 1
        if 0x80 <= op2 <= 0x8F:
            if p + 4 <= n:
                rel_off = p - off
                disp = struct.unpack_from("<i", buf, p)[0]
                length = (p + 4) - off
                return length, rel_off, rva + length + disp
            return max(1, n - off), None, None
        imm_size = 0
        if op2 in (0x38, 0x3A):
            if p >= n:
                return p - off, None, None
            p += 1
            if op2 == 0x3A:
                imm_size = 1
            has_modrm = True
        else:
            has_modrm = op2 not in NO_MODRM_0F
            if op2 in (0x70, 0x71, 0x72, 0x73, 0xA4, 0xAC, 0xBA, 0xC2, 0xC4, 0xC5, 0xC6):
                imm_size = 1
        rel_off = None
        if has_modrm and p < n:
            modrm = buf[p]
            p += 1
            mod = (modrm >> 6) & 3
            rm = modrm & 7
            if mod != 3 and rm == 4 and p < n:
                sib = buf[p]
                p += 1
                if mod == 0 and (sib & 7) == 5:
                    p += 4
            elif mod == 0 and rm == 5:
                rel_off = p - off
                p += 4
            if mod == 1:
                p += 1
            elif mod == 2:
                p += 4
        p += imm_size
        length = min(max(1, p - off), n - off)
        target = None
        if rel_off is not None and off + rel_off + 4 <= n:
            disp = struct.unpack_from("<i", buf, off + rel_off)[0]
            target = rva + length + disp
        return length, rel_off, target

    rel_off = None
    reg_field = 0
    if op in HAS_MODRM_1B:
        if p < n:
            modrm = buf[p]
            p += 1
            mod = (modrm >> 6) & 3
            reg_field = (modrm >> 3) & 7
            rm = modrm & 7
            if mod != 3 and rm == 4 and p < n:
                sib = buf[p]
                p += 1
                if mod == 0 and (sib & 7) == 5:
                    p += 4
            elif mod == 0 and rm == 5:
                rel_off = p - off
                p += 4
            if mod == 1:
                p += 1
            elif mod == 2:
                p += 4
        if op in (0x6B, 0x80, 0x82, 0x83, 0xC0, 0xC1, 0xC6):
            p += 1
        elif op in (0x69, 0x81, 0xC7):
            p += 2 if (has_66 and not rex_w) else 4
        elif op == 0xF6 and reg_field in (0, 1):
            p += 1
        elif op == 0xF7 and reg_field in (0, 1):
            p += 2 if (has_66 and not rex_w) else 4
    else:
        if op in (0x04, 0x0C, 0x14, 0x1C, 0x24, 0x2C, 0x34, 0x3C, 0x6A, 0xA8, 0xCD, 0xE4, 0xE5, 0xE6, 0xE7, 0xEB) or (0x70 <= op <= 0x7F) or (0xE0 <= op <= 0xE3) or (0xB0 <= op <= 0xB7):
            p += 1
        elif op in (0xC2, 0xCA):
            p += 2
        elif op == 0xC8:
            p += 3
        elif op in (0x05, 0x0D, 0x15, 0x1D, 0x25, 0x2D, 0x35, 0x3D, 0x68, 0xA9):
            p += 2 if (has_66 and not rex_w) else 4
        elif 0xB8 <= op <= 0xBF:
            p += 8 if rex_w else (2 if has_66 else 4)
        elif op in (0xA0, 0xA1, 0xA2, 0xA3):
            p += 8

    length = min(max(1, p - off), n - off)
    target = None
    if rel_off is not None and off + rel_off + 4 <= n:
        disp = struct.unpack_from("<i", buf, off + rel_off)[0]
        target = rva + length + disp
    return length, rel_off, target


def normalize_code(
    buf: bytes,
    start_rva: int,
    max_bytes: int = 2048,
    *,
    mask_disp32: bool = False,
) -> tuple[bytes, list[tuple[int, int]]]:
    """Mask 4-byte RIP-relative displacements (and optionally ModRM mod=2 struct disp32)."""
    limit = min(len(buf), max_bytes)
    out = bytearray(buf[:limit])
    refs: list[tuple[int, int]] = []
    off = 0
    while off < limit:
        length, rel_off, target = decode_insn_x64(buf, off, start_rva + off)
        if length <= 0 or off + length > limit:
            break
        if rel_off is not None and off + rel_off + 4 <= limit:
            out[off + rel_off : off + rel_off + 4] = b"\x00\x00\x00\x00"
            if target is not None:
                refs.append((off, target))
        elif mask_disp32 and length >= 6:
            # Mask 4-byte ModRM mod=2 displacement (used ONLY as Pass-4 struct-shift fallback)
            p = off
            while p < off + length and buf[p] in LEGACY_PREFIXES:
                p += 1
            if p < off + length and 0x40 <= buf[p] <= 0x4F:
                p += 1
            if p < off + length:
                op = buf[p]
                p += 1
                if op == 0x0F and p < off + length:
                    op2 = buf[p]
                    p += 1
                    if op2 in (0x38, 0x3A) and p < off + length:
                        p += 1
                    has_m = op2 not in NO_MODRM_0F
                else:
                    has_m = op in HAS_MODRM_1B
                if has_m and p < off + length:
                    modrm = buf[p]
                    p += 1
                    mod = (modrm >> 6) & 3
                    rm = modrm & 7
                    if mod != 3 and rm == 4 and p < off + length:
                        p += 1
                    if mod == 2 and p + 4 <= off + length:
                        out[p : p + 4] = b"\x00\x00\x00\x00"
        off += length
    return bytes(out[:off]), refs


def leaf_func_bytes(pe: PEImage, rva: int, max_len: int = 128) -> bytes:
    raw = pe.read_rva(rva, max_len)
    if not raw:
        return b""
    for i in range(8, len(raw) - 1):
        if raw[i] == 0xCC and raw[i + 1] == 0xCC:
            return raw[:i]
    return raw[:64]


def load_rva_map_header(path: Path) -> dict[int, int]:
    out: dict[int, int] = {}
    for m in re.finditer(r"\{\s*(0x[0-9a-fA-F]+)u\s*,\s*(0x[0-9a-fA-F]+)u\s*\}", path.read_text(encoding="ascii")):
        out[int(m.group(1), 16)] = int(m.group(2), 16)
    return out


def collect_canonical_1201_rvas() -> dict[int, list[str]]:
    """Collect all canonical 1.20.1.0 RVAs referenced by adapter headers and .inc files."""
    sources: dict[int, list[str]] = defaultdict(list)

    for r1194, r1201 in load_rva_map_header(ADAPTER / "rva_map_1201.h").items():
        sources[r1201].append(f"rva_map_1201(1194=0x{r1194:x})")

    txt = (ADAPTER / "offsets_1201.h").read_text(encoding="ascii")
    for m in re.finditer(r"^\s*static\s+const\s+unsigned\s+(kRva1201_[A-Za-z0-9_]+)\s*=\s*(0x[0-9a-fA-F]+)u\s*;", txt, re.MULTILINE):
        sources[int(m.group(2), 16)].append(f"offsets_1201:{m.group(1)}")

    for fn in INC_1201_FILES:
        raw_txt = (ADAPTER / fn).read_text(encoding="ascii")
        for i, line in enumerate(raw_txt.splitlines(), 1):
            code = line.split("//")[0]
            for m in re.finditer(r"A1201\(\s*0x([0-9a-fA-F]{5,7})u?\s*\)", code):
                sources[int(m.group(1), 16)].append(f"{fn}:{i}")

    for fn, tbl in (("event_new_witness.h", "g_eventNewWitnesses1201"), ("ui_popup_witness.h", "g_uiPopupWitnesses1201")):
        t = (ADAPTER / fn).read_text(encoding="ascii")
        pos = t.index(tbl)
        end = t.index("};", pos)
        for line in t[pos:end].splitlines():
            m = re.match(r"\s*\{\s*(0x[0-9a-fA-F]+)\s*,", line)
            if m:
                r1201 = int(m.group(1), 16)
                if r1201 >= 0x1000:
                    sources[r1201].append(f"{fn}:{tbl}")

    for label, r1201 in (
        ("AgentHourTick", RVA1201_HOUR_TICK),
        ("AgentHourGate", RVA1201_HOUR_GATE),
        ("AgentHourAlarm", RVA1201_HOUR_ALARM),
        ("AgentLoadTarget", RVA1201_LOAD_TARGET),
    ):
        sources[r1201].append(f"agent_version.h:{label}")

    return dict(sources)


def parse_kv_file(path: Path) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for line in path.read_text(encoding="ascii").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        k, v = s.split("=", 1)
        rows.append((k.strip(), v.strip()))
    return rows


def load_profile_file(path: Path) -> dict:
    """Parse a bindings/<sha>.vprofile into a structured dict."""
    rows = dict(parse_kv_file(path))
    rva_map: dict[int, int] = {}
    ev_w: dict[int, tuple[int, bytes]] = {}
    ui_w: dict[int, tuple[int, bytes]] = {}
    for k, v in rows.items():
        if k.startswith("rva."):
            rva_map[int(k[4:], 0)] = int(v, 0)
        elif k.startswith("event_witness."):
            r_s, hx = v.split(":", 1)
            ev_w[int(k[14:])] = (int(r_s, 0), bytes.fromhex(hx))
        elif k.startswith("ui_witness."):
            r_s, hx = v.split(":", 1)
            ui_w[int(k[11:])] = (int(r_s, 0), bytes.fromhex(hx))
    return {
        "meta": {k: v for k, v in rows.items() if not k.startswith(("rva.", "event_witness.", "ui_witness."))},
        "rva_map": rva_map,
        "event_witness": [ev_w[i] for i in sorted(ev_w)],
        "ui_witness": [ui_w[i] for i in sorted(ui_w)],
    }


def resolve_base_1201_to_old(pe_old: PEImage) -> dict[int, int]:
    """Return canonical 1.20.1.0 -> old_exe RVA map using existing profile or compiled headers."""
    # Check compiled-in known hashes first
    hdr = (ADAPTER / "agent_version.h").read_text(encoding="ascii")
    m1201 = re.search(r'#define\s+AGENT_VERSION_1201\s+"([0-9a-fA-F]{64})"', hdr)
    m1202 = re.search(r'#define\s+AGENT_VERSION_1202\s+"([0-9a-fA-F]{64})"', hdr)
    prof = BINDINGS / f"{pe_old.sha256}.vprofile"
    if prof.is_file():
        return load_profile_file(prof)["rva_map"]
    if m1201 and pe_old.sha256 == m1201.group(1).lower():
        return {r: r for r in collect_canonical_1201_rvas()}
    if m1202 and pe_old.sha256 == m1202.group(1).lower():
        return load_rva_map_header(ADAPTER / "rva_map_1202.h")
    raise ValueError(f"OLD_EXE_NOT_KNOWN_BASELINE:{pe_old.sha256}")


def build_text_call_xrefs(pe: PEImage, targets: set[int]) -> dict[int, list[tuple[int, int]]]:
    res: dict[int, list[tuple[int, int]]] = defaultdict(list)
    sec = pe.sec_by_name[".text"]
    raw = pe.data[sec["roff"] : sec["roff"] + sec["rsize"]]
    base_rva = sec["rva"]
    for b, e in pe.pdata:
        if b < base_rva or e > base_rva + len(raw):
            continue
        flen = min(e - b, 65536)
        fbuf = raw[b - base_rva : b - base_rva + flen]
        off = 0
        while off < flen:
            length, _rel_off, target = decode_insn_x64(fbuf, off, b + off)
            if length <= 0 or off + length > flen:
                break
            if target in targets:
                res[target].append((b, off))
            off += length
    return res


def match_rvas_between_pes(
    pe1: PEImage,
    pe2: PEImage,
    old_rvas: dict[int, list[str]],
) -> tuple[dict[int, tuple[int, str]], list[tuple[int, str, list[str]]], list[tuple[int, int, str]]]:
    """4-pass deterministic PE32+ x64 matcher (RTTI + norm code + xrefs + monotonic closure)."""
    sec1 = pe1.sec_by_name[".text"]
    raw1 = pe1.data[sec1["roff"] : sec1["roff"] + sec1["rsize"]]
    base1 = sec1["rva"]
    sec2 = pe2.sec_by_name[".text"]
    raw2 = pe2.data[sec2["roff"] : sec2["roff"] + sec2["rsize"]]
    base2 = sec2["rva"]

    norm_full_2: dict[bytes, list[int]] = defaultdict(list)
    norm_head_2: dict[tuple[int, bytes], list[int]] = defaultdict(list)
    norm_head24_2: dict[bytes, list[int]] = defaultdict(list)
    pdata_norm_2: dict[int, bytes] = {}
    for b, e in pe2.pdata:
        if b < base2 or e > base2 + len(raw2):
            continue
        flen = e - b
        fbuf = raw2[b - base2 : e - base2]
        nf, _ = normalize_code(fbuf, b, min(flen, 512))
        pdata_norm_2[b] = nf
        norm_full_2[nf].append(b)
        if len(nf) >= 32:
            norm_head_2[(flen, nf[:32])].append(b)
        if len(nf) >= 24:
            norm_head24_2[nf[:24]].append(b)

    matched: dict[int, tuple[int, str]] = {}
    changed_body: list[tuple[int, int, str]] = []
    unresolved: list[tuple[int, str, list[str]]] = []

    pdata_match_cache: dict[int, tuple[int | None, str]] = {}

    def match_pdata_func(b1: int, e1: int) -> tuple[int | None, str]:
        cached = pdata_match_cache.get(b1)
        if cached is not None:
            return cached
        flen = e1 - b1
        fbuf1 = raw1[b1 - base1 : e1 - base1]
        nf1, _refs1 = normalize_code(fbuf1, b1, min(flen, 512))
        cands = norm_full_2.get(nf1, [])
        res: tuple[int | None, str] = (None, "no_direct_match")
        if len(cands) == 1:
            res = (cands[0], "exact_norm_unique")
        elif len(cands) > 1:
            for vt1, slot in pe1.fn_to_vtslots.get(b1, []):
                key = pe1.rtti_by_vt.get(vt1)
                if key and len(pe2.rtti_by_key.get(key, [])) == 1:
                    vt2 = pe2.rtti_by_key[key][0]
                    sva = struct.unpack_from("<Q", pe2.read_rva(vt2 + slot * 8, 8))[0]
                    r2 = sva - pe2.image_base
                    if r2 in cands:
                        res = (r2, f"exact_norm+vtslot({key[0]}[{slot}])")
                        break
            if res[0] is None:
                near = [c for c in cands if -0x4000 <= (c - b1) <= 0x10000]
                if len(near) == 1:
                    res = (near[0], f"exact_norm+near_unique(n={len(cands)})")
                else:
                    res = (None, f"ambiguous_exact_norm(n={len(cands)},near={len(near)})")
        else:
            for vt1, slot in pe1.fn_to_vtslots.get(b1, []):
                key = pe1.rtti_by_vt.get(vt1)
                if key and len(pe2.rtti_by_key.get(key, [])) == 1:
                    vt2 = pe2.rtti_by_key[key][0]
                    sva = struct.unpack_from("<Q", pe2.read_rva(vt2 + slot * 8, 8))[0]
                    r2 = sva - pe2.image_base
                    if pe2.is_exec(r2):
                        res = (r2, f"vtslot_body_diff({key[0]}[{slot}])")
                        break
            if res[0] is None and len(nf1) >= 32:
                hc = norm_head_2.get((flen, nf1[:32]), [])
                if len(hc) == 1:
                    res = (hc[0], "head32_samelen_unique")
        pdata_match_cache[b1] = res
        return res

    # Pass 1: RTTI vtables
    rdata_non_rtti: list[tuple[int, str]] = []
    text_rvas: list[int] = []
    data_rvas: list[int] = []
    for rva in sorted(old_rvas):
        sec = pe1.section_of(rva)
        if not sec:
            unresolved.append((rva, "OUT_OF_IMAGE", old_rvas[rva]))
            continue
        if sec["name"] == ".rdata":
            key = pe1.rtti_by_vt.get(rva)
            if key:
                cands = pe2.rtti_by_key.get(key, [])
                if len(cands) == 1:
                    matched[rva] = (cands[0], f"rtti_unique:{key[0]}+{key[1]}")
                else:
                    rdata_non_rtti.append((rva, f"rtti_multi({len(cands)}):{key}"))
            else:
                rdata_non_rtti.append((rva, "rdata_non_rtti"))
        elif sec["name"] == ".text":
            text_rvas.append(rva)
        else:
            data_rvas.append(rva)

    def match_mid_func(rva: int, b1: int, e1: int, r2: int, how: str) -> tuple[int | None, str]:
        inner = rva - b1
        b2_pf = pe2.find_pdata(r2)
        n1, _ = normalize_code(pe1.read_rva(rva, 24) or b"", rva, 16)
        n2, _ = normalize_code(pe2.read_rva(r2 + inner, 24) or b"", r2 + inner, 16)
        if n1 and n1[:12] == n2[:12]:
            return r2 + inner, f"mid_func+{hex(inner)}:{how}"
        found_mid: list[int] = []
        if b2_pf:
            fb2 = pe2.read_rva(b2_pf[0], b2_pf[1] - b2_pf[0]) or b""
            off = 0
            while off < len(fb2):
                ln, _, _ = decode_insn_x64(fb2, off, b2_pf[0] + off)
                if ln <= 0:
                    break
                cand_n, _ = normalize_code(fb2[off : off + 24], b2_pf[0] + off, 16)
                if n1 and cand_n[:12] == n1[:12]:
                    found_mid.append(b2_pf[0] + off)
                off += ln
        if len(found_mid) == 1:
            changed_body.append((rva, found_mid[0], "mid_func_shifted"))
            return found_mid[0], f"mid_func_reloc:{how}"
        # Fallback: closest candidate to inner offset when instruction repeats inside same func
        if found_mid:
            best = min(found_mid, key=lambda c: abs((c - b2_pf[0]) - inner))
            if abs((best - b2_pf[0]) - inner) <= 0x60:
                changed_body.append((rva, best, "mid_func_shifted_nearest"))
                return best, f"mid_func_reloc_nearest:{how}"
        # Fallback 2: struct-disp32 agnostic 12B match at same inner offset (catches +8B struct field shifts!)
        sa1, _ = normalize_code(pe1.read_rva(rva, 24) or b"", rva, 16, mask_disp32=True)
        sa2, _ = normalize_code(pe2.read_rva(r2 + inner, 24) or b"", r2 + inner, 16, mask_disp32=True)
        if b2_pf and inner < (b2_pf[1] - b2_pf[0]) and sa1 and sa2 and sa1[:12] == sa2[:12]:
            changed_body.append((rva, r2 + inner, "mid_func_struct_shift"))
            return r2 + inner, f"mid_func_struct_shift+{hex(inner)}:{how}"
        return None, f"mid_func_mismatch(func2=0x{r2:x},found={len(found_mid)})"

    # Pass 2: .text RVAs
    text_rem: list[tuple[int, str]] = []
    for rva in text_rvas:
        pf = pe1.find_pdata(rva)
        if pf and pf[0] == rva:
            r2, how = match_pdata_func(pf[0], pf[1])
            if r2 is not None:
                matched[rva] = (r2, how)
                if "body_diff" in how or "head32" in how:
                    changed_body.append((rva, r2, how))
            else:
                text_rem.append((rva, f"pdata_entry:{how}"))
        elif pf:
            b1, e1 = pf
            r2, how = match_pdata_func(b1, e1)
            if r2 is not None:
                m_r2, m_how = match_mid_func(rva, b1, e1, r2, how)
                if m_r2 is not None:
                    matched[rva] = (m_r2, m_how)
                else:
                    text_rem.append((rva, m_how))
            else:
                text_rem.append((rva, f"mid_func_parent_unmatched:{how}"))
        else:
            lb = leaf_func_bytes(pe1, rva)
            ln1, _ = normalize_code(lb, rva, len(lb))
            via_vt = None
            for vt1, slot in pe1.fn_to_vtslots.get(rva, []):
                key = pe1.rtti_by_vt.get(vt1)
                if key and len(pe2.rtti_by_key.get(key, [])) == 1:
                    vt2 = pe2.rtti_by_key[key][0]
                    sva = struct.unpack_from("<Q", pe2.read_rva(vt2 + slot * 8, 8))[0]
                    r2 = sva - pe2.image_base
                    if pe2.is_exec(r2):
                        lb2 = leaf_func_bytes(pe2, r2)
                        ln2, _ = normalize_code(lb2, r2, len(lb2))
                        if ln2[: len(ln1)] == ln1:
                            via_vt = (r2, f"leaf_vtslot({key[0]}[{slot}])")
                            break
            if via_vt:
                matched[rva] = via_vt
            else:
                text_rem.append((rva, f"leaf_len={len(lb)}"))

    # Pass 3: .text xrefs for remaining .text + .data + .rdata
    need_xref = set(data_rvas) | {r for r, _ in text_rem} | {r for r, _ in rdata_non_rtti}
    # Also include enclosing .pdata functions of any unmatched mid-function anchors!
    mid_parents: dict[int, tuple[int, int]] = {}
    for r, _ in text_rem:
        pf = pe1.find_pdata(r)
        if pf and pf[0] != r:
            need_xref.add(pf[0])
            mid_parents[r] = pf
    xrefs1 = build_text_call_xrefs(pe1, need_xref)

    def resolve_via_xrefs(rva1: int, expect_exec: bool | None, allow_nearby: bool = False) -> tuple[int | None, str]:
        callers = xrefs1.get(rva1, [])
        # Prefer distinct, smaller caller functions first (less likely to have body/offset drift)
        by_fn: dict[int, int] = {}
        for b1, off_in_fn in callers:
            if b1 not in by_fn:
                by_fn[b1] = off_in_fn
        def _caller_priority(kv: tuple[int, int]) -> tuple[int, int, int]:
            flen = pe1.pdata_by_begin.get(kv[0], kv[0] + 0x10000) - kv[0]
            # Prefer medium-sized functions (96..2048B) which match uniquely and rarely drift
            tier = 0 if 96 <= flen <= 2048 else (1 if flen > 2048 else 2)
            return (tier, flen, kv[0])

        picked = sorted(by_fn.items(), key=_caller_priority)[:400]
        votes: Counter[int] = Counter()
        for b1, off_in_fn in picked:
            if sum(votes.values()) >= 20:
                break
            pf1 = pe1.find_pdata(b1)
            if not pf1:
                continue
            b2 = matched[b1][0] if b1 in matched else match_pdata_func(pf1[0], pf1[1])[0]
            if b2 is None:
                continue
            pf2 = pe2.find_pdata(b2)
            if not pf2:
                continue
            fb1 = pe1.read_rva(pf1[0], pf1[1] - pf1[0])
            fb2 = pe2.read_rva(pf2[0], pf2[1] - pf2[0])
            if not fb1 or not fb2:
                continue
            if off_in_fn < len(fb2):
                l1, ro1, _ = decode_insn_x64(fb1, off_in_fn, pf1[0] + off_in_fn)
                l2, ro2, t2 = decode_insn_x64(fb2, off_in_fn, pf2[0] + off_in_fn)
                if l1 == l2 and ro1 == ro2 and t2 is not None and fb1[off_in_fn : off_in_fn + ro1] == fb2[off_in_fn : off_in_fn + ro2]:
                    if expect_exec is None or pe2.is_exec(t2) == expect_exec:
                        votes[t2] += 1
                        continue
            if allow_nearby:
                l1, ro1, _ = decode_insn_x64(fb1, off_in_fn, pf1[0] + off_in_fn)
                if ro1 is None:
                    continue
                sig_pre = fb1[off_in_fn : off_in_fn + ro1]
                # Scan instructions within +-0x60 of off_in_fn inside fb2
                off2 = 0
                local_hits: list[int] = []
                while off2 < len(fb2):
                    l2, ro2, t2 = decode_insn_x64(fb2, off2, pf2[0] + off2)
                    if l2 <= 0:
                        break
                    if abs(off2 - off_in_fn) <= 0x60 and l2 == l1 and ro2 == ro1 and t2 is not None and fb2[off2 : off2 + ro2] == sig_pre:
                        if expect_exec is None or pe2.is_exec(t2) == expect_exec:
                            local_hits.append(t2)
                    off2 += l2
                if len(local_hits) == 1:
                    votes[local_hits[0]] += 1
        if not votes:
            return None, f"xref_no_votes(callers={len(callers)})"
        top_rva, top_cnt = votes.most_common(1)[0]
        total = sum(votes.values())
        if len(votes) == 1 or (top_cnt >= 3 and top_cnt / total >= 0.75):
            return top_rva, f"xref_consensus({top_cnt}/{total},callers={len(callers)})"
        return None, f"xref_split({dict(votes.most_common(3))})"

    text_still: list[tuple[int, str]] = []
    for rva, why in text_rem:
        r2, how = resolve_via_xrefs(rva, True)
        if r2 is not None:
            b1_bytes = leaf_func_bytes(pe1, rva) if not pe1.find_pdata(rva) else (pe1.read_rva(rva, 64) or b"")
            b2_bytes = leaf_func_bytes(pe2, r2) if not pe2.find_pdata(r2) else (pe2.read_rva(r2, 64) or b"")
            n1, _ = normalize_code(b1_bytes, rva, 32)
            n2, _ = normalize_code(b2_bytes, r2, 32)
            same = n1[:16] == n2[:16]
            matched[rva] = (r2, f"{how}|norm16={'OK' if same else 'DIFF'}")
            if not same:
                changed_body.append((rva, r2, f"{why}->{how}|norm16=DIFF"))
        else:
            lb = leaf_func_bytes(pe1, rva)
            ln1, _ = normalize_code(lb, rva, len(lb))
            cands: list[int] = []
            if len(ln1) >= 16 and not pe1.find_pdata(rva):
                sa1, _ = normalize_code(lb, rva, len(lb), mask_disp32=True)
                win_start = max(base2, rva - 0x4000)
                win_end = min(base2 + len(raw2) - len(lb), rva + 0x10000)
                anchor = lb[:3]
                pos = win_start - base2
                end_pos = win_end - base2
                while pos < end_pos:
                    idx = raw2.find(anchor, pos, end_pos)
                    if idx < 0:
                        break
                    cand_rva = base2 + idx
                    if (cand_rva & 0xF) == 0 or raw2[idx - 1] in (0xCC, 0x90):
                        ln2, _ = normalize_code(raw2[idx : idx + len(lb)], cand_rva, len(lb))
                        if ln2 == ln1 or (len(ln1) >= 32 and ln2[:24] == ln1[:24]):
                            cands.append(cand_rva)
                        else:
                            sa2, _ = normalize_code(raw2[idx : idx + len(lb)], cand_rva, len(lb), mask_disp32=True)
                            if sa2 == sa1:
                                cands.append(cand_rva)
                    pos = idx + 1
            if len(cands) == 1:
                matched[rva] = (cands[0], f"leaf_window_unique(len={len(ln1)})")
            else:
                text_still.append((rva, f"{why} | {how}"))

    # Pass 4: Monotonic local window structural matching for body-diff .pdata funcs & mid-func anchors!
    # Build sorted list of already-matched .text (r1, r2) anchors to bracket expected delta tightly
    text_anchors = sorted((r1, r2) for r1, (r2, _) in matched.items() if pe1.section_of(r1)["name"] == ".text")
    anchor_r1s = [a[0] for a in text_anchors]

    def expected_text_window(r1: int) -> tuple[int, int]:
        idx = bisect.bisect_left(anchor_r1s, r1)
        lo_d = (text_anchors[idx - 1][1] - text_anchors[idx - 1][0]) if idx > 0 else -0x4000
        hi_d = (text_anchors[idx][1] - text_anchors[idx][0]) if idx < len(text_anchors) else 0x10000
        lo = min(lo_d, hi_d) - 0x2000
        hi = max(lo_d, hi_d) + 0x2000
        return r1 + lo, r1 + hi

    def match_pdata_window(b1: int, e1: int) -> tuple[int | None, str]:
        # First try relaxed nearby xref consensus
        r2_x, how_x = resolve_via_xrefs(b1, True, allow_nearby=True)
        if r2_x is not None and pe2.find_pdata(r2_x) and pe2.find_pdata(r2_x)[0] == r2_x:
            return r2_x, f"pass4_{how_x}"
        # Next: bracket monotonic .text window & score candidate .pdata funcs by (normalized head24, mapped callee overlap, size)
        flen1 = e1 - b1
        fb1 = raw1[b1 - base1 : e1 - base1]
        nf1, refs1 = normalize_code(fb1, b1, min(flen1, 512))
        # Map known target refs in fb1 (callees + RTTI vtable loads!)
        mapped_refs1 = {matched[t][0] for _, t in refs1 if t in matched}
        w_lo, w_hi = expected_text_window(b1)
        i_lo = bisect.bisect_left(pe2.pdata_begins, w_lo)
        i_hi = bisect.bisect_right(pe2.pdata_begins, w_hi)
        scored: list[tuple[float, int, str]] = []
        for idx in range(i_lo, i_hi):
            cb, ce = pe2.pdata[idx]
            flen2 = ce - cb
            if abs(flen2 - flen1) > max(0x80, flen1 // 2):
                continue
            nf2 = pdata_norm_2.get(cb, b"")
            if not nf2:
                continue
            # Prefix similarity (count matching bytes in first 32B)
            pre_len = min(32, len(nf1), len(nf2))
            pre_match = sum(1 for a, b in zip(nf1[:pre_len], nf2[:pre_len]) if a == b) / max(1, pre_len)
            # N-gram similarity over 4-byte sliding shingles of normalized code
            sh1 = {nf1[k : k + 4] for k in range(0, len(nf1) - 3, 2)}
            sh2 = {nf2[k : k + 4] for k in range(0, len(nf2) - 3, 2)}
            jacc = len(sh1 & sh2) / max(1, len(sh1 | sh2))
            ref_bonus = 0.0
            if mapped_refs1:
                _, refs2 = normalize_code(raw2[cb - base2 : ce - base2], cb, min(flen2, 512))
                refs2_set = {t for _, t in refs2}
                overlap = len(mapped_refs1 & refs2_set)
                ref_bonus = overlap / len(mapped_refs1)
            size_pen = abs(flen2 - flen1) / max(16.0, float(flen1))
            score = jacc * 0.55 + pre_match * 0.25 + ref_bonus * 0.30 - size_pen * 0.15
            if score >= 0.55:
                scored.append((score, cb, f"pass4_win(score={score:.2f},jacc={jacc:.2f},ref={ref_bonus:.2f})"))
        scored.sort(reverse=True)
        if len(scored) == 1 or (len(scored) >= 2 and scored[0][0] >= 0.65 and scored[0][0] - scored[1][0] >= 0.08):
            return scored[0][1], scored[0][2]
        # Exact head24 unique inside window
        if len(nf1) >= 24:
            hc = [c for c in norm_head24_2.get(nf1[:24], []) if w_lo <= c <= w_hi]
            if len(hc) == 1:
                return hc[0], "pass4_head24_window_unique"
        return None, f"pass4_no_unique(top={[(round(s,2), hex(c)) for s,c,_ in scored[:3]]})"

    text_final_rem: list[tuple[int, str]] = []
    for rva, why in text_still:
        pf = pe1.find_pdata(rva)
        if pf and pf[0] == rva:
            r2, how = match_pdata_window(pf[0], pf[1])
            if r2 is not None:
                matched[rva] = (r2, how)
                changed_body.append((rva, r2, how))
                continue
            text_final_rem.append((rva, f"{why} | {how}"))
        elif pf:
            b1, e1 = pf
            r2, how = match_pdata_window(b1, e1)
            if r2 is not None:
                m_r2, m_how = match_mid_func(rva, b1, e1, r2, how)
                if m_r2 is not None:
                    matched[rva] = (m_r2, m_how)
                    continue
                text_final_rem.append((rva, f"{why} | {m_how}"))
            else:
                text_final_rem.append((rva, f"{why} | parent:{how}"))
        else:
            # Relaxed nearby xref for leaf
            r2, how = resolve_via_xrefs(rva, True, allow_nearby=True)
            if r2 is not None:
                matched[rva] = (r2, f"pass4_leaf_{how}")
                changed_body.append((rva, r2, f"pass4_leaf_{how}"))
            else:
                text_final_rem.append((rva, f"{why} | {how}"))

    # Resolve .data / .bss (now with Pass 4 callers + allow_nearby + matched leaf xrefs!)
    matched_leaves = [
        (r1, r2)
        for r1, (r2, _) in matched.items()
        if (pe1.section_of(r1) or {}).get("name") == ".text" and not pe1.find_pdata(r1)
    ]

    def resolve_data_via_matched_leaves(rva1: int) -> tuple[int | None, str]:
        votes: Counter[int] = Counter()
        for l1, l2 in matched_leaves:
            b1 = leaf_func_bytes(pe1, l1)
            _, refs1 = normalize_code(b1, l1, len(b1))
            hit_offs = [o for o, t in refs1 if t == rva1]
            if not hit_offs:
                continue
            b2 = leaf_func_bytes(pe2, l2)
            _, refs2 = normalize_code(b2, l2, len(b2))
            ref2_by_off = dict(refs2)
            for o in hit_offs:
                t2 = ref2_by_off.get(o)
                if t2 is not None and not pe2.is_exec(t2):
                    votes[t2] += 1
        if len(votes) == 1:
            t2, cnt = votes.most_common(1)[0]
            return t2, f"leaf_xref({cnt})"
        return None, "leaf_xref_none"

    data_still: list[tuple[int, str]] = []
    for rva in data_rvas:
        r2, how = resolve_via_xrefs(rva, False, allow_nearby=False)
        if r2 is None:
            r2, how = resolve_via_xrefs(rva, False, allow_nearby=True)
        if r2 is None:
            r2, how = resolve_data_via_matched_leaves(rva)
        if r2 is not None:
            matched[rva] = (r2, f"data_{how}")
        else:
            data_still.append((rva, how))

    # Resolve remaining .rdata
    rdata_still: list[tuple[int, str]] = []
    for rva, why in rdata_non_rtti:
        r2, how = resolve_via_xrefs(rva, False, allow_nearby=False)
        if r2 is None:
            r2, how = resolve_via_xrefs(rva, False, allow_nearby=True)
        if r2 is not None:
            matched[rva] = (r2, f"rdata_{how}")
            continue
        key = pe1.rtti_by_vt.get(rva)
        resolved_vt = None
        if key:
            cands = pe2.rtti_by_key.get(key, [])
            slots1 = [struct.unpack_from("<Q", pe1.read_rva(rva + s * 8, 8))[0] - pe1.image_base for s in range(4)]
            n1s = [normalize_code(pe1.read_rva(fn, 32) or b"", fn, 24)[0] for fn in slots1]
            good = []
            for cvt in cands:
                slots2 = [struct.unpack_from("<Q", pe2.read_rva(cvt + s * 8, 8))[0] - pe2.image_base for s in range(4)]
                n2s = [normalize_code(pe2.read_rva(fn, 32) or b"", fn, 24)[0] for fn in slots2]
                if n1s == n2s:
                    good.append(cvt)
            if len(good) == 1:
                resolved_vt = (good[0], f"rtti_multi_disambig:{key[0]}+{key[1]}")
        if resolved_vt:
            matched[rva] = resolved_vt
        else:
            rdata_still.append((rva, f"{why} | {how}"))

    for rva, why in text_final_rem + data_still + rdata_still:
        unresolved.append((rva, why, old_rvas[rva]))

    return matched, unresolved, changed_body


def detect_combat_ctx_calls(pe: PEImage, rva_1201_to_cur: dict[int, int]) -> tuple[int, int]:
    """Automatically locate combat_context.inc call offsets inside A1194(0x16700e0)."""
    m1194 = load_rva_map_header(ADAPTER / "rva_map_1201.h")
    fn = rva_1201_to_cur.get(m1194.get(0x16700E0, 0), 0)
    t1 = rva_1201_to_cur.get(m1194.get(0x147DC00, 0), 0)
    t2 = rva_1201_to_cur.get(m1194.get(0x120530, 0), 0)
    if not (fn and t1 and t2):
        return 0xBD1, 0xBEA
    pf = pe.find_pdata(fn)
    flen = (pf[1] - pf[0]) if pf else 0x2000
    buf = pe.read_rva(fn, flen) or b""
    hits1: list[int] = []
    hits2: set[int] = set()
    for i in range(len(buf) - 5):
        if buf[i] == 0xE8:
            rel = struct.unpack_from("<i", buf, i + 1)[0]
            dst = fn + i + 5 + rel
            if dst == t1:
                hits1.append(i)
            elif dst == t2:
                hits2.add(i)
    for o1 in hits1:
        if (o1 + 0x19) in hits2:
            return o1, o1 + 0x19
    return 0xBD1, 0xBEA


def detect_eq_stat_layout(pe: PEImage, rva_1201_to_cur: dict[int, int]) -> tuple[int, int, str]:
    """Detect EEquipmentStat count & +8B struct shift directly from binary."""
    # Probe 1: Find CDivisionDesignerModel allocation size in template_edit_binding's caller
    # Also probe `max_strength_factor` string in .rdata and CEquipmentType::is_archetype offset!
    has_msf = b"max_strength_factor\x00" in pe.data
    # Probe CEquipmentVariant::GetBuildCost / CEquipmentType field offset via EquipmentDesigner helper
    # Specifically check `kRva1201_EquipTypeIsNaval` (0x1096270 in 1.20.1.0) or `kRva1201_TemplateDesignerCtor` (0x191fb20)
    # In CDivisionDesignerModel ctor (0x191fb20 in 1.20.1.0), check `mov qword ptr [rbx + 0x8e8/0x8f0], ...`
    # Even simpler and 100% direct: check `operator new(0x908 + shift)` right before calling CDivisionDesignerModel ctor!
    ctor = rva_1201_to_cur.get(0x191FB20, 0)  # kRva1201_TemplateDesignerCtor
    detected_shift = None
    evidence = []
    if ctor:
        sec = pe.sec_by_name[".text"]
        raw = pe.data[sec["roff"] : sec["roff"] + sec["rsize"]]
        base = sec["rva"]
        sizes: Counter[int] = Counter()
        for i in range(len(raw) - 5):
            if raw[i] == 0xE8:
                rel = struct.unpack_from("<i", raw, i + 1)[0]
                if base + i + 5 + rel == ctor:
                    # Look back 48 bytes for `mov ecx, 0x908` (b9 08 09 00 00) .. 0x948
                    win = raw[max(0, i - 48) : i]
                    for j in range(len(win) - 5):
                        if win[j] == 0xB9:
                            imm = struct.unpack_from("<I", win, j + 1)[0]
                            if 0x908 <= imm <= 0x960 and (imm - 0x908) % 8 == 0:
                                sizes[imm] += 1
        if sizes:
            top_sz, cnt = sizes.most_common(1)[0]
            detected_shift = top_sz - 0x908
            evidence.append(f"CDivisionDesignerModel_alloc=0x{top_sz:x}(n={cnt})")

    if detected_shift is None:
        detected_shift = 8 if has_msf else 0
        evidence.append(f"max_strength_factor_str={has_msf}")

    stat_count = 78 + (detected_shift // 8)
    evidence.append(f"stat_count={stat_count}")
    return detected_shift, stat_count, ", ".join(evidence)


def run_offline_witness_preflight(
    pe: PEImage,
    rva_1201_to_cur: dict[int, int],
    *,
    combat_call1: int,
    combat_call2: int,
    gamestate_rva: int | None = None,
) -> list[tuple[str, bool, str]]:
    """Run ALL 40+ native C++ FileAt / ResearchCall / TimeAlarmBindings checks offline in ~1s."""
    m1194 = load_rva_map_header(ADAPTER / "rva_map_1201.h")

    def A1194(r1194: int) -> int:
        return rva_1201_to_cur.get(m1194.get(r1194, 0), 0)

    def rcall(fn: int, off: int) -> int | None:
        b = pe.read_rva(fn + off, 5)
        if not b or b[0] != 0xE8:
            return None
        return fn + off + 5 + struct.unpack_from("<i", b, 1)[0]

    checks: list[tuple[str, bool, str]] = []

    def chk(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))

    # 1. LoadTarget
    load_rva = rva_1201_to_cur.get(RVA1201_LOAD_TARGET, 0)
    ld = pe.read_rva(load_rva, 1147) if load_rva else None
    chk(
        "hook.LoadTarget",
        ld is not None and ld[:10] == bytes([0x48, 0x89, 0x5C, 0x24, 0x10, 0x48, 0x89, 0x74, 0x24, 0x18]) and ld[1115:1119] == bytes([0x41, 0x0F, 0xB6, 0xC4]) and ld[1146] == 0xC3,
        f"rva=0x{load_rva:x}",
    )

    # 2. DestroyWrapper
    ig_vts = pe.rtti_by_key.get((".?AVCInGameIdler@@", 0), [])
    dest_ok = False
    dest_rva = 0
    if len(ig_vts) == 1:
        dest_rva = struct.unpack_from("<Q", pe.read_rva(ig_vts[0], 8))[0] - pe.image_base
        dd = pe.read_rva(dest_rva, 52)
        dest_ok = dd is not None and dd[15] == 0xE8 and dd[51] == 0xC3
    chk("hook.DestroyWrapper", dest_ok, f"rva=0x{dest_rva:x}")

    # 3. TimeAlarmBindings (alarm+40 tail, HourGate 22B, AND pause_in_hours call site!)
    alarm = rva_1201_to_cur.get(RVA1201_HOUR_ALARM, 0)
    gate = rva_1201_to_cur.get(RVA1201_HOUR_GATE, 0)
    setter = pe.read_rva(alarm + 40, 14) if alarm else None
    gt = pe.read_rva(gate, 22) if gate else None
    chk("time.alarm_tail", setter == bytes.fromhex("f20f11833009000089bb28090000"), f"alarm=0x{alarm:x}")
    chk("time.hour_gate", gt == bytes.fromhex("8b872809000085c00f8e47010000ffc8898728090000"), f"gate=0x{gate:x}")

    # Check pause_in_hours call site to alarm (supports 8b d7 OR 8b d6)
    pih_ok = False
    pih_detail = "call_not_found"
    if alarm:
        sec = pe.sec_by_name[".text"]
        raw = pe.data[sec["roff"] : sec["roff"] + sec["rsize"]]
        base = sec["rva"]
        for i in range(9, len(raw) - 5):
            if raw[i] == 0xE8:
                rel = struct.unpack_from("<i", raw, i + 1)[0]
                if base + i + 5 + rel == alarm:
                    pre = raw[i - 9 : i]
                    if pre[0] == 0x8B and pre[1] in (0xD6, 0xD7) and pre[2:5] == b"\x48\x8b\x0d":
                        gs_rel = struct.unpack_from("<i", pre, 5)[0]
                        gs_tgt = base + i + gs_rel
                        if gamestate_rva is None or gs_tgt == gamestate_rva:
                            pih_ok = True
                            pih_detail = f"call=0x{base+i:x} reg=0x{pre[1]:02x} gs=0x{gs_tgt:x}"
                            break
                    else:
                        pih_detail = f"call=0x{base+i:x} UNEXPECTED_PRE={pre.hex()}"
    chk("time.pause_in_hours_call", pih_ok, pih_detail)

    # 4. All 17 FileAt/memcmp byte witnesses
    c = pe.read_rva(A1194(0x298326), 31)
    chk("campaign.call", bool(c and c[10:16] == bytes.fromhex("ff9078030000") and rcall(A1194(0x298326), 26) == A1194(0xE0FA90)), f"rva=0x{A1194(0x298326):x}")

    fn_c = A1194(0xC4F950)
    chk("cancel.combat", pe.read_rva(fn_c + 0x3F, 7) == bytes.fromhex("486381b4010000") and pe.read_rva(fn_c + 0x50, 7) == bytes.fromhex("488b83a8010000"), f"fn=0x{fn_c:x}")

    g_dec = pe.read_rva(A1194(0x772DF3), 7)
    d_dec = struct.unpack_from("<i", g_dec, 2)[0] if g_dec else 0
    chk("decision.guard", bool(g_dec and g_dec[0] == 0x80 and g_dec[1] == 0x3D and g_dec[6] == 0 and A1194(0x772DF3) + 7 + d_dec == A1194(0x33DDAA2)), f"rva=0x{A1194(0x772DF3):x}")

    chk("diplo.mode", pe.read_rva(A1194(0x1180EAB), 17) == bytes.fromhex("66c7467000000fb6842480000000884672"), f"rva=0x{A1194(0x1180EAB):x}")
    g_dip = pe.read_rva(A1194(0x16AA50F), 7)
    d_dip = struct.unpack_from("<i", g_dip, 2)[0] if g_dip else 0
    chk("diplo.guard", bool(g_dip and g_dip[0] == 0x80 and g_dip[1] == 0x3D and g_dip[6] == 0 and A1194(0x16AA50F) + 7 + d_dip == A1194(0x33DDA87)), f"rva=0x{A1194(0x16AA50F):x}")

    chk("law_effects.stride", pe.read_rva(A1194(0x65957E), 4) == bytes.fromhex("486bc878"), f"rva=0x{A1194(0x65957E):x}")

    p1 = pe.read_rva(A1194(0x241F170), 17)
    p2 = pe.read_rva(A1194(0x241F0E0), 9)
    chk("localization.p1_p2", bool(p1 and p1[:3] == bytes.fromhex("488b05") and p1[7:17] == bytes.fromhex("49b825232284e49cf2cb") and p2 == bytes.fromhex("4863412c4c8bd285c0")), "")

    w_mil = A1194(0x721130)
    chk("military.witness", pe.read_rva(w_mil + 0x15, 7) == bytes.fromhex("4863b99c020000") and pe.read_rva(w_mil + 0x30, 7) == bytes.fromhex("488b8690020000"), f"fn=0x{w_mil:x}")

    g_pol = pe.read_rva(A1194(0x1E127D), 7)
    d_pol = struct.unpack_from("<i", g_pol, 2)[0] if g_pol else 0
    chk("politics.guard", bool(g_pol and g_pol[0] == 0x80 and g_pol[1] == 0x3D and g_pol[6] == 0 and A1194(0x1E127D) + 7 + d_pol == A1194(0x3500369)), "")

    chk("public_province.witness", pe.read_rva(A1194(0x194EB2E), 3) == bytes.fromhex("8b7938"), "")
    chk(
        "public_province.calls",
        rcall(A1194(0x194EB00), 0x39) == A1194(0xEEF2E0)
        and rcall(A1194(0xEEF2E0), 0x53) == A1194(0xEEEDF0)
        and rcall(A1194(0xEEF2E0), 0xB1) == A1194(0xA23F00)
        and rcall(A1194(0xEEF2E0), 0xF6) == A1194(0x25A0218),
        "",
    )

    chk("readiness.so_war", pe.read_rva(A1194(0x47A12D), 6) == bytes.fromhex("ff9010010000") and pe.read_rva(A1194(0x47A03D), 6) == bytes.fromhex("ff9038010000") and pe.read_rva(A1194(0x3F2AA9), 7) == bytes.fromhex("0fb68228030000"), "")

    wr, gr = A1194(0x174629D), A1194(0xCD21D0)
    w_att = pe.read_rva(wr, 22)
    gr_pf = pe.find_pdata(gr)
    gr_sz = (gr_pf[1] - gr_pf[0]) if gr_pf else 0
    chk("unit_attrition.witness_and_size", bool(w_att and w_att[:3] == bytes.fromhex("41b101") and rcall(wr, 17) == gr and gr_sz == 0x1DCE), f"gr=0x{gr:x} sz=0x{gr_sz:x}")

    c_log = pe.read_rva(A1194(0xCE4CD0) + 0x19, 7)
    chk("unit_logistics.prefix", bool(c_log and c_log[:3] == bytes.fromhex("486305")), "")

    # 5. All 25 ResearchCall witnesses
    rcall_cases = [
        ("campaign.resume1", 0x1E6B0E5, 5, 0x25A01DC),
        ("campaign.resume2", 0x1E6B0E5, 25, 0x16DC9E0),
        ("campaign.resume3", 0x1E6B0E5, 42, 0x22C4250),
        ("combat.c1", 0x147DC00, 0xC0, 0xB58B60),
        ("combat.c2", 0x147DC00, 0xD4, 0xB58B60),
        ("combat.c3", 0x147DC00, 0xEE, 0xB58B60),
        ("combat.c4", 0x147DC00, 0x102, 0xB58B60),
        ("combat.c5", 0xB58B60, 0x33, 0xC085F0),
        ("combat.c6", 0x120530, 0x3A, 0x25A0218),
        ("combat.c7", 0x16700E0, combat_call1, 0x147DC00),
        ("combat.c8", 0x16700E0, combat_call2, 0x120530),
        ("deploy.d1", 0x1396970, 0x65E, 0x1C2EE80),
        ("deploy.d2", 0x1396970, 0x6C7, 0x1C2EE80),
        ("deploy.d3", 0xD47CB0, 0x1D, 0xD477B0),
        ("deploy.d4", 0xD47CB0, 0x2E, 0xD4A190),
        ("readiness.r1", 0x3F2A90, 0xD, 0xC07BF0),
        ("supply_nodes.s1", 0x16D6050, 0x1B4, 0x7362C0),
        ("training.t1", 0x1396130, 0x18F, 0x1C2ECB0),
        ("training.t2", 0x1C31720, 0x93, 0xD6FF00),
        ("unit_log.u1", 0x748750, 0x2B6, 0x1094900),
        ("unit_log.u2", 0xCE4FC0, 0x286, 0xCE4CD0),
        ("unit_sup.u1", 0x16D03D0, 0x71, 0x16CE700),
        ("unit_sup.u2", 0x16D03D0, 0x7E, 0x16CEF80),
        ("unit_sup.u3", 0x16CE700, 0x2D, 0x1A9E450),
        ("unit_sup.u4", 0x16CE700, 0x41, 0x1A9E410),
    ]
    for name, fn1194, off, exp1194 in rcall_cases:
        fn = A1194(fn1194)
        exp = A1194(exp1194)
        got = rcall(fn, off) if fn else None
        chk(f"rcall.{name}", got == exp and exp != 0, f"fn=0x{fn:x}+0x{off:x} got={hex(got) if got else None} exp=0x{exp:x}")

    return checks


def extract_1201_witness_specs() -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Read (rva1201, byte_len) lists from event_new_witness.h & ui_popup_witness.h."""
    ev_specs: list[tuple[int, int]] = []
    t = (ADAPTER / "event_new_witness.h").read_text(encoding="ascii")
    pos = t.index("g_eventNewWitnesses1201")
    end = t.index("};", pos)
    for line in t[pos:end].splitlines():
        m = re.match(r"\s*\{(0x[0-9a-fA-F]+),\s*\{([^}]+)\}\s*\}", line)
        if m:
            ev_specs.append((int(m.group(1), 16), len(m.group(2).split(","))))

    ui_specs: list[tuple[int, int]] = []
    t2 = (ADAPTER / "ui_popup_witness.h").read_text(encoding="ascii")
    pos2 = t2.index("g_uiPopupWitnesses1201")
    end2 = t2.index("};", pos2)
    for line in t2[pos2:end2].splitlines():
        m = re.match(r"\s*\{(0x[0-9a-fA-F]+),\s*(\d+),\s*\{([^}]+)\}\s*\}", line)
        if m:
            ui_specs.append((int(m.group(1), 16), int(m.group(2))))
    return ev_specs, ui_specs


def format_profile_text(
    pe_new: PEImage,
    version_label: str,
    rva_1201_to_new: dict[int, int],
    *,
    eq_stat_shift: int,
    eq_stat_count: int,
    combat_call1: int,
    combat_call2: int,
) -> str:
    ev_specs, ui_specs = extract_1201_witness_specs()
    lines = [
        "schema=1",
        f"image_sha256={pe_new.sha256}",
        "contract=version_profile_v1",
        f"version_label={version_label}",
        "family=120x",
        "pause_slot=94",
        "toggle_slot=72",
        f"hour_tick=0x{rva_1201_to_new[RVA1201_HOUR_TICK]:x}",
        f"hour_gate=0x{rva_1201_to_new[RVA1201_HOUR_GATE]:x}",
        f"hour_alarm=0x{rva_1201_to_new[RVA1201_HOUR_ALARM]:x}",
        f"load_target=0x{rva_1201_to_new[RVA1201_LOAD_TARGET]:x}",
        f"eq_stat_shift={eq_stat_shift}",
        f"eq_stat_count={eq_stat_count}",
        f"combat_ctx_call1=0x{combat_call1:x}",
        f"combat_ctx_call2=0x{combat_call2:x}",
    ]
    for i, (r1201, ln) in enumerate(ev_specs):
        r2 = rva_1201_to_new[r1201]
        bs = pe_new.read_rva(r2, ln)
        if bs is None or len(bs) != ln:
            raise RuntimeError(f"EVENT_WITNESS_UNREADABLE:{i}:0x{r2:x}")
        lines.append(f"event_witness.{i}=0x{r2:x}:{bs.hex()}")
    for i, (r1201, ln) in enumerate(ui_specs):
        r2 = rva_1201_to_new[r1201]
        bs = pe_new.read_rva(r2, ln)
        if bs is None or len(bs) != ln or not pe_new.is_exec(r2):
            raise RuntimeError(f"UI_WITNESS_UNREADABLE:{i}:0x{r2:x}")
        lines.append(f"ui_witness.{i}=0x{r2:x}:{bs.hex()}")
    for r1, r2 in sorted(rva_1201_to_new.items()):
        lines.append(f"rva.0x{r1:x}=0x{r2:x}")
    return "\n".join(lines) + "\n"


def translate_binding_kv_file(
    old_path: Path,
    pe_new: PEImage,
    old_to_new: dict[int, int],
    *,
    is_symbols: bool,
) -> tuple[str, list[str]]:
    """Translate a .symbols or .registry binding file from old -> new PE without external tools."""
    kv_rows = parse_kv_file(old_path)
    approved_groups: set[str] = set()
    if is_symbols:
        for k, v in kv_rows:
            if k.startswith("approve.") and v == "1":
                approved_groups.add(k[len("approve.") :])

    def _is_approved_key(key: str) -> bool:
        if not is_symbols or "." not in key:
            return True
        grp = key.split(".", 1)[0]
        if grp in ("approve", "field"):
            return True
        return grp in approved_groups

    out_lines: list[str] = []
    missing: list[str] = []
    for k, v in kv_rows:
        if k == "image_sha256":
            out_lines.append(f"image_sha256={pe_new.sha256}")
            continue
        if ":" in v:
            rva_s, _old_fp = v.split(":", 1)
            if rva_s.startswith("0x"):
                r_old = int(rva_s, 16)
                r_new = old_to_new.get(r_old, 0)
                if not r_new:
                    if not _is_approved_key(k):
                        out_lines.append(f"{k}={v}")
                    else:
                        missing.append(f"{k}(0x{r_old:x})")
                    continue
                fp_bytes = pe_new.read_rva(r_new, 16)
                if not fp_bytes or not pe_new.is_exec(r_new):
                    if not _is_approved_key(k):
                        out_lines.append(f"{k}={v}")
                    else:
                        missing.append(f"{k}(bad_exec:0x{r_new:x})")
                    continue
                out_lines.append(f"{k}=0x{r_new:x}:{fp_bytes.hex()}")
                continue
        elif v.startswith("0x") and not k.startswith("field."):
            r_old = int(v, 16)
            r_new = old_to_new.get(r_old, 0)
            if not r_new:
                if not _is_approved_key(k):
                    out_lines.append(f"{k}={v}")
                else:
                    missing.append(f"{k}(0x{r_old:x})")
                continue
            out_lines.append(f"{k}=0x{r_new:x}")
            continue
        out_lines.append(f"{k}={v}")
    return "\n".join(out_lines) + "\n", missing


def adapt_old_to_new(
    old_exe: Path,
    new_exe: Path,
    version_label: str,
    *,
    write: bool = False,
    out_dir: Path | None = None,
) -> dict:
    t0 = time.monotonic()
    pe1 = PEImage(old_exe)
    pe2 = PEImage(new_exe)
    t_load = time.monotonic() - t0

    base_1201_to_old = resolve_base_1201_to_old(pe1)
    canon_sources = collect_canonical_1201_rvas()

    # Collect all old-exe RVAs to resolve: canonical adapter RVAs + old .symbols + old .registry
    old_rvas_to_resolve: dict[int, list[str]] = defaultdict(list)
    old_to_1201_keys: dict[int, list[int]] = defaultdict(list)
    for r1201, srcs in canon_sources.items():
        r_old = base_1201_to_old.get(r1201, 0)
        if not r_old:
            raise RuntimeError(f"BASELINE_MISSING_1201_RVA:0x{r1201:x}")
        old_rvas_to_resolve[r_old].extend(srcs)
        old_to_1201_keys[r_old].append(r1201)

    old_sym_path = BINDINGS / f"{pe1.sha256}.symbols"
    old_reg_path = BINDINGS / f"{pe1.sha256}.registry"
    for label, bpath in (("symbols", old_sym_path), ("registry", old_reg_path)):
        if bpath.is_file():
            rows = parse_kv_file(bpath)
            approved = {k[len("approve.") :] for k, v in rows if k.startswith("approve.") and v == "1"} if label == "symbols" else None
            for k, v in rows:
                if approved is not None and "." in k:
                    grp = k.split(".", 1)[0]
                    if grp not in ("approve", "field") and grp not in approved:
                        continue
                v0 = v.split(":", 1)[0]
                if v0.startswith("0x") and not k.startswith("field."):
                    old_rvas_to_resolve[int(v0, 16)].append(f"{label}:{k}")

    t_m0 = time.monotonic()
    matched, unresolved, changed_body = match_rvas_between_pes(pe1, pe2, dict(old_rvas_to_resolve))
    t_match = time.monotonic() - t_m0

    old_to_new = {r_old: r_new for r_old, (r_new, _how) in matched.items()}
    rva_1201_to_new: dict[int, int] = {}
    missing_1201: list[int] = []
    for r1201 in sorted(canon_sources):
        r_old = base_1201_to_old[r1201]
        r_new = old_to_new.get(r_old, 0)
        if r_new:
            rva_1201_to_new[r1201] = r_new
        else:
            missing_1201.append(r1201)

    # Monotonicity check per section
    inversions = 0
    for sec_name in (".text", ".rdata", ".data"):
        pairs = sorted((r1, r2) for r1, r2 in old_to_new.items() if (pe1.section_of(r1) or {}).get("name") == sec_name)
        for i in range(1, len(pairs)):
            if pairs[i][1] <= pairs[i - 1][1]:
                inversions += 1

    # Auto-detect combat_context call offsets & EEquipmentStat shift
    cc1, cc2 = detect_combat_ctx_calls(pe2, rva_1201_to_new)
    eq_shift, eq_count, eq_ev = detect_eq_stat_layout(pe2, rva_1201_to_new)

    # Translate .symbols and .registry
    sym_text, sym_missing = translate_binding_kv_file(old_sym_path, pe2, old_to_new, is_symbols=True) if old_sym_path.is_file() else ("", ["OLD_SYMBOLS_MISSING"])
    reg_text, reg_missing = translate_binding_kv_file(old_reg_path, pe2, old_to_new, is_symbols=False) if old_reg_path.is_file() else ("", ["OLD_REGISTRY_MISSING"])

    gs_rva = None
    for line in sym_text.splitlines():
        if line.startswith("core.gamestate="):
            gs_rva = int(line.split("=", 1)[1], 16)

    # Run full offline witness preflight (~1s)
    t_p0 = time.monotonic()
    preflight = run_offline_witness_preflight(pe2, rva_1201_to_new, combat_call1=cc1, combat_call2=cc2, gamestate_rva=gs_rva)
    t_pre = time.monotonic() - t_p0
    preflight_failed = [x for x in preflight if not x[1]]

    profile_text = ""
    if not missing_1201:
        profile_text = format_profile_text(
            pe2,
            version_label,
            rva_1201_to_new,
            eq_stat_shift=eq_shift,
            eq_stat_count=eq_count,
            combat_call1=cc1,
            combat_call2=cc2,
        )

    written_files: list[str] = []
    dest = out_dir.resolve() if out_dir else (BINDINGS if write else None)
    if dest is not None and not missing_1201 and not sym_missing and not reg_missing:
        dest.mkdir(parents=True, exist_ok=True)
        for name, txt in (
            (f"{pe2.sha256}.symbols", sym_text),
            (f"{pe2.sha256}.registry", reg_text),
            (f"{pe2.sha256}.vprofile", profile_text),
        ):
            p = dest / name
            p.write_text(txt, encoding="ascii")
            written_files.append(str(p))

    return {
        "ok": (not missing_1201 and not sym_missing and not reg_missing and not preflight_failed and inversions == 0),
        "old_sha256": pe1.sha256,
        "new_sha256": pe2.sha256,
        "version_label": version_label,
        "timings_s": {
            "load_pe": round(t_load, 2),
            "match_rvas": round(t_match, 2),
            "preflight": round(t_pre, 2),
            "total": round(time.monotonic() - t0, 2),
        },
        "rvas_canonical_matched": f"{len(rva_1201_to_new)}/{len(canon_sources)}",
        "rvas_all_matched": f"{len(matched)}/{len(old_rvas_to_resolve)}",
        "monotonicity_inversions": inversions,
        "unresolved": [{"old_rva": hex(r), "reason": w, "sources": s[:2]} for r, w, s in unresolved],
        "changed_body_count": len(changed_body),
        "eq_stat_shift": eq_shift,
        "eq_stat_count": eq_count,
        "eq_stat_evidence": eq_ev,
        "combat_ctx_calls": [hex(cc1), hex(cc2)],
        "symbols_missing": sym_missing,
        "registry_missing": reg_missing,
        "preflight_passed": f"{len(preflight) - len(preflight_failed)}/{len(preflight)}",
        "preflight_failed": [{"name": n, "detail": d} for n, _ok, d in preflight_failed],
        "written_files": written_files,
    }


def verify_single_exe(exe_path: Path, profile_path: Path | None = None) -> dict:
    """Fast ~2s offline preflight check for an already-adapted hoi4.exe."""
    t0 = time.monotonic()
    pe = PEImage(exe_path)
    pfile = profile_path or (BINDINGS / f"{pe.sha256}.vprofile")
    sym_file = BINDINGS / f"{pe.sha256}.symbols"
    reg_file = BINDINGS / f"{pe.sha256}.registry"

    if pfile.is_file():
        prof = load_profile_file(pfile)
        rva_map = prof["rva_map"]
        cc1 = int(prof["meta"]["combat_ctx_call1"], 0)
        cc2 = int(prof["meta"]["combat_ctx_call2"], 0)
        eq_shift = int(prof["meta"]["eq_stat_shift"], 0)
        eq_count = int(prof["meta"]["eq_stat_count"], 0)
        source = f"profile:{pfile.name}"
    else:
        rva_map = resolve_base_1201_to_old(pe)
        cc1, cc2 = detect_combat_ctx_calls(pe, rva_map)
        eq_shift, eq_count, _ = detect_eq_stat_layout(pe, rva_map)
        source = "compiled_in"

    gs_rva = None
    fp_errors: list[str] = []
    for lbl, bf in (("symbols", sym_file), ("registry", reg_file)):
        if not bf.is_file():
            fp_errors.append(f"MISSING:{bf.name}")
            continue
        for k, v in parse_kv_file(bf):
            if k == "core.gamestate":
                gs_rva = int(v, 16)
            if ":" in v and v.split(":", 1)[0].startswith("0x"):
                r_s, fp_s = v.split(":", 1)
                act = pe.read_rva(int(r_s, 16), 16)
                if not act or act.hex() != fp_s:
                    fp_errors.append(f"{lbl}:{k}:FP_MISMATCH")

    preflight = run_offline_witness_preflight(pe, rva_map, combat_call1=cc1, combat_call2=cc2, gamestate_rva=gs_rva)
    failed = [x for x in preflight if not x[1]]
    return {
        "ok": (not failed and not fp_errors),
        "sha256": pe.sha256,
        "source": source,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "eq_stat_shift": eq_shift,
        "eq_stat_count": eq_count,
        "combat_ctx_calls": [hex(cc1), hex(cc2)],
        "fingerprint_errors": fp_errors,
        "preflight_passed": f"{len(preflight) - len(failed)}/{len(preflight)}",
        "preflight_failed": [{"name": n, "detail": d} for n, _ok, d in failed],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fast HOI4 version adaptation & offline witness preflight.")
    parser.add_argument("--old-exe", type=Path, help="Previous supported hoi4.exe")
    parser.add_argument("--new-exe", type=Path, help="New target hoi4.exe")
    parser.add_argument("--version", type=str, default="1.20.x", help="Target game version label (e.g. 1.20.3.0)")
    parser.add_argument("--write", action="store_true", help="Write verified .symbols/.registry/.vprofile into bindings/")
    parser.add_argument("--out-dir", type=Path, help="Write generated bindings to a custom directory instead of bindings/")
    parser.add_argument("--verify-exe", type=Path, help="Run ~2s offline witness preflight on a single hoi4.exe")
    parser.add_argument("--profile", type=Path, help="Optional explicit .vprofile path for --verify-exe")
    args = parser.parse_args(argv)

    if args.verify_exe:
        res = verify_single_exe(args.verify_exe, args.profile)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res["ok"] else 1

    if not args.old_exe or not args.new_exe:
        parser.error("Provide either --verify-exe OR both --old-exe and --new-exe.")

    res = adapt_old_to_new(args.old_exe, args.new_exe, args.version, write=args.write, out_dir=args.out_dir)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
