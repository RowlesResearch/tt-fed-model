"""Bit-exact Python reference model for tt_um_rowles_fedmodel.

Event semantics match the RTL exactly: one event per clock edge, priority
LOAD_N > HIKE > CUT > MONTH; all decisions use pre-event state; counters
are 4-bit with the same saturation and reset rules.
"""

CUT, HIKE, MONTH = 0x01, 0x02, 0x04
TREND_OK, F2_MODE, LOAD_N = 0x08, 0x10, 0x80


class FedModelRef:
    def __init__(self):
        self.reset()

    def reset(self):
        self.n = 4
        self.cut_count = 0
        self.months_idle = 0
        self.out_months = 0
        self.out = 0

    @property
    def invested(self):
        return 0 if self.out else 1

    def cycle_alive(self):
        return int(self.months_idle < 12 and self.cut_count != 0)

    def step(self, ui, uio):
        ui &= 0xFF
        trend_ok = bool(uio & TREND_OK)
        f2 = bool(uio & F2_MODE)
        if uio & LOAD_N:
            v = ui & 0xF
            self.n = 4 if v == 0 else (13 if v > 13 else v)
        elif uio & HIKE:
            self.cut_count = 0
            self.months_idle = 0
        elif uio & CUT:
            cc_next = 15 if self.cut_count == 15 else self.cut_count + 1
            in_window = self.n <= cc_next <= self.n + 2
            fire = in_window and ((not trend_ok) if f2 else True)
            self.months_idle = 0
            self.cut_count = cc_next
            if fire:
                self.out = 1
                self.out_months = 0
        elif uio & MONTH:
            idle_pre = self.months_idle
            if self.months_idle != 15:
                self.months_idle += 1
            if idle_pre >= 11:          # matches RTL: months_idle>=11 pre-tick
                self.cut_count = 0
            if self.out:
                if self.out_months >= 11:
                    self.out = 0
                    self.out_months = 0
                    self.cut_count = 0
                    self.months_idle = 0
                else:
                    self.out_months += 1
        return self.out_bits(uio)

    def out_bits(self, uio):
        armed = int(not self.out and self.cycle_alive()
                    and self.n <= self.cut_count <= self.n + 2)
        return ((self.invested << 7) | (armed << 6) | (self.out << 5)
                | (self.cycle_alive() << 4) | (self.cut_count & 0xF))
