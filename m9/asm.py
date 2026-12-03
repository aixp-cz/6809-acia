"""Dvouprůchodový assembler pro podmnožinu 6809, kterou používá ROM."""

from __future__ import annotations

import re

REGS16 = {"x": 0, "y": 1, "u": 2, "s": 3}
TFR = {
    "d": 0, "x": 1, "y": 2, "u": 3, "s": 4, "pc": 5,
    "a": 8, "b": 9, "cc": 0xA, "dp": 0xB,
}
PUSH = {"cc": 0x01, "a": 0x02, "b": 0x04, "d": 0x06, "dp": 0x08,
        "x": 0x10, "y": 0x20, "u": 0x40, "s": 0x40, "pc": 0x80}

# (imm, dir, idx, ext) nebo None. Velikost immediate 1 nebo 2.
OPS8 = {
    "lda": (0x86, 0x96, 0xA6, 0xB6, 1),
    "ldb": (0xC6, 0xD6, 0xE6, 0xF6, 1),
    "adda": (0x8B, 0x9B, 0xAB, 0xBB, 1),
    "addb": (0xCB, 0xDB, 0xEB, 0xFB, 1),
    "suba": (0x80, 0x90, 0xA0, 0xB0, 1),
    "subb": (0xC0, 0xD0, 0xE0, 0xF0, 1),
    "cmpa": (0x81, 0x91, 0xA1, 0xB1, 1),
    "cmpb": (0xC1, 0xD1, 0xE1, 0xF1, 1),
    "anda": (0x84, 0x94, 0xA4, 0xB4, 1),
    "andb": (0xC4, 0xD4, 0xE4, 0xF4, 1),
    "ora": (0x8A, 0x9A, 0xAA, 0xBA, 1),
    "orb": (0xCA, 0xDA, 0xEA, 0xFA, 1),
    "eora": (0x88, 0x98, 0xA8, 0xB8, 1),
    "eorb": (0xC8, 0xD8, 0xE8, 0xF8, 1),
    "bita": (0x85, 0x95, 0xA5, 0xB5, 1),
    "bitb": (0xC5, 0xD5, 0xE5, 0xF5, 1),
    "sta": (None, 0x97, 0xA7, 0xB7, 0),
    "stb": (None, 0xD7, 0xE7, 0xF7, 0),
}
OPS16 = {
    "ldd": (0xCC, 0xDC, 0xEC, 0xFC, 2),
    "ldx": (0x8E, 0x9E, 0xAE, 0xBE, 2),
    "ldu": (0xCE, 0xDE, 0xEE, 0xFE, 2),
    "ldy": (0x108E, 0x109E, 0x10AE, 0x10BE, 2),
    "lds": (0x10CE, 0x10DE, 0x10EE, 0x10FE, 2),
    "addd": (0xC3, 0xD3, 0xE3, 0xF3, 2),
    "subd": (0x83, 0x93, 0xA3, 0xB3, 2),
    "cmpx": (0x8C, 0x9C, 0xAC, 0xBC, 2),
    "cmpy": (0x108C, 0x109C, 0x10AC, 0x10BC, 2),
    "cmpd": (0x1083, 0x1093, 0x10A3, 0x10B3, 2),
    "std": (None, 0xDD, 0xED, 0xFD, 0),
    "stx": (None, 0x9F, 0xAF, 0xBF, 0),
    "stu": (None, 0xDF, 0xEF, 0xFF, 0),
    "sty": (None, 0x109F, 0x10AF, 0x10BF, 0),
    "sts": (None, 0x10DF, 0x10EF, 0x10FF, 0),
}
INH = {
    "nop": (0x12,), "rts": (0x39,), "rti": (0x3B,), "mul": (0x3D,),
    "abx": (0x3A,), "sex": (0x1D,), "daa": (0x19,), "swi": (0x3F,),
    "clra": (0x4F,), "clrb": (0x5F,), "inca": (0x4C,), "incb": (0x5C,),
    "deca": (0x4A,), "decb": (0x5A,), "tsta": (0x4D,), "tstb": (0x5D,),
    "lsla": (0x48,), "lslb": (0x58,), "lsra": (0x44,), "lsrb": (0x54,),
    "rola": (0x49,), "rolb": (0x59,), "rora": (0x46,), "rorb": (0x56,),
    "asla": (0x48,), "aslb": (0x58,), "asra": (0x47,), "asrb": (0x57,),
    "coma": (0x43,), "comb": (0x53,), "nega": (0x40,), "negb": (0x50,),
}
BRANCH = {
    "bra": 0x20, "brn": 0x21, "bhi": 0x22, "bls": 0x23, "bcc": 0x24,
    "bhs": 0x24, "bcs": 0x25, "blo": 0x25, "bne": 0x26, "beq": 0x27,
    "bvc": 0x28, "bvs": 0x29, "bpl": 0x2A, "bmi": 0x2B, "bge": 0x2C,
    "blt": 0x2D, "bgt": 0x2E, "ble": 0x2F, "bsr": 0x8D,
}
MEM = {
    "inc": (0x0C, 0x6C, 0x7C),
    "dec": (0x0A, 0x6A, 0x7A),
    "clr": (0x0F, 0x6F, 0x7F),
    "jmp": (0x0E, 0x6E, 0x7E),
    "jsr": (0x9D, 0xAD, 0xBD),
    "neg": (0x00, 0x60, 0x70),
    "com": (0x03, 0x63, 0x73),
    "lsr": (0x04, 0x64, 0x74),
    "ror": (0x06, 0x66, 0x76),
    "asr": (0x07, 0x67, 0x77),
    "asl": (0x08, 0x68, 0x78),
    "lsl": (0x08, 0x68, 0x78),
    "rol": (0x09, 0x69, 0x79),
    "tst": (0x0D, 0x6D, 0x7D),
}


