"""Podmnožina MC6809 s cykly z tabulky D-1 programovacího manuálu.

Cykly v tabulce už zahrnují opcode a postbyte. Indexové režimy
přičítají jen příplatek z tabulky adresování. Vstup do IRQ je 18
cyklů podle obrázku 9 v datasheetu MC6809: skládání a čtení vektoru,
bez vykonání první instrukce obsluhy.
"""

from __future__ import annotations

E, F, H, I, N, Z, V, C = 0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01


class CpuError(Exception):
    pass


class Cpu:
    def __init__(self, read, write, irq=lambda: False) -> None:
        self.read = read
        self.write = write
        self.irq = irq
        self.svc_cycles = None
        self.svc_samples: list[int] = []
        self._pending_svc = False
        self.reset()

    def reset(self) -> None:
        self.a = self.b = self.dp = 0
        self.x = self.y = self.u = self.s = 0
        self.cc = I | F
        self.cycles = 0
        self.pc = self._r16(0xFFFE)

    @property
    def d(self) -> int:
        return (self.a << 8) | self.b

    @d.setter
    def d(self, value: int) -> None:
        self.a = (value >> 8) & 0xFF
        self.b = value & 0xFF

    def step(self) -> int:
        if self.irq() and not (self.cc & I):
            start = self.cycles
            self._stack_all()
            self.cc = (self.cc | I) & 0xFF
            self.pc = self._r16(0xFFF8)
            self.cycles += 18
            self._pending_svc = True
            self._svc_mark = start
            return 18
        cycles, was_rti = self._exec()
        self.cycles += cycles
        if was_rti and self._pending_svc:
            self.svc_cycles = self.cycles - self._svc_mark
            self.svc_samples.append(self.svc_cycles)
            self._pending_svc = False
        return cycles

    def _fetch(self) -> int:
        value = self.read(self.pc) & 0xFF
        self.pc = (self.pc + 1) & 0xFFFF
        return value

    def _fetch16(self) -> int:
        hi = self._fetch()
        return (hi << 8) | self._fetch()

    def _r8(self, addr: int) -> int:
        return self.read(addr & 0xFFFF) & 0xFF

    def _r16(self, addr: int) -> int:
        return (self._r8(addr) << 8) | self._r8(addr + 1)

    def _w8(self, addr: int, value: int) -> None:
        self.write(addr & 0xFFFF, value & 0xFF)

    def _w16(self, addr: int, value: int) -> None:
        self._w8(addr, value >> 8)
        self._w8(addr + 1, value)

    def _push8(self, which: str, value: int) -> None:
        sp = (getattr(self, which) - 1) & 0xFFFF
        setattr(self, which, sp)
        self._w8(sp, value)

    def _push16(self, which: str, value: int) -> None:
        self._push8(which, value)
        self._push8(which, value >> 8)

    def _pull8(self, which: str) -> int:
        sp = getattr(self, which)
        value = self._r8(sp)
        setattr(self, which, (sp + 1) & 0xFFFF)
        return value

    def _pull16(self, which: str) -> int:
        hi = self._pull8(which)
        return (hi << 8) | self._pull8(which)

    def _stack_all(self) -> None:
        self.cc = (self.cc | E) & 0xFF
        self._push16("s", self.pc)
        self._push16("s", self.u)
        self._push16("s", self.y)
        self._push16("s", self.x)
        self._push8("s", self.dp)
        self._push8("s", self.b)
        self._push8("s", self.a)
        self._push8("s", self.cc)

    def _flags_nz8(self, value: int, clear: int = N | Z | V) -> None:
        self.cc = (self.cc & ~clear) & 0xFF
        if value & 0x80:
            self.cc |= N
        if (value & 0xFF) == 0:
            self.cc |= Z

    def _flags_nz16(self, value: int, carry: int | None, overflow: int | None) -> None:
        self.cc &= ~(N | Z | V)
        if carry is not None:
            self.cc &= ~C
            if carry:
                self.cc |= C
        if overflow:
            self.cc |= V
        if value & 0x8000:
            self.cc |= N
        if (value & 0xFFFF) == 0:
            self.cc |= Z

    def _indexed(self) -> tuple[int, int]:
        post = self._fetch()
        names = ("x", "y", "u", "s")
        name = names[(post >> 5) & 3]
        ptr = getattr(self, name)
        if post < 0x80:
            off = post & 0x1F
            if off >= 16:
                off -= 32
            return (ptr + off) & 0xFFFF, 1
        indirect = bool(post & 0x10)
        mode = post & 0x0F
        writeback = None
        if mode == 0:
            ea, writeback, extra = ptr, (ptr + 1) & 0xFFFF, 2
        elif mode == 1:
            ea, writeback, extra = ptr, (ptr + 2) & 0xFFFF, 3
        elif mode == 2:
            writeback = (ptr - 1) & 0xFFFF
            ea, extra = writeback, 2
        elif mode == 3:
            writeback = (ptr - 2) & 0xFFFF
            ea, extra = writeback, 3
        elif mode == 4:
            ea, extra = ptr, 0
        elif mode == 5:
            off = self.b - 256 if self.b >= 128 else self.b
            ea, extra = (ptr + off) & 0xFFFF, 1
        elif mode == 6:
            off = self.a - 256 if self.a >= 128 else self.a
            ea, extra = (ptr + off) & 0xFFFF, 1
        elif mode == 8:
            off = self._fetch()
            if off >= 128:
                off -= 256
            ea, extra = (ptr + off) & 0xFFFF, 1
        elif mode == 9:
            off = self._fetch16()
            if off >= 0x8000:
                off -= 0x10000
            ea, extra = (ptr + off) & 0xFFFF, 4
        elif mode == 11:
            ea, extra = (ptr + self.d) & 0xFFFF, 4
        elif mode == 12:
            off = self._fetch()
            if off >= 128:
                off -= 256
            ea, extra = (self.pc + off) & 0xFFFF, 1
        elif mode == 13:
            off = self._fetch16()
            if off >= 0x8000:
                off -= 0x10000
            ea, extra = (self.pc + off) & 0xFFFF, 5
        elif mode == 15:
            ea = self._r16(self._fetch16())
            extra = 5
            indirect = False
        else:
            raise CpuError(f"index ${post:02X}")
        if writeback is not None:
            setattr(self, name, writeback)
        if indirect:
            if mode in (0, 2):
                raise CpuError("nepřípustný indirect")
            ea = self._r16(ea)
            extra += 3
        return ea & 0xFFFF, extra

    def _ea(self, mode: str) -> tuple[int | None, int | None, int]:
        if mode == "imm8":
            return None, self._fetch(), 0
        if mode == "imm16":
            return None, self._fetch16(), 0
        if mode == "dir":
            return ((self.dp << 8) | self._fetch()) & 0xFFFF, None, 0
        if mode == "ext":
            return self._fetch16(), None, 0
        if mode == "idx":
            addr, extra = self._indexed()
            return addr, None, extra
        raise CpuError(mode)

    def _val8(self, mode: str) -> tuple[int, int]:
        addr, imm, extra = self._ea(mode)
        if imm is not None:
            return imm, extra
        return self._r8(addr), extra  # type: ignore[arg-type]

    def _val16(self, mode: str) -> tuple[int, int]:
        addr, imm, extra = self._ea(mode)
        if imm is not None:
            return imm, extra
        return self._r16(addr), extra  # type: ignore[arg-type]

    def _store8(self, mode: str, value: int) -> int:
        addr, _, extra = self._ea(mode)
        self._w8(addr, value)  # type: ignore[arg-type]
        return extra

    def _store16(self, mode: str, value: int) -> int:
        addr, _, extra = self._ea(mode)
        self._w16(addr, value)  # type: ignore[arg-type]
        return extra

    def _exec(self) -> tuple[int, bool]:
        op = self._fetch()
        if op == 0x10:
            return self._page(0x10, self._fetch()), False
        if op == 0x11:
            return self._page(0x11, self._fetch()), False
        if op in _INH:
            return _INH[op](self), op == 0x3B
        if 0x20 <= op <= 0x2F:
            return self._branch(op, short=True), False
        if op == 0x8D:
            return self._bsr(short=True), False
        if op == 0x16:
            return self._lbranch(True), False
        if op == 0x17:
            return self._lbsr(), False
        if op in _OPS:
            kind, reg, mode, cycles = _OPS[op]
            return self._op(kind, reg, mode, cycles), False
        if op in _RMW:
            kind, mode, cycles = _RMW[op]
            return self._rmw(kind, mode, cycles), False
        if op in (0x0E, 0x6E, 0x7E):
            mode = {0x0E: "dir", 0x6E: "idx", 0x7E: "ext"}[op]
            base = {0x0E: 3, 0x6E: 3, 0x7E: 4}[op]
            addr, _, extra = self._ea(mode)
            self.pc = addr  # type: ignore[assignment]
            return base + extra, False
        if op in (0x9D, 0xAD, 0xBD):
            mode = {0x9D: "dir", 0xAD: "idx", 0xBD: "ext"}[op]
            base = {0x9D: 7, 0xAD: 7, 0xBD: 8}[op]
            addr, _, extra = self._ea(mode)
            self._push16("s", self.pc)
            self.pc = addr  # type: ignore[assignment]
            return base + extra, False
        if op in (0x30, 0x31, 0x32, 0x33):
            return self._lea(op), False
        if op in (0x34, 0x35, 0x36, 0x37):
            return self._pushpull(op), False
        raise CpuError(f"opcode ${op:02X} na ${((self.pc - 1) & 0xFFFF):04X}")

    def _page(self, page: int, op: int) -> int:
        key = (page << 8) | op
        if key == 0x103F:
            return self._swi(0xFFF4, set_i=False, set_f=False, cycles=20)
        if key == 0x113F:
            return self._swi(0xFFF2, set_i=False, set_f=False, cycles=20)
        if page == 0x10 and 0x20 <= op <= 0x2F:
            off = self._fetch16()
            if off >= 0x8000:
                off -= 0x10000
            if self._cond(op):
                self.pc = (self.pc + off) & 0xFFFF
                return 6
            return 5
        if key in _PAGE:
            kind, reg, mode, cycles = _PAGE[key]
            return self._op(kind, reg, mode, cycles)
        raise CpuError(f"opcode ${page:02X} ${op:02X}")

    def _op(self, kind: str, reg: str, mode: str, cycles: int) -> int:
        wide = reg in ("d", "x", "y", "u", "s")
        if kind == "ld":
            val, extra = self._val16(mode) if wide else self._val8(mode)
            self._set_reg(reg, val)
            if wide:
                self._flags_nz16(val, None, 0)
            else:
                self._flags_nz8(val)
            return cycles + extra
        if kind == "st":
            val = self._get_reg(reg)
            extra = self._store16(mode, val) if wide else self._store8(mode, val)
            if wide:
                self._flags_nz16(val, None, 0)
            else:
                self._flags_nz8(val)
            return cycles + extra
        if kind in ("add", "sub", "cmp"):
            if wide:
                val, extra = self._val16(mode)
                base = self._get_reg(reg)
                if kind == "add":
                    res = self._add(base, val, 16)
                else:
                    res = self._sub(base, val, 16)
                if kind != "cmp":
                    self._set_reg(reg, res)
                return cycles + extra
            val, extra = self._val8(mode)
            base = self._get_reg(reg)
            if kind == "add":
                res = self._add8(base, val)
            else:
                res = self._sub8(base, val)
            if kind != "cmp":
                self._set_reg(reg, res)
            return cycles + extra
        if kind in ("and", "ora", "eor", "bit"):
            val, extra = self._val8(mode)
            base = self._get_reg(reg)
            if kind == "and":
                res = base & val
            elif kind == "ora":
                res = base | val
            elif kind == "eor":
                res = base ^ val
            else:
                res = base & val
            self._flags_nz8(res)
            if kind != "bit":
                self._set_reg(reg, res)
            return cycles + extra
        raise CpuError(kind)

    def _add8(self, left: int, right: int) -> int:
        total = left + right
        res = total & 0xFF
        self.cc &= ~(H | N | Z | V | C)
        if ((left & 0x0F) + (right & 0x0F)) > 0x0F:
            self.cc |= H
        if total > 0xFF:
            self.cc |= C
        if (left ^ res) & (right ^ res) & 0x80:
            self.cc |= V
        if res & 0x80:
            self.cc |= N
        if res == 0:
            self.cc |= Z
        return res

    def _sub8(self, left: int, right: int) -> int:
        raw = left - right
        res = raw & 0xFF
        self.cc &= ~(N | Z | V | C)
        if raw < 0:
            self.cc |= C
        if (left ^ right) & (left ^ res) & 0x80:
            self.cc |= V
        if res & 0x80:
            self.cc |= N
        if res == 0:
            self.cc |= Z
        return res

    def _add(self, left: int, right: int, bits: int) -> int:
        mask = 0xFFFF
        sign = 0x8000
        total = left + right
        res = total & mask
        self.cc &= ~(N | Z | V | C)
        if total > mask:
            self.cc |= C
        if (left ^ res) & (right ^ res) & sign:
            self.cc |= V
        if res & sign:
            self.cc |= N
        if res == 0:
            self.cc |= Z
        return res

    def _sub(self, left: int, right: int, bits: int) -> int:
        raw = left - right
        res = raw & 0xFFFF
        self.cc &= ~(N | Z | V | C)
        if raw < 0:
            self.cc |= C
        if (left ^ right) & (left ^ res) & 0x8000:
            self.cc |= V
        if res & 0x8000:
            self.cc |= N
        if res == 0:
            self.cc |= Z
        return res

    def _get_reg(self, name: str) -> int:
        if name == "d":
            return self.d
        return getattr(self, name)

    def _set_reg(self, name: str, value: int) -> None:
        if name == "d":
            self.d = value
        elif name in ("a", "b", "dp"):
            setattr(self, name, value & 0xFF)
        else:
            setattr(self, name, value & 0xFFFF)

    def _rmw(self, kind: str, mode: str, cycles: int) -> int:
        addr, _, extra = self._ea(mode)
        old = self._r8(addr)  # type: ignore[arg-type]
        new, touch = self._alu_unary(kind, old)
        if touch:
            self._w8(addr, new)  # type: ignore[arg-type]
        return cycles + extra

    def _alu_unary(self, kind: str, old: int) -> tuple[int, bool]:
        if kind == "inc":
            new = (old + 1) & 0xFF
            self._flags_nz8(new)
            if old == 0x7F:
                self.cc |= V
            return new, True
        if kind == "dec":
            new = (old - 1) & 0xFF
            self._flags_nz8(new)
            if old == 0x80:
                self.cc |= V
            return new, True
        if kind == "clr":
            self.cc = (self.cc & ~(N | V | C)) | Z
            return 0, True
        if kind == "com":
            new = (~old) & 0xFF
            self._flags_nz8(new)
            self.cc |= C
            return new, True
        if kind == "neg":
            new = (-old) & 0xFF
            self.cc &= ~(N | Z | V | C)
            if old != 0:
                self.cc |= C
            if old == 0x80:
                self.cc |= V
            if new & 0x80:
                self.cc |= N
            if new == 0:
                self.cc |= Z
            return new, True
        if kind == "tst":
            self._flags_nz8(old)
            self.cc &= ~C
            return old, False
        if kind == "lsr":
            new = old >> 1
            carry = old & 1
            self._shift_flags(new, carry)
            return new, True
        if kind == "asr":
            new = (old >> 1) | (old & 0x80)
            self._shift_flags(new, old & 1)
            return new, True
        if kind == "asl":
            new = (old << 1) & 0xFF
            carry = 1 if old & 0x80 else 0
            self._shift_flags(new, carry)
            return new, True
        if kind == "rol":
            carry_in = 1 if self.cc & C else 0
            new = ((old << 1) | carry_in) & 0xFF
            self._shift_flags(new, 1 if old & 0x80 else 0)
            return new, True
        if kind == "ror":
            carry_in = 0x80 if self.cc & C else 0
            new = (old >> 1) | carry_in
            self._shift_flags(new, old & 1)
            return new, True
        raise CpuError(kind)

    def _shift_flags(self, new: int, carry: int) -> None:
        self.cc &= ~(N | Z | V | C)
        if carry:
            self.cc |= C
        if new & 0x80:
            self.cc |= N
        if new == 0:
            self.cc |= Z
        if bool(new & 0x80) != bool(carry):
            self.cc |= V

    def _cond(self, op: int) -> bool:
        n, z, v, c = bool(self.cc & N), bool(self.cc & Z), bool(self.cc & V), bool(self.cc & C)
        return {
            0x20: True,
            0x21: False,
            0x22: (not c) and (not z),
            0x23: c or z,
            0x24: not c,
            0x25: c,
            0x26: not z,
            0x27: z,
            0x28: not v,
            0x29: v,
            0x2A: not n,
            0x2B: n,
            0x2C: n == v,
            0x2D: n != v,
            0x2E: (n == v) and (not z),
            0x2F: (n != v) or z,
        }[op]

    def _branch(self, op: int, short: bool) -> int:
        off = self._fetch()
        if off >= 128:
            off -= 256
        if self._cond(op):
            self.pc = (self.pc + off) & 0xFFFF
        return 3

    def _lbranch(self, always: bool) -> int:
        off = self._fetch16()
        if off >= 0x8000:
            off -= 0x10000
        self.pc = (self.pc + off) & 0xFFFF
        return 5

    def _bsr(self, short: bool) -> int:
        off = self._fetch()
        if off >= 128:
            off -= 256
        self._push16("s", self.pc)
        self.pc = (self.pc + off) & 0xFFFF
        return 7

    def _lbsr(self) -> int:
        off = self._fetch16()
        if off >= 0x8000:
            off -= 0x10000
        self._push16("s", self.pc)
        self.pc = (self.pc + off) & 0xFFFF
        return 9

    def _lea(self, op: int) -> int:
        addr, extra = self._indexed()
        names = {0x30: "x", 0x31: "y", 0x32: "s", 0x33: "u"}
        setattr(self, names[op], addr)
        if op in (0x30, 0x31):
            if addr == 0:
                self.cc |= Z
            else:
                self.cc &= ~Z
        return 4 + extra

    def _pushpull(self, op: int) -> int:
        mask = self._fetch()
        use_s = op in (0x34, 0x35)
        which = "s" if use_s else "u"
        pushing = op in (0x34, 0x36)
        other = self.u if use_s else self.s
        order = (
            (0x80, "pc"),
            (0x40, "other"),
            (0x20, "y"),
            (0x10, "x"),
            (0x08, "dp"),
            (0x04, "b"),
            (0x02, "a"),
            (0x01, "cc"),
        )
        moved = 0
        if pushing:
            for bit, name in order:
                if not mask & bit:
                    continue
                if name == "pc":
                    self._push16(which, self.pc)
                    moved += 2
                elif name == "other":
                    self._push16(which, other)
                    moved += 2
                elif name in ("y", "x"):
                    self._push16(which, getattr(self, name))
                    moved += 2
                else:
                    self._push8(which, getattr(self, name))
                    moved += 1
        else:
            for bit, name in reversed(order):
                if not mask & bit:
                    continue
                if name == "pc":
                    self.pc = self._pull16(which)
                    moved += 2
                elif name == "other":
                    if use_s:
                        self.u = self._pull16(which)
                    else:
                        self.s = self._pull16(which)
                    moved += 2
                elif name in ("y", "x"):
                    setattr(self, name, self._pull16(which))
                    moved += 2
                else:
                    setattr(self, name, self._pull8(which))
                    moved += 1
        return 5 + moved

    def _swi(self, vector: int, set_i: bool, set_f: bool, cycles: int) -> int:
        self._stack_all()
        if set_i:
            self.cc |= I
        if set_f:
            self.cc |= F
        self.pc = self._r16(vector)
        return cycles

    def _tfr_code_get(self, code: int) -> int:
        return {
            0: self.d, 1: self.x, 2: self.y, 3: self.u, 4: self.s, 5: self.pc,
            8: self.a, 9: self.b, 0xA: self.cc, 0xB: self.dp,
        }[code]

    def _tfr_code_set(self, code: int, value: int) -> None:
        if code == 0:
            self.d = value
        elif code == 1:
            self.x = value
        elif code == 2:
            self.y = value
        elif code == 3:
            self.u = value
        elif code == 4:
            self.s = value
        elif code == 5:
            self.pc = value
        elif code == 8:
            self.a = value & 0xFF
        elif code == 9:
            self.b = value & 0xFF
        elif code == 0xA:
            self.cc = value & 0xFF
        elif code == 0xB:
            self.dp = value & 0xFF
        else:
            raise CpuError(f"tfr {code}")

    def _inh_neg(self, reg: str) -> int:
        self._set_reg(reg, self._alu_unary("neg", self._get_reg(reg))[0])
        return 2

    def _inh_com(self, reg: str) -> int:
        self._set_reg(reg, self._alu_unary("com", self._get_reg(reg))[0])
        return 2

    def _inh_shift(self, reg: str, kind: str) -> int:
        self._set_reg(reg, self._alu_unary(kind, self._get_reg(reg))[0])
        return 2

    def _inh_inc(self, reg: str, delta: int) -> int:
        old = self._get_reg(reg)
        kind = "inc" if delta > 0 else "dec"
        self._set_reg(reg, self._alu_unary(kind, old)[0])
        return 2

    def _inh_tst(self, reg: str) -> int:
        self._alu_unary("tst", self._get_reg(reg))
        return 2

    def _inh_clr(self, reg: str) -> int:
        self._set_reg(reg, 0)
        self.cc = (self.cc & ~(N | V | C)) | Z
        return 2


