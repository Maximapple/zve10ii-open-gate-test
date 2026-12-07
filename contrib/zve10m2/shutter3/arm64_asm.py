"""Minimal ARM64 assembler for ZV-E10 II .rela.dyn RX cave codegen."""
import struct
from typing import Dict, List, Tuple

COND = {
    "eq": 0x0, "ne": 0x1, "hs": 0x2, "cs": 0x2, "lo": 0x3, "cc": 0x3,
    "mi": 0x4, "pl": 0x5, "vs": 0x6, "vc": 0x7, "hi": 0x8, "ls": 0x9,
    "ge": 0xA, "lt": 0xB, "gt": 0xC, "le": 0xD, "al": 0xE,
}


def reg(name: str) -> Tuple[int, int]:
    if name in ("sp", "xzr"):
        return 31, 1
    if name in ("wsp", "wzr"):
        return 31, 0
    if name[0] in ("x", "X"):
        return int(name[1:]), 1
    if name[0] in ("w", "W"):
        return int(name[1:]), 0
    raise ValueError(f"bad reg {name}")


def encode_b(from_va: int, to_va: int) -> bytes:
    return struct.pack("<I", 0x14000000 | (((to_va - from_va) >> 2) & 0x3FFFFFF))


def encode_bl(from_va: int, to_va: int) -> bytes:
    return struct.pack("<I", 0x94000000 | (((to_va - from_va) >> 2) & 0x3FFFFFF))