class AsmError(Exception):
    pass


def _num(text: str, symbols: dict[str, int], pc: int) -> int:
    text = text.strip()
    if text == "*":
        return pc
    if len(text) == 3 and text.startswith("'") and text.endswith("'"):
        return ord(text[1])
    if text.startswith("-$"):
        return -int(text[2:], 16)
    if text.startswith("-") and text[1:2].isdigit():
        return -int(text[1:], 10)
    if text.startswith("$"):
        return int(text[1:], 16)
    if text.startswith("0x"):
        return int(text, 16)
    if text[:1].isdigit():
        return int(text, 10)
    if text not in symbols:
        raise AsmError(f"neznámý symbol {text!r}")
    return symbols[text]


def _indexed(operand: str, symbols: dict[str, int], pc: int) -> tuple[int, list[int]]:
    indirect = operand.startswith("[") and operand.endswith("]")
    body = operand[1:-1] if indirect else operand
    body = body.replace(" ", "")
    post = 0
    extra: list[int] = []
    reg_m = re.fullmatch(r"(.*),([xyusp](?:cr)?)", body)
    if reg_m is None and not body.startswith(","):
        raise AsmError(f"index {operand}")
    if body.startswith(","):
        left, reg = "", body[1:]
    else:
        left, reg = reg_m.group(1), reg_m.group(2)  # type: ignore[union-attr]
    auto = ""
    if reg.endswith("++"):
        auto, reg = "++", reg[:-2]
    elif reg.endswith("+"):
        auto, reg = "+", reg[:-1]
    elif reg.startswith("--"):
        auto, reg = "--", reg[2:]
    elif reg.startswith("-"):
        auto, reg = "-", reg[1:]
    pcr = reg == "pcr"
    if pcr:
        regn = 0
    else:
        if reg not in REGS16:
            raise AsmError(reg)
        regn = REGS16[reg]
    if auto and left != "":
        raise AsmError(operand)
    if auto == "+":
        post = 0x80 | (regn << 5) | 0x00
    elif auto == "++":
        post = 0x80 | (regn << 5) | 0x01
    elif auto == "-":
        post = 0x80 | (regn << 5) | 0x02
    elif auto == "--":
        post = 0x80 | (regn << 5) | 0x03
    elif left == "" and not pcr:
        post = 0x80 | (regn << 5) | 0x04
    elif left in ("a", "b", "d"):
        mode = {"a": 6, "b": 5, "d": 11}[left]
        post = 0x80 | (regn << 5) | mode
    else:
        if left == "":
            raise AsmError(operand)
        value = _num(left, symbols, pc)
        if pcr:
            rel = value - (pc + 3)  # opcode+post+off8 je nejistý; dopočet níže
            # Velikost se rozhodne tady: 8 bitů stačí-li vůči pc za offsetem.
            # Volající předá pc na začátku instrukce. Tady neznáme délku opcodu.
            # Vracíme značku a necháme emit, ať relativní adresu spočítá sám.
            return _pcr(value, indirect)
        if -16 <= value <= 15 and not indirect:
            post = (regn << 5) | (value & 0x1F)
        elif -128 <= value <= 127:
            post = 0x80 | (regn << 5) | 0x08
            extra = [value & 0xFF]
        else:
            post = 0x80 | (regn << 5) | 0x09
            extra = [(value >> 8) & 0xFF, value & 0xFF]
    if indirect:
        if post < 0x80 or (post & 0x0F) in (0, 2):
            raise AsmError(f"nepřípustný indirect {operand}")
        post |= 0x10
    return post, extra