def _build_inh() -> dict:
    cpu = Cpu  # noqa: methods bound below via lambdas on the instance

    def unary(name, method):
        def run(self, method=method, name=name):
            return method(self, name)
        return run

    table = {
        0x12: lambda self: 2,
        0x39: lambda self: (_rts(self), 5)[1],
        0x3B: lambda self: _rti(self),
        0x3D: lambda self: _mul(self),
        0x3A: lambda self: _abx(self),
        0x1D: lambda self: _sex(self),
        0x19: lambda self: _daa(self),
        0x3F: lambda self: self._swi(0xFFFA, True, True, 19),
        0x1A: lambda self: _cc(self, True),
        0x1C: lambda self: _cc(self, False),
        0x1E: lambda self: _exg(self),
        0x1F: lambda self: _tfr(self),
    }
    pairs = (
        (0x40, "a", "neg"), (0x50, "b", "neg"),
        (0x43, "a", "com"), (0x53, "b", "com"),
        (0x44, "a", "lsr"), (0x54, "b", "lsr"),
        (0x46, "a", "ror"), (0x56, "b", "ror"),
        (0x47, "a", "asr"), (0x57, "b", "asr"),
        (0x48, "a", "asl"), (0x58, "b", "asl"),
        (0x49, "a", "rol"), (0x59, "b", "rol"),
        (0x4A, "a", "dec"), (0x5A, "b", "dec"),
        (0x4C, "a", "inc"), (0x5C, "b", "inc"),
        (0x4D, "a", "tst"), (0x5D, "b", "tst"),
        (0x4F, "a", "clr"), (0x5F, "b", "clr"),
    )
    for opcode, reg, kind in pairs:
        table[opcode] = _inh_bind(reg, kind)
    return table