class Asm:
    def __init__(self, base: int):
        self.base = base
        self.buf = bytearray()
        self.labels: Dict[str, int] = {}
        self.fixups: List[Tuple[int, str, str, dict]] = []

    def pc(self) -> int:
        return self.base + len(self.buf)

    def align(self, n: int) -> None:
        while len(self.buf) % n:
            self.buf.append(0)

    def label(self, name: str) -> int:
        assert name not in self.labels, f"duplicate label {name}"
        self.labels[name] = self.pc()
        return self.labels[name]

    def emit32(self, word: int) -> None:
        self.buf += struct.pack("<I", word & 0xFFFFFFFF)

    def bytes_data(self, b: bytes) -> None:
        self.buf += b

    def ret(self) -> None:
        self.emit32(0xD65F03C0)

    def b(self, target) -> None:
        if isinstance(target, str):
            self.fixups.append((len(self.buf), "b", target, {}))
            self.emit32(0)
        else:
            self.emit32(0x14000000 | (((target - self.pc()) >> 2) & 0x3FFFFFF))

    def bl(self, target) -> None:
        if isinstance(target, str):
            self.fixups.append((len(self.buf), "bl", target, {}))
            self.emit32(0)
        else:
            self.emit32(0x94000000 | (((target - self.pc()) >> 2) & 0x3FFFFFF))

    def b_cond(self, cond: str, target) -> None:
        c = COND[cond]
        if isinstance(target, str):
            self.fixups.append((len(self.buf), "b_cond", target, {"c": c}))
            self.emit32(0)
        else:
            self.emit32(0x54000000 | ((((target - self.pc()) >> 2) & 0x7FFFF) << 5) | c)

    def cbz(self, rt: str, target) -> None:
        r, sf = reg(rt)
        self.fixups.append((len(self.buf), "cbz", target, {"r": r, "sf": sf}))
        self.emit32(0)

    def cbnz(self, rt: str, target) -> None:
        r, sf = reg(rt)
        self.fixups.append((len(self.buf), "cbnz", target, {"r": r, "sf": sf}))
        self.emit32(0)

    def adr(self, rd: str, target) -> None:
        r, _ = reg(rd)
        if isinstance(target, str):
            self.fixups.append((len(self.buf), "adr", target, {"r": r}))
            self.emit32(0)
        else:
            delta = target - self.pc()
            self.emit32(0x10000000 | ((delta & 3) << 29) | (((delta >> 2) & 0x7FFFF) << 5) | r)

    def adrp_add(self, rd: str, target: int) -> None:
        r, _ = reg(rd)
        pc_page = self.pc() & ~0xFFF
        t_page = target & ~0xFFF
        delta = (t_page - pc_page) >> 12
        self.emit32(0x90000000 | ((delta & 3) << 29) | (((delta >> 2) & 0x7FFFF) << 5) | r)
        lo = target & 0xFFF
        if lo:
            self.add_imm(rd, rd, lo)

    def mov_reg(self, rd: str, rm: str) -> None:
        d, sf = reg(rd)
        m, _ = reg(rm)
        if rd == "sp" or rm == "sp":
            self.add_imm(rd, rm, 0)
        else:
            self.emit32((sf << 31) | 0x2A0003E0 | (m << 16) | d)

    def movz(self, rd: str, imm16: int, shift: int = 0) -> None:
        d, sf = reg(rd)
        self.emit32((sf << 31) | 0x52800000 | ((shift // 16) << 21) | ((imm16 & 0xFFFF) << 5) | d)

    def movk(self, rd: str, imm16: int, shift: int = 0) -> None:
        d, sf = reg(rd)
        self.emit32((sf << 31) | 0x72800000 | ((shift // 16) << 21) | ((imm16 & 0xFFFF) << 5) | d)

    def mov_imm(self, rd: str, val: int) -> None:
        _, sf = reg(rd)
        bits = 64 if sf else 32
        val &= (1 << bits) - 1
        self.movz(rd, val & 0xFFFF, 0)
        for sh in range(16, bits, 16):
            part = (val >> sh) & 0xFFFF
            if part:
                self.movk(rd, part, sh)

    def add_imm(self, rd: str, rn: str, imm12: int, lsl12: int = 0) -> None:
        d, sf = reg(rd)
        n, _ = reg(rn)
        self.emit32((sf << 31) | 0x11000000 | (lsl12 << 22) | ((imm12 & 0xFFF) << 10) | (n << 5) | d)

    def sub_imm(self, rd: str, rn: str, imm12: int, lsl12: int = 0) -> None:
        d, sf = reg(rd)
        n, _ = reg(rn)
        self.emit32((sf << 31) | 0x51000000 | (lsl12 << 22) | ((imm12 & 0xFFF) << 10) | (n << 5) | d)

    def add_reg(self, rd: str, rn: str, rm: str, lsl: int = 0) -> None:
        d, sf = reg(rd)
        n, _ = reg(rn)
        m, _ = reg(rm)
        self.emit32((sf << 31) | 0x0B000000 | (m << 16) | ((lsl & 0x3F) << 10) | (n << 5) | d)

    def add_uxtw(self, rd: str, rn: str, rm: str, lsl: int = 0) -> None:
        d, sf = reg(rd)
        n, _ = reg(rn)
        m, _ = reg(rm)
        assert sf == 1
        self.emit32(0x8B204000 | (m << 16) | (lsl << 10) | (n << 5) | d)

    def sub_reg(self, rd: str, rn: str, rm: str) -> None:
        d, sf = reg(rd)
        n, _ = reg(rn)
        m, _ = reg(rm)
        self.emit32((sf << 31) | 0x4B000000 | (m << 16) | (n << 5) | d)

    def cmp_reg(self, rn: str, rm: str) -> None:
        n, sf = reg(rn)
        m, _ = reg(rm)
        self.emit32((sf << 31) | 0x6B00001F | (m << 16) | (n << 5))

    def cmp_imm(self, rn: str, imm12: int) -> None:
        n, sf = reg(rn)
        self.emit32((sf << 31) | 0x7100001F | ((imm12 & 0xFFF) << 10) | (n << 5))

    def mul(self, rd: str, rn: str, rm: str) -> None:
        d, sf = reg(rd)
        n, _ = reg(rn)
        m, _ = reg(rm)
        self.emit32((sf << 31) | 0x1B007C00 | (m << 16) | (n << 5) | d)

    def umull(self, rd: str, rn: str, rm: str) -> None:
        d, sf = reg(rd)
        n, _ = reg(rn)
        m, _ = reg(rm)
        assert sf == 1
        self.emit32(0x9BA07C00 | (m << 16) | (n << 5) | d)

    def udiv(self, rd: str, rn: str, rm: str) -> None:
        d, sf = reg(rd)
        n, _ = reg(rn)
        m, _ = reg(rm)
        self.emit32((sf << 31) | 0x1AC00800 | (m << 16) | (n << 5) | d)

    def lsl_imm(self, rd: str, rn: str, shift: int) -> None:
        d, sf = reg(rd)
        n, _ = reg(rn)
        if sf:
            immr = (64 - shift) & 63
            imms = 63 - shift
            self.emit32(0xD3400000 | (immr << 16) | (imms << 10) | (n << 5) | d)
        else:
            immr = (32 - shift) & 31
            imms = 31 - shift
            self.emit32(0x53000000 | (immr << 16) | (imms << 10) | (n << 5) | d)

    def lsr_imm(self, rd: str, rn: str, shift: int) -> None:
        d, sf = reg(rd)
        n, _ = reg(rn)
        if sf:
            self.emit32(0xD340FC00 | (shift << 16) | (n << 5) | d)
        else:
            self.emit32(0x53007C00 | (shift << 16) | (n << 5) | d)

    def tst_low8(self, rn: str) -> None:
        n, _ = reg(rn)
        self.emit32(0x72001C1F | (n << 5))

    def eor_imm1(self, rd: str, rn: str) -> None:
        d, sf = reg(rd)
        n, _ = reg(rn)
        assert sf == 0
        self.emit32(0x52000000 | (n << 5) | d)

    def csel(self, rd: str, rn: str, rm: str, cond: str) -> None:
        d, sf = reg(rd)
        n, _ = reg(rn)
        m, _ = reg(rm)
        self.emit32((sf << 31) | 0x1A800000 | (m << 16) | (COND[cond] << 12) | (n << 5) | d)

    def ldr_uoff(self, rt: str, rn: str, off: int) -> None:
        t, sf = reg(rt)
        n, _ = reg(rn)
        sz = 3 if sf else 2
        self.emit32((sz << 30) | 0x39400000 | (((off >> sz) & 0xFFF) << 10) | (n << 5) | t)

    def str_uoff(self, rt: str, rn: str, off: int) -> None:
        t, sf = reg(rt)
        n, _ = reg(rn)
        sz = 3 if sf else 2
        self.emit32((sz << 30) | 0x39000000 | (((off >> sz) & 0xFFF) << 10) | (n << 5) | t)

    def ldrb_uoff(self, rt: str, rn: str, off: int) -> None:
        t, _ = reg(rt)
        n, _ = reg(rn)
        self.emit32(0x39400000 | ((off & 0xFFF) << 10) | (n << 5) | t)

    def strb_uoff(self, rt: str, rn: str, off: int) -> None:
        t, _ = reg(rt)
        n, _ = reg(rn)
        self.emit32(0x39000000 | ((off & 0xFFF) << 10) | (n << 5) | t)

    def ldr_w_idx(self, rt: str, rn: str, rm: str) -> None:
        t, _ = reg(rt)
        n, _ = reg(rn)
        m, _ = reg(rm)
        self.emit32(0xB8605800 | (m << 16) | (n << 5) | t)

    def ldr_x_idx(self, rt: str, rn: str, rm: str) -> None:
        t, sf = reg(rt)
        n, _ = reg(rn)
        m, m_sf = reg(rm)
        assert sf == 1 and m_sf == 1
        self.emit32(0xF8607800 | (m << 16) | (n << 5) | t)

    def ldrh_idx(self, rt: str, rn: str, rm: str) -> None:
        t, _ = reg(rt)
        n, _ = reg(rn)
        m, _ = reg(rm)
        self.emit32(0x78605800 | (m << 16) | (n << 5) | t)

    def ldrb_idx(self, rt: str, rn: str, rm: str) -> None:
        t, _ = reg(rt)
        n, _ = reg(rn)
        m, _ = reg(rm)
        self.emit32(0x38604800 | (m << 16) | (n << 5) | t)

    def stp_pre(self, rt1: str, rt2: str, rn: str, imm: int) -> None:
        t1, sf = reg(rt1)
        t2, _ = reg(rt2)
        n, _ = reg(rn)
        sh = 3 if sf else 2
        imm7 = (imm >> sh) & 0x7F
        self.emit32((sf << 31) | 0x29800000 | (imm7 << 15) | (t2 << 10) | (n << 5) | t1)

    def ldp_post(self, rt1: str, rt2: str, rn: str, imm: int) -> None:
        t1, sf = reg(rt1)
        t2, _ = reg(rt2)
        n, _ = reg(rn)
        sh = 3 if sf else 2
        imm7 = (imm >> sh) & 0x7F
        self.emit32((sf << 31) | 0x28C00000 | (imm7 << 15) | (t2 << 10) | (n << 5) | t1)

    def stp_uoff(self, rt1: str, rt2: str, rn: str, imm: int) -> None:
        t1, sf = reg(rt1)
        t2, _ = reg(rt2)
        n, _ = reg(rn)
        sh = 3 if sf else 2
        imm7 = (imm >> sh) & 0x7F
        self.emit32((sf << 31) | 0x29000000 | (imm7 << 15) | (t2 << 10) | (n << 5) | t1)

    def ldp_uoff(self, rt1: str, rt2: str, rn: str, imm: int) -> None:
        t1, sf = reg(rt1)
        t2, _ = reg(rt2)
        n, _ = reg(rn)
        sh = 3 if sf else 2
        imm7 = (imm >> sh) & 0x7F
        self.emit32((sf << 31) | 0x29400000 | (imm7 << 15) | (t2 << 10) | (n << 5) | t1)

    def finalize(self) -> bytes:
        for off, kind, tgt, extra in self.fixups:
            pc = self.base + off
            target = self.labels[tgt]
            delta = target - pc
            if kind == "b":
                w = 0x14000000 | ((delta >> 2) & 0x3FFFFFF)
            elif kind == "bl":
                w = 0x94000000 | ((delta >> 2) & 0x3FFFFFF)
            elif kind == "b_cond":
                w = 0x54000000 | (((delta >> 2) & 0x7FFFF) << 5) | extra["c"]
            elif kind == "cbz":
                w = (extra["sf"] << 31) | 0x34000000 | (((delta >> 2) & 0x7FFFF) << 5) | extra["r"]
            elif kind == "cbnz":
                w = (extra["sf"] << 31) | 0x35000000 | (((delta >> 2) & 0x7FFFF) << 5) | extra["r"]
            elif kind == "adr":
                w = 0x10000000 | ((delta & 3) << 29) | (((delta >> 2) & 0x7FFFF) << 5) | extra["r"]
            else:
                raise ValueError(kind)
            struct.pack_into("<I", self.buf, off, w)
        return bytes(self.buf)