def _pcr(target: int, indirect: bool) -> tuple[int, list[int]]:
    return 0x8C | (0x10 if indirect else 0), [target]  # type: ignore[return-value]


def _is_indexed(operand: str) -> bool:
    s = operand.replace(" ", "")
    return s.startswith("[") or s.startswith(",") or ",x" in s or ",y" in s or ",u" in s or ",s" in s or ",pcr" in s or s.endswith(",x") or ",x+" in s


def assemble(source: str, origin: int = 0x8000, size: int = 0x8000) -> tuple[bytes, dict[str, int]]:
    lines = []
    for raw in source.splitlines():
        cut = raw.split(";", 1)[0].strip()
        if cut:
            lines.append(cut)
    symbols: dict[str, int] = {}
    pc = origin
    parsed = []
    for line in lines:
        label = None
        if line.endswith(":") and " " not in line:
            symbols[line[:-1]] = pc
            continue
        if " " in line and line.split()[0].endswith(":"):
            label, line = line.split(None, 1)
            symbols[label[:-1]] = pc
        bare = line.split()
        if len(bare) >= 3 and bare[1].lower() == "equ" and not bare[0].endswith(":"):
            symbols[bare[0]] = _num(bare[2], symbols, pc)
            continue
        parts = line.split(None, 1)
        mnem = parts[0].lower()
        operand = parts[1] if len(parts) > 1 else ""
        if mnem == "org":
            pc = _num(operand, symbols, pc)
            parsed.append(("org", pc, operand))
            continue
        if mnem == "equ":
            if label is None:
                raise AsmError(f"equ bez návěští: {line}")
            symbols[label[:-1]] = _num(operand, symbols, pc)
            continue
        width = _width(mnem, operand, symbols, pc)
        parsed.append(("op", pc, mnem, operand, width))
        pc += width
    image = bytearray([0xFF] * size)
    symbols_pass2 = dict(symbols)
    for item in parsed:
        if item[0] == "org":
            continue
        _, pc, mnem, operand, width = item
        blob = _emit(mnem, operand, symbols_pass2, pc, width)
        if len(blob) != width:
            raise AsmError(f"{mnem} {operand}: délka {len(blob)} != {width}")
        off = pc - origin
        image[off:off + width] = blob
    return bytes(image), symbols


def _width(mnem: str, operand: str, symbols: dict[str, int], pc: int) -> int:
    if mnem == "fcb":
        return len(_blob_bytes(operand, symbols, pc))
    if mnem == "fdb":
        return 2 * len([p for p in operand.split(",") if p.strip()])
    if mnem == "fcc":
        return len(_string(operand))
    if mnem == "rmb":
        return _num(operand, symbols, pc)
    if mnem in INH:
        return 1
    if mnem in ("andcc", "orcc"):
        return 2
    if mnem in ("tfr", "exg"):
        return 2
    if mnem in ("pshs", "puls", "pshu", "pulu"):
        return 2
    if mnem in BRANCH:
        return 2
    if mnem in ("lbra", "lbsr"):
        return 3
    if mnem.startswith("lb") and mnem[1:] in BRANCH:
        return 4
    if mnem in OPS8 or mnem in OPS16 or mnem in MEM or mnem in ("leax", "leay", "leas", "leau"):
        return _operand_width(mnem, operand, symbols, pc)
    raise AsmError(f"neznámá instrukce {mnem}")