def _inh_bind(reg: str, kind: str):
    def run(self, reg=reg, kind=kind):
        if kind == "neg":
            return self._inh_neg(reg)
        if kind == "com":
            return self._inh_com(reg)
        if kind in ("lsr", "ror", "asr", "asl", "rol"):
            return self._inh_shift(reg, kind)
        if kind == "inc":
            return self._inh_inc(reg, 1)
        if kind == "dec":
            return self._inh_inc(reg, -1)
        if kind == "tst":
            return self._inh_tst(reg)
        if kind == "clr":
            return self._inh_clr(reg)
        raise CpuError(kind)
    return run


def _rts(self: Cpu) -> None:
    self.pc = self._pull16("s")


def _rti(self: Cpu) -> int:
    self.cc = self._pull8("s")
    if self.cc & E:
        self.a = self._pull8("s")
        self.b = self._pull8("s")
        self.dp = self._pull8("s")
        self.x = self._pull16("s")
        self.y = self._pull16("s")
        self.u = self._pull16("s")
        self.pc = self._pull16("s")
        return 15
    self.pc = self._pull16("s")
    return 6


def _mul(self: Cpu) -> int:
    carry = 1 if self.b & 0x80 else 0
    self.d = (self.a * self.b) & 0xFFFF
    self.cc &= ~(Z | C)
    if self.d == 0:
        self.cc |= Z
    if carry:
        self.cc |= C
    return 11


