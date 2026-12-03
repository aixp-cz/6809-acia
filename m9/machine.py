"""Paměťová mapa a krok sběrnice.

RAM 0000–7FFF. Díra 8000–8FFF je MC6850, RS = A0, zrcadlená v celé
stránce. ROM, kterou CPU vidí, je 9000–FFFF. Obraz EPROM je pořád
32K od 8000, jen tu díru CPU nečte.
"""

from __future__ import annotations

from pathlib import Path

from m9.acia import Acia
from m9.asm import assemble
from m9.cpu import Cpu

E_HZ = 1_843_200
BIT_CYCLES = 32
FRAME_CYCLES = BIT_CYCLES * 10  # 8N1
BAUD = E_HZ // BIT_CYCLES  # 57600
ACIA_CLK_HZ = BAUD * 16  # 921_600
A50_FC_MAX = 1_000_000
B50_FC_MAX = 1_500_000


def legal_baud(baud: int, fc_max: int, divider: int = 16) -> bool:
    return baud * divider <= fc_max


class Machine:
    def __init__(self, rom: bytes, frame_cycles: int = FRAME_CYCLES) -> None:
        self.ram = bytearray(0x8000)
        self.rom = bytearray(rom[:0x8000])
        if len(self.rom) < 0x8000:
            self.rom.extend(b"\xFF" * (0x8000 - len(self.rom)))
        self.acia = Acia(frame_cycles)
        self.cpu = Cpu(self.read, self.write, self.irq_line)

    def irq_line(self) -> bool:
        return self.acia.irq_asserted

    def read(self, addr: int) -> int:
        addr &= 0xFFFF
        if addr < 0x8000:
            return self.ram[addr]
        if addr < 0x9000:
            if addr & 1:
                return self.acia.read_data()
            return self.acia.read_status()
        return self.rom[addr - 0x8000]

    def write(self, addr: int, value: int) -> None:
        addr &= 0xFFFF
        value &= 0xFF
        if addr < 0x8000:
            self.ram[addr] = value
            return
        if addr < 0x9000:
            if addr & 1:
                self.acia.write_data(value)
            else:
                self.acia.write_control(value)

    def step(self) -> int:
        cycles = self.cpu.step()
        self.acia.tick(cycles)
        return cycles


def rom_image() -> tuple[bytes, dict[str, int]]:
    source = (Path(__file__).with_name("rom.asm")).read_text(encoding="utf-8")
    return assemble(source, origin=0x8000, size=0x8000)