def _operand_width(mnem: str, operand: str, symbols: dict[str, int], pc: int) -> int:
    op = operand.replace(" ", "")
    prefix = 0
    table = OPS8.get(mnem) or OPS16.get(mnem)
    if table and table[0] and table[0] > 0xFF and op.startswith("#"):
        prefix = 1
    if mnem in ("leax", "leay", "leas", "leau"):
        post, extra = _indexed(op, symbols, pc)
        if post == 0x8C or post == 0x9C:
            return 2 + (2 if abs(_pcr_rel(extra[0], pc, 2)) > 127 else 1)
        return 2 + len(extra)
    if _is_indexed(op):
        base = 1 + prefix
        post, extra = _indexed(op, symbols, pc + base - 1)
        if isinstance(post, int) and post in (0x8C, 0x9C):
            rel = extra[0] - (pc + base + 2)
            return base + 1 + (2 if not -128 <= rel <= 127 else 1)
        return base + 1 + len(extra)
    if op.startswith("#"):
        imm = table[4] if table else 2
        if table and table[0] and table[0] > 0xFF:
            return 2 + imm
        return 1 + imm
    # direct or extended
    try:
        value = _num(op.lstrip(">").lstrip("<"), symbols, pc)
        known = True
    except AsmError:
        value, known = 0, False
    force_ext = op.startswith(">") or not known or value > 0xFF
    force_dir = op.startswith("<")
    long = force_ext and not force_dir
    if mnem in MEM or mnem in ("leax",):
        op_len = 2 if not long else 3
        if mnem in ("jmp", "jsr") and _is_indexed(operand):
            return 2
        return op_len
    if table and table[0] and table[0] > 0xFF:
        return (4 if long else 3)
    return 3 if long else 2


def _pcr_rel(target: int, pc: int, insn: int) -> int:
    return target - (pc + insn)


def _emit(mnem: str, operand: str, symbols: dict[str, int], pc: int, width: int) -> bytes:
    if mnem == "rmb":
        return bytes(width)
    if mnem == "fcb":
        return bytes(_blob_bytes(operand, symbols, pc))
    if mnem == "fdb":
        out = bytearray()
        for part in operand.split(","):
            value = _num(part, symbols, pc) & 0xFFFF
            out += bytes((value >> 8, value & 0xFF))
        return bytes(out)
    if mnem == "fcc":
        return _string(operand)
    if mnem in INH:
        return bytes(INH[mnem])
    if mnem in ("andcc", "orcc"):
        op = 0x1C if mnem == "andcc" else 0x1A
        return bytes((op, _num(operand.lstrip("#"), symbols, pc) & 0xFF))
    if mnem in ("tfr", "exg"):
        src, dst = [p.strip() for p in operand.split(",")]
        post = (TFR[src] << 4) | TFR[dst]
        return bytes((0x1E if mnem == "exg" else 0x1F, post))
    if mnem in ("pshs", "puls", "pshu", "pulu"):
        base = {"pshs": 0x34, "puls": 0x35, "pshu": 0x36, "pulu": 0x37}[mnem]
        mask = 0
        for part in operand.split(","):
            name = part.strip().lower()
            if mnem.endswith("s") and name == "s":
                raise AsmError("pshs/puls neukládá S")
            if mnem.endswith("u") and name == "u":
                raise AsmError("pshu/pulu neukládá U")
            mask |= PUSH[name]
        return bytes((base, mask))
    if mnem in BRANCH:
        target = _num(operand, symbols, pc)
        rel = target - (pc + 2)
        if not -128 <= rel <= 127:
            raise AsmError(f"skok {mnem} {operand} z ${pc:04X} mimo rozsah ({rel})")
        return bytes((BRANCH[mnem], rel & 0xFF))
    if mnem in ("lbra", "lbsr"):
        target = _num(operand, symbols, pc)
        rel = target - (pc + 3)
        op = 0x16 if mnem == "lbra" else 0x17
        return bytes((op, (rel >> 8) & 0xFF, rel & 0xFF))
    if mnem.startswith("lb") and mnem[1:] in BRANCH:
        target = _num(operand, symbols, pc)
        rel = target - (pc + 4)
        op = BRANCH[mnem[1:]]
        return bytes((0x10, op, (rel >> 8) & 0xFF, rel & 0xFF))
    return _emit_addr(mnem, operand, symbols, pc)