def _abx(self: Cpu) -> int:
    self.x = (self.x + self.b) & 0xFFFF
    return 3


def _sex(self: Cpu) -> int:
    self.a = 0xFF if self.b & 0x80 else 0x00
    self._flags_nz8(self.a if False else self.b if self.a == 0 else self.a)
    # N follows A after sign extend, which matches B's sign. Z follows D == 0,
    # i.e. both bytes zero, so Z is set only when B is 0 (A becomes 0 too).
    self.cc &= ~(N | Z | V)
    if self.a & 0x80:
        self.cc |= N
    if self.d == 0:
        self.cc |= Z
    return 2


def _daa(self: Cpu) -> int:
    value = self.a
    adj = 0
    low = value & 0x0F
    if (self.cc & H) or low > 9:
        adj |= 0x06
    if (self.cc & C) or value > 0x99 or (value > 0x89 and low > 9):
        adj |= 0x60
    total = value + adj
    self.a = total & 0xFF
    if adj & 0x60 or total > 0xFF:
        self.cc |= C
    self.cc &= ~(N | Z)
    if self.a & 0x80:
        self.cc |= N
    if self.a == 0:
        self.cc |= Z
    return 2


def _cc(self: Cpu, union: bool) -> int:
    value = self._fetch()
    if union:
        self.cc |= value
    else:
        self.cc &= value
    self.cc &= 0xFF
    return 3


