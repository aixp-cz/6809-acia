"""MC6850 v režimu 8N1, dělička ÷16.

OVRN se ve stavovém registru objeví až při čtení předchozího znaku
(Motorola MC6850, popis bitu Overrun). Do té doby zůstává RDRF a nový
znak se zahodí. Další čtení dat oba příznaky smaže.
"""

from __future__ import annotations

RDRF = 0x01
TDRE = 0x02
DCD = 0x04
CTS = 0x08
FE = 0x10
OVRN = 0x20
PE = 0x40
IRQ = 0x80

# CR: 7 RXIE, 6-5 TX, 4-2 word, 1-0 divider. 0x95 = RX IRQ, RTS low, 8N1, ÷16.
CTRL_8N1_DIV16_RXIE = 0x95
CTRL_MASTER_RESET = 0x03


class Acia:
    def __init__(self, frame_cycles: int = 320) -> None:
        self.frame_cycles = frame_cycles
        self.reset_hard()

    def reset_hard(self) -> None:
        self.control = 0
        self.rdr = 0
        self.tdr = 0
        self.rdrf = False
        self.tdre = True
        self.ovrn = False
        self.lost = False
        self.rxie = False
        self.txie = False
        self.cts_inactive = False
        self.dcd_inactive = False
        self.tx_buf = bytearray()
        self.tx_left = 0
        self.rx_left = 0
        self.rx_queue: list[int] = []
        self.rx_active = False
        self.lost_count = 0
        self.master_reset_count = 0
        self.rx_shift = 0

    def write_control(self, value: int) -> None:
        value &= 0xFF
        if value & 0x03 == 0x03:
            self.rdrf = False
            self.tdre = True
            self.ovrn = False
            self.lost = False
            self.rxie = False
            self.tx_left = 0
            self.rx_left = 0
            self.rx_active = False
            self.master_reset_count += 1
            self.control = value
            return
        self.control = value
        self.rxie = bool(value & 0x80)
        self.txie = (value & 0x60) == 0x20

    def write_data(self, value: int) -> None:
        if not self.tdre or self.cts_inactive:
            return
        self.tdr = value & 0xFF
        self.tdre = False
        self.tx_left = self.frame_cycles

    def read_status(self) -> int:
        status = 0
        if self.rdrf:
            status |= RDRF
        if self.tdre:
            status |= TDRE
        if self.dcd_inactive:
            status |= DCD
        if self.cts_inactive:
            status |= CTS
        if self.ovrn:
            status |= OVRN
        if self.irq_asserted:
            status |= IRQ
        return status

    def read_data(self) -> int:
        value = self.rdr
        if self.lost and not self.ovrn:
            self.ovrn = True
            self.lost = False
            self.rdrf = True
        else:
            self.rdrf = False
            self.ovrn = False
            self.lost = False
        return value

    @property
    def irq_asserted(self) -> bool:
        if self.dcd_inactive and self.rxie:
            return True
        if self.rxie and (self.rdrf or self.ovrn):
            return True
        if self.txie and self.tdre:
            return True
        return False

    def queue_rx(self, data: bytes) -> None:
        self.rx_queue.extend(data)

    def tick(self, cycles: int) -> None:
        left = cycles
        while left > 0:
            if not self.rx_active and self.rx_queue:
                self.rx_active = True
                self.rx_shift = self.rx_queue.pop(0) & 0xFF
                self.rx_left = self.frame_cycles
            step = left
            waits = []
            if self.tx_left:
                waits.append(self.tx_left)
            if self.rx_active and self.rx_left:
                waits.append(self.rx_left)
            if not waits:
                break
            step = min(step, min(waits))
            left -= step
            if self.tx_left:
                self.tx_left -= step
                if self.tx_left == 0:
                    self.tx_buf.append(self.tdr)
                    self.tdre = True
            if self.rx_active:
                self.rx_left -= step
                if self.rx_left == 0:
                    self._complete_rx()

    def _complete_rx(self) -> None:
        self.rx_active = False
        if self.rdrf or self.lost or self.ovrn:
            self.lost = True
            self.lost_count += 1
            return
        self.rdr = self.rx_shift
        self.rdrf = True