def _emit_addr(mnem: str, operand: str, symbols: dict[str, int], pc: int) -> bytes:
    opnd = operand.replace(" ", "")
    if mnem in ("leax", "leay", "leas", "leau"):
        opcode = {"leax": 0x30, "leay": 0x31, "leas": 0x32, "leau": 0x33}[mnem]
        post, extra = _indexed(opnd, symbols, pc)
        if post in (0x8C, 0x9C):
            target = extra[0]
            rel = target - (pc + 3)
            if -128 <= rel <= 127 and post == 0x8C:
                return bytes((opcode, post, rel & 0xFF))
            rel = target - (pc + 4)
            post = 0x8D | (post & 0x10)
            return bytes((opcode, post, (rel >> 8) & 0xFF, rel & 0xFF))
        return bytes((opcode, post, *extra))
    table = OPS8.get(mnem) or OPS16.get(mnem)
    if table and opnd.startswith("#"):
        if table[0] is None:
            raise AsmError(f"{mnem} nemá immediate")
        try:
            value = _num(opnd[1:], symbols, pc)
        except AsmError as exc:
            raise AsmError(f"{mnem} {operand!r} @ ${pc:04X}: {exc}") from exc
        if table[0] > 0xFF:
            hi, lo = (table[0] >> 8) & 0xFF, table[0] & 0xFF
            if table[4] == 1:
                return bytes((hi, lo, value & 0xFF))
            return bytes((hi, lo, (value >> 8) & 0xFF, value & 0xFF))
        if table[4] == 1:
            return bytes((table[0], value & 0xFF))
        return bytes((table[0], (value >> 8) & 0xFF, value & 0xFF))
    if _is_indexed(opnd):
        if table:
            opcode = table[2]
            prefix = []
            if opcode > 0xFF:
                prefix = [(opcode >> 8) & 0xFF]
                opcode &= 0xFF
            post, extra = _indexed(opnd, symbols, pc + len(prefix))
            if post in (0x8C, 0x9C):
                target = extra[0]
                base_len = len(prefix) + 2
                rel = target - (pc + base_len + 1)
                if -128 <= rel <= 127 and post == 0x8C:
                    return bytes((*prefix, opcode, post, rel & 0xFF))
                rel = target - (pc + base_len + 2)
                post = 0x8D | (post & 0x10)
                return bytes((*prefix, opcode, post, (rel >> 8) & 0xFF, rel & 0xFF))
            return bytes((*prefix, opcode, post, *extra))
        if mnem in MEM:
            opcode = MEM[mnem][1]
            post, extra = _indexed(opnd, symbols, pc)
            if post in (0x8C, 0x9C):
                raise AsmError("PCR u " + mnem)
            return bytes((opcode, post, *extra))
    value_text = opnd[1:] if opnd[:1] in "<>" else opnd
    value = _num(value_text, symbols, pc)
    extended = opnd.startswith(">") or value > 0xFF
    if opnd.startswith("<"):
        extended = False
    if table:
        if extended:
            opcode = table[3]
            prefix = []
            if opcode > 0xFF:
                prefix = [(opcode >> 8) & 0xFF]
                opcode &= 0xFF
            return bytes((*prefix, opcode, (value >> 8) & 0xFF, value & 0xFF))
        opcode = table[1]
        if opcode > 0xFF:
            return bytes(((opcode >> 8) & 0xFF, opcode & 0xFF, value & 0xFF))
        return bytes((opcode, value & 0xFF))
    if mnem in MEM:
        if extended:
            return bytes((MEM[mnem][2], (value >> 8) & 0xFF, value & 0xFF))
        return bytes((MEM[mnem][0], value & 0xFF))
    raise AsmError(f"nelze přeložit {mnem} {operand}")


def _blob_bytes(operand: str, symbols: dict[str, int], pc: int) -> list[int]:
    return [_num(part, symbols, pc) & 0xFF for part in operand.split(",") if part.strip()]


def _string(operand: str) -> bytes:
    text = operand.strip()
    if text.startswith('"') and text.endswith('"'):
        return text[1:-1].encode("ascii")
    raise AsmError(f"fcc {operand}")