def _exg(self: Cpu) -> int:
    post = self._fetch()
    src, dst = post >> 4, post & 0x0F
    left, right = self._tfr_code_get(src), self._tfr_code_get(dst)
    self._tfr_code_set(dst, left)
    self._tfr_code_set(src, right)
    return 8


def _tfr(self: Cpu) -> int:
    post = self._fetch()
    src, dst = post >> 4, post & 0x0F
    self._tfr_code_set(dst, self._tfr_code_get(src))
    return 6


def _ops() -> dict:
    rows = [
        ("ld", "a", 0x86, (2, 4, 4, 5), True),
        ("ld", "b", 0xC6, (2, 4, 4, 5), True),
        ("add", "a", 0x8B, (2, 4, 4, 5), True),
        ("add", "b", 0xCB, (2, 4, 4, 5), True),
        ("sub", "a", 0x80, (2, 4, 4, 5), True),
        ("sub", "b", 0xC0, (2, 4, 4, 5), True),
        ("cmp", "a", 0x81, (2, 4, 4, 5), True),
        ("cmp", "b", 0xC1, (2, 4, 4, 5), True),
        ("and", "a", 0x84, (2, 4, 4, 5), True),
        ("and", "b", 0xC4, (2, 4, 4, 5), True),
        ("ora", "a", 0x8A, (2, 4, 4, 5), True),
        ("ora", "b", 0xCA, (2, 4, 4, 5), True),
        ("eor", "a", 0x88, (2, 4, 4, 5), True),
        ("eor", "b", 0xC8, (2, 4, 4, 5), True),
        ("bit", "a", 0x85, (2, 4, 4, 5), True),
        ("bit", "b", 0xC5, (2, 4, 4, 5), True),
        ("st", "a", 0x87, (None, 4, 4, 5), False),
        ("st", "b", 0xC7, (None, 4, 4, 5), False),
        ("ld", "d", 0xCC, (3, 5, 5, 6), True),
        ("ld", "x", 0x8E, (3, 5, 5, 6), True),
        ("ld", "u", 0xCE, (3, 5, 5, 6), True),
        ("add", "d", 0xC3, (4, 6, 6, 7), True),
        ("sub", "d", 0x83, (4, 6, 6, 7), True),
        ("cmp", "x", 0x8C, (4, 6, 6, 7), True),
        ("st", "d", 0xCD, (None, 5, 5, 6), False),
        ("st", "x", 0x8F, (None, 5, 5, 6), False),
        ("st", "u", 0xCF, (None, 5, 5, 6), False),
    ]
    modes = ("imm", "dir", "idx", "ext")
    out = {}
    for kind, reg, base, cycles, has_imm in rows:
        wide = reg in ("d", "x", "u")
        for index, mode in enumerate(modes):
            if cycles[index] is None:
                continue
            opcode = base + index * 0x10
            real = mode + ("16" if wide and mode == "imm" else "8" if mode == "imm" else "")
            if mode == "imm":
                real = "imm16" if wide else "imm8"
            out[opcode] = (kind, reg, real, cycles[index])
    return out


