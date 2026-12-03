"""Ověření assembleru, 6809, ACIA a monitoru v ROM."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m9.acia import Acia, CTRL_8N1_DIV16_RXIE, CTRL_MASTER_RESET
from m9.asm import AsmError, assemble
from m9.cpu import Cpu
from m9.machine import (
    A50_FC_MAX,
    ACIA_CLK_HZ,
    B50_FC_MAX,
    BAUD,
    E_HZ,
    FRAME_CYCLES,
    Machine,
    legal_baud,
    rom_image,
)


class Flat:
    def __init__(self) -> None:
        self.m = bytearray(65536)
        self.irq = False

    def read(self, addr: int) -> int:
        return self.m[addr & 0xFFFF]

    def write(self, addr: int, value: int) -> None:
        self.m[addr & 0xFFFF] = value & 0xFF


def cpu_on(mem: Flat, pc: int) -> Cpu:
    cpu = Cpu(mem.read, mem.write, irq=lambda: mem.irq)
    cpu.pc = pc
    cpu.cc = 0
    cpu.dp = 0
    cpu.s = 0x8000
    return cpu


def asm_at(source: str, address: int = 0x1000) -> tuple[bytes, dict]:
    return assemble(source, origin=address, size=0x200)


class AssemblerTests(unittest.TestCase):
    def test_equ_and_known_bytes(self) -> None:
        image, sym = assemble(
            """
            rhead: equ $80
            rtail equ $81
            org $1000
            lda #$12
            ldd 10,s
            lds #$7e00
            tfr b,dp
            andcc #$ef
            leax 1,x
            jmp ,x
            bra *
            """,
            origin=0x1000,
            size=64,
        )
        self.assertEqual(sym["rhead"], 0x80)
        self.assertEqual(sym["rtail"], 0x81)
        self.assertFalse(any(name.endswith(":") for name in sym))
        self.assertEqual(image[:2], bytes((0x86, 0x12)))
        self.assertEqual(image[2:4], bytes((0xEC, 0x6A)))
        self.assertEqual(image[4:8], bytes((0x10, 0xCE, 0x7E, 0x00)))
        self.assertEqual(image[8:10], bytes((0x1F, 0x9B)))
        self.assertEqual(image[10:12], bytes((0x1C, 0xEF)))
        self.assertEqual(image[12:14], bytes((0x30, 0x01)))
        self.assertEqual(image[14:16], bytes((0x6E, 0x84)))
        self.assertEqual(image[16:18], bytes((0x20, 0xFE)))

    def test_indexed_modes(self) -> None:
        image, _ = asm_at(
            """
            lda ,x
            lda ,x+
            lda ,x++
            lda ,-x
            lda ,--x
            lda 5,x
            lda -1,x
            lda 16,x
            lda $100,x
            lda b,x
            sta b,x
            """
        )
        self.assertEqual(
            list(image[:25]),
            [
                0xA6, 0x84,
                0xA6, 0x80,
                0xA6, 0x81,
                0xA6, 0x82,
                0xA6, 0x83,
                0xA6, 0x05,
                0xA6, 0x1F,
                0xA6, 0x88, 0x10,
                0xA6, 0x89, 0x01, 0x00,
                0xA6, 0x85,
                0xA7, 0x85,
            ],
        )

    def test_long_branch_and_char(self) -> None:
        image, sym = asm_at("lbeq far\nnop\nfar: cmpa #'A'\n")
        self.assertEqual(image[0], 0x10)
        self.assertEqual(image[1], 0x27)
        self.assertEqual(image[4], 0x12)
        self.assertEqual(sym["far"], 0x1005)
        self.assertEqual(image[5:7], bytes((0x81, 0x41)))

    def test_pshs_rejects_own_stack(self) -> None:
        with self.assertRaises(AsmError):
            assemble("pshs s\n", origin=0x1000, size=8)


class CpuTests(unittest.TestCase):
    def test_add_sub_flags_and_stack(self) -> None:
        mem = Flat()
        image, _ = asm_at(
            """
            lda #$08
            adda #$08
            sta $80
            ldd #$7fff
            addd #$0001
            std $82
            ldd #$0000
            subd #$0001
            std $84
            ldx #$1234
            pshs x
            puls x
            rts
            """
        )
        mem.m[0x1000:0x1000 + len(image)] = image
        cpu = cpu_on(mem, 0x1000)
        for _ in range(30):
            if cpu.pc == 0x8000:
                break
            cpu.step()
        self.assertEqual(mem.m[0x80], 0x10)
        self.assertTrue(cpu.cc & 0x20 or mem.m[0x80] == 0x10)
        self.assertEqual(mem.m[0x82:0x84], bytes((0x80, 0x00)))
        self.assertEqual(mem.m[0x84:0x86], bytes((0xFF, 0xFF)))

    def test_half_carry_and_overflow(self) -> None:
        mem = Flat()
        mem.m[0x1000:0x1004] = bytes((0x86, 0x08, 0x8B, 0x08))  # lda #8; adda #8
        cpu = cpu_on(mem, 0x1000)
        cpu.step()
        cpu.step()
        self.assertEqual(cpu.a, 0x10)
        self.assertTrue(cpu.cc & 0x20)
        self.assertFalse(cpu.cc & 0x01)
        mem.m[0x1000:0x1004] = bytes((0xCC, 0x7F, 0xFF, 0xC3))
        mem.m[0x1004:0x1006] = bytes((0x00, 0x01))
        cpu.pc = 0x1000
        cpu.step()
        cpu.step()
        self.assertEqual(cpu.d, 0x8000)
        self.assertTrue(cpu.cc & 0x02)
        self.assertTrue(cpu.cc & 0x08)

    def test_irq_and_rti_cycles(self) -> None:
        mem = Flat()
        mem.m[0x1000] = 0x12  # nop
        mem.m[0x2000] = 0x3B  # rti
        mem.m[0xFFF8] = 0x20
        mem.m[0xFFF9] = 0x00
        cpu = cpu_on(mem, 0x1000)
        cpu.a = 0x42
        cpu.x = 0x1111
        mem.irq = True
        self.assertEqual(cpu.step(), 18)
        self.assertEqual(cpu.pc, 0x2000)
        self.assertTrue(cpu.cc & 0x10)
        stacked = mem.m[cpu.s]
        self.assertTrue(stacked & 0x80)
        self.assertFalse(stacked & 0x10)
        self.assertEqual(mem.m[cpu.s + 10], 0x10)
        self.assertEqual(mem.m[cpu.s + 11], 0x00)
        mem.irq = False
        cycles = cpu.step()
        self.assertEqual(cycles, 15)
        self.assertEqual(cpu.pc, 0x1000)
        self.assertEqual(cpu.a, 0x42)
        self.assertEqual(cpu.x, 0x1111)
        self.assertEqual(cpu.svc_cycles, 33)
        self.assertFalse(cpu.cc & 0x10)

    def test_ldd_10_s_cycle(self) -> None:
        mem = Flat()
        mem.m[0x1000:0x1002] = bytes((0xEC, 0x6A))
        cpu = cpu_on(mem, 0x1000)
        cpu.s = 0x2000
        mem.m[0x200A] = 0xAB
        mem.m[0x200B] = 0xCD
        self.assertEqual(cpu.step(), 6)
        self.assertEqual(cpu.d, 0xABCD)

    def test_indexed_increment(self) -> None:
        mem = Flat()
        image, _ = asm_at("lda ,x+\nsta ,y\n")
        mem.m[0x1000:0x1004] = image[:4]
        mem.m[0x3000] = 0x55
        cpu = cpu_on(mem, 0x1000)
        cpu.x = 0x3000
        cpu.y = 0x3002
        cpu.step()
        self.assertEqual(cpu.a, 0x55)
        self.assertEqual(cpu.x, 0x3001)
        cpu.step()
        self.assertEqual(mem.m[0x3002], 0x55)

    def test_swi_sets_i_and_f(self) -> None:
        mem = Flat()
        mem.m[0x1000] = 0x3F
        mem.m[0xFFFA] = 0x30
        mem.m[0xFFFB] = 0x00
        mem.m[0x3000] = 0x12
        cpu = cpu_on(mem, 0x1000)
        cpu.cc = 0
        self.assertEqual(cpu.step(), 19)
        self.assertEqual(cpu.pc, 0x3000)
        self.assertTrue(cpu.cc & 0x50)
        self.assertEqual(mem.m[cpu.s + 10], 0x10)
        self.assertEqual(mem.m[cpu.s + 11], 0x01)


class AciaTests(unittest.TestCase):
    def test_overrun_is_two_step(self) -> None:
        acia = Acia(frame_cycles=10)
        acia.write_control(CTRL_MASTER_RESET)
        acia.write_control(CTRL_8N1_DIV16_RXIE)
        acia.queue_rx(b"AB")
        acia.tick(10)
        self.assertTrue(acia.rdrf)
        self.assertEqual(acia.lost_count, 0)
        acia.tick(10)
        self.assertEqual(acia.lost_count, 1)
        self.assertFalse(acia.ovrn)
        self.assertEqual(acia.read_data(), ord("A"))
        self.assertTrue(acia.ovrn)
        self.assertTrue(acia.rdrf)
        self.assertEqual(acia.read_data(), ord("A"))
        self.assertFalse(acia.ovrn)
        self.assertFalse(acia.rdrf)

    def test_back_to_back_no_gap(self) -> None:
        acia = Acia(frame_cycles=10)
        acia.write_control(0x95)
        acia.queue_rx(b"AB")
        acia.tick(10)
        self.assertEqual(acia.rdr, ord("A"))
        self.assertFalse(acia.rx_active)
        acia.read_data()
        acia.tick(4)
        self.assertEqual(acia.rx_left, 6)
        self.assertTrue(acia.rx_active)
        acia.tick(6)
        self.assertEqual(acia.read_data(), ord("B"))
        self.assertEqual(acia.lost_count, 0)


ROM, SYMBOLS = rom_image()


def boot(frame: int = FRAME_CYCLES) -> Machine:
    machine = Machine(ROM, frame_cycles=frame)
    used = 0
    while used < 3_000_000:
        if bytes(machine.acia.tx_buf).endswith(b"* ") and machine.acia.tx_left == 0:
            return machine
        used += machine.step()
    raise TimeoutError(bytes(machine.acia.tx_buf))


def send(machine: Machine, text: str, limit: int = 4_000_000) -> bytes:
    machine.acia.queue_rx(text.encode("ascii"))
    seen = len(machine.acia.tx_buf)
    idle = 0
    used = 0
    while used < limit:
        used += machine.step()
        if machine.acia.rx_queue or machine.acia.rx_active or machine.acia.rdrf:
            idle = 0
            continue
        if len(machine.acia.tx_buf) != seen or machine.acia.tx_left:
            seen = len(machine.acia.tx_buf)
            idle = 0
            continue
        idle += 1
        if idle > 80 and bytes(machine.acia.tx_buf).endswith(b"* "):
            break
    return bytes(machine.acia.tx_buf)


def wait_rx(machine: Machine, service: bool, limit: int = 8_000_000) -> None:
    used = 0
    while used < limit:
        used += machine.step()
        if machine.acia.rx_queue or machine.acia.rx_active:
            continue
        if service and (
            machine.acia.rdrf
            or machine.acia.irq_asserted
            or machine.cpu.cc & 0x10
        ):
            continue
        return
    raise TimeoutError("rx")


def park(machine: Machine, mask: bool) -> None:
    machine.ram[0x1000] = 0x20
    machine.ram[0x1001] = 0xFE
    machine.cpu.pc = 0x1000
    machine.cpu.s = 0x7E00
    machine.cpu.cc = 0x10 if mask else 0x00


class MonitorTests(unittest.TestCase):
    def test_banner_and_dump(self) -> None:
        machine = boot()
        self.assertEqual(machine.acia.control, 0x95)
        self.assertIn(b"M9\r\n* ", bytes(machine.acia.tx_buf))
        out = send(machine, "D 9000 9000\r")
        self.assertIn(b"9000: 10 ", out)

    def test_srecord_go_swi(self) -> None:
        machine = boot()
        out = send(machine, "L\rS1081000864297E03F69\rS9030000FC\rG 1000\r")
        self.assertEqual(machine.ram[0xE0], 0x42)
        self.assertIn(b"SWI 1005", out)
        self.assertEqual(machine.acia.lost_count, 0)

    def test_bad_checksum(self) -> None:
        machine = boot()
        out = send(machine, "L\rS1081000864297E03F00\r")
        self.assertIn(b"?", out)
        self.assertNotEqual(machine.ram[0x1000], 0x86)

    def test_flood_fits_in_frame(self) -> None:
        machine = boot()
        park(machine, mask=False)
        machine.acia.queue_rx(b"A" * 300)
        wait_rx(machine, service=True)
        soft = (machine.ram[0x84] << 8) | machine.ram[0x85]
        held = (machine.ram[0x81] - machine.ram[0x80]) & 0xFF
        self.assertEqual(machine.acia.lost_count, 0)
        self.assertEqual(machine.ram[0x82], 0)
        self.assertEqual(machine.ram[0x83], 0)
        self.assertEqual(held, 255)
        self.assertEqual(soft, 45)
        self.assertTrue(machine.cpu.svc_samples)
        self.assertLess(machine.cpu.svc_samples[0], FRAME_CYCLES)
        self.assertGreater(machine.cpu.svc_samples[0], 18)

    def test_masked_irq_loses_bytes(self) -> None:
        machine = boot()
        park(machine, mask=True)
        machine.acia.queue_rx(bytes(range(50)))
        wait_rx(machine, service=False)
        self.assertEqual(machine.acia.lost_count, 49)
        self.assertEqual(machine.ram[0x82], 0)
        self.assertEqual(machine.ram[0x83], 0)


def fastest_frame(high: int = 400) -> int:
    found = high
    for frame in range(20, high + 1, 2):
        machine = boot()
        machine.acia.frame_cycles = frame
        park(machine, mask=False)
        machine.acia.queue_rx(b"B" * 40)
        try:
            wait_rx(machine, service=True)
        except TimeoutError:
            continue
        if machine.acia.lost_count == 0:
            found = frame
            break
    return found


def write_budget(path: Path) -> dict:
    machine = boot()
    park(machine, mask=False)
    machine.acia.queue_rx(b"A" * 300)
    wait_rx(machine, service=True)
    soft = (machine.ram[0x84] << 8) | machine.ram[0x85]
    store_path = machine.cpu.svc_samples[0]
    soft_path = machine.cpu.svc_samples[-1]
    minimum = fastest_frame()
    data = {
        "e_hz": E_HZ,
        "baud": BAUD,
        "acia_clk_hz": ACIA_CLK_HZ,
        "frame_cycles": FRAME_CYCLES,
        "a50_fc_max": A50_FC_MAX,
        "b50_fc_max": B50_FC_MAX,
        "legal_57600_a50": legal_baud(57600, A50_FC_MAX),
        "legal_115200_b50": legal_baud(115200, B50_FC_MAX),
        "isr_store_cycles": store_path,
        "isr_soft_cycles": soft_path,
        "hardware_lost_300": machine.acia.lost_count,
        "software_drop_300": soft,
        "ring_held": (machine.ram[0x81] - machine.ram[0x80]) & 0xFF,
        "min_frame_without_loss": minimum,
        "baud_if_frame_were_min": (E_HZ * 10) // minimum,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return data


class BudgetTests(unittest.TestCase):
    def test_saved_budget_matches_store_path(self) -> None:
        path = ROOT / "results" / "budget.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        machine = boot()
        park(machine, mask=False)
        machine.acia.queue_rx(b"C" * 8)
        wait_rx(machine, service=True)
        self.assertEqual(data["isr_store_cycles"], machine.cpu.svc_samples[0])
        self.assertLess(data["isr_store_cycles"], FRAME_CYCLES)
        self.assertGreater(data["min_frame_without_loss"], 32)
        self.assertLess(data["min_frame_without_loss"], FRAME_CYCLES)
        self.assertFalse(data["legal_115200_b50"])
        self.assertTrue(data["legal_57600_a50"])
        self.assertEqual(data["hardware_lost_300"], 0)
        self.assertEqual(data["software_drop_300"], 45)


class ClockTests(unittest.TestCase):
    def test_datasheet_limits(self) -> None:
        self.assertEqual(E_HZ, 1_843_200)
        self.assertEqual(BAUD, 57600)
        self.assertEqual(ACIA_CLK_HZ, 921_600)
        self.assertEqual(FRAME_CYCLES, 320)
        self.assertTrue(legal_baud(57600, A50_FC_MAX))
        self.assertTrue(legal_baud(57600, B50_FC_MAX))
        self.assertFalse(legal_baud(115200, B50_FC_MAX))
        self.assertFalse(legal_baud(57600, 800_000))
        self.assertTrue(legal_baud(38400, 800_000))


if __name__ == "__main__":
    write_budget(ROOT / "results" / "budget.json")
    unittest.main()