def _page_ops() -> dict:
    rows = [
        (0x108E, "ld", "y", "imm16", 4),
        (0x109E, "ld", "y", "dir", 6),
        (0x10AE, "ld", "y", "idx", 6),
        (0x10BE, "ld", "y", "ext", 7),
        (0x10CE, "ld", "s", "imm16", 4),
        (0x10DE, "ld", "s", "dir", 6),
        (0x10EE, "ld", "s", "idx", 6),
        (0x10FE, "ld", "s", "ext", 7),
        (0x108C, "cmp", "y", "imm16", 5),
        (0x109C, "cmp", "y", "dir", 7),
        (0x10AC, "cmp", "y", "idx", 7),
        (0x10BC, "cmp", "y", "ext", 8),
        (0x1083, "cmp", "d", "imm16", 5),
        (0x1093, "cmp", "d", "dir", 7),
        (0x10A3, "cmp", "d", "idx", 7),
        (0x10B3, "cmp", "d", "ext", 8),
        (0x109F, "st", "y", "dir", 6),
        (0x10AF, "st", "y", "idx", 6),
        (0x10BF, "st", "y", "ext", 7),
        (0x10DF, "st", "s", "dir", 6),
        (0x10EF, "st", "s", "idx", 6),
        (0x10FF, "st", "s", "ext", 7),
    ]
    return {op: (kind, reg, mode, cycles) for op, kind, reg, mode, cycles in rows}


def _rmw() -> dict:
    kinds = {
        0x0: "neg", 0x3: "com", 0x4: "lsr", 0x6: "ror", 0x7: "asr",
        0x8: "asl", 0x9: "rol", 0xA: "dec", 0xC: "inc", 0xD: "tst", 0xF: "clr",
    }
    out = {}
    for low, kind in kinds.items():
        out[0x00 + low] = (kind, "dir", 6)
        out[0x60 + low] = (kind, "idx", 6)
        out[0x70 + low] = (kind, "ext", 7)
    return out


_OPS = _ops()
_PAGE = _page_ops()
_RMW = _rmw()
_INH = _build_inh()
