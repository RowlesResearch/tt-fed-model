"""Bit-exact Python reference model for tt_um_rowles_fedmodel.

Event semantics match the RTL exactly: one event per clock edge, priority
LOAD_N > HIKE > CUT > MONTH; all decisions use pre-event state except the
event's own effect, which counts at the same edge (cc_next fires the
trigger; the MONTH strobe being processed counts toward the F1 clock);
counters carry the same widths, saturation, and reset rules as the RTL.

F1 is the 2006 production machine, ported event-for-event from the graded
study spec (QIPlatform/_f1_true_spec.py, PREREG_P4_F1_TRUE_SPEC_2026-08-05).
ABSTRACTION CHOICE: the workbook runs on calendar days (clock = 18*(365/12)
days since the cycle's first cut); the chip runs on event strobes, so
18 months = 18 MONTH strobes counted from the cycle-start CUT. Whoever
feeds the pins owns the calendar; the machine owns the rule.
"""

CUT, HIKE, MONTH = 0x01, 0x02, 0x04
TREND_OK, F2_MODE, LOAD_N = 0x08, 0x10, 0x80

# F1 (2006 production machine) states
F1_ARMED, F1_RISKOFF, F1_NEUTRAL = 0, 1, 2


class FedModelRef:
    def __init__(self):
        self.reset()

    def reset(self):
        self.n = 4
        self.cut_count = 0
        self.months_idle = 0
        self.out_months = 0
        self.out = 0
        self.f1_state = F1_ARMED
        self.f1_cycle_months = 0

    @property
    def invested(self):
        """The F2-machine call (uo_out[7] when F2_MODE is high)."""
        return 0 if self.out else 1

    @property
    def f1_invested(self):
        """The F1-machine call (uo_out[7] when F2_MODE is low)."""
        return 0 if self.f1_state == F1_RISKOFF else 1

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
            self.f1_state = F1_ARMED          # hike exits AND re-arms
            self.f1_cycle_months = 0
        elif uio & CUT:
            cc_next = 15 if self.cut_count == 15 else self.cut_count + 1
            in_window = self.n <= cc_next <= self.n + 2
            fire = in_window and f2 and (not trend_ok)   # F2 path only
            # F1: only ARMED listens; first cut anchors the 18-month clock
            if self.f1_state == F1_ARMED:
                if self.cut_count == 0:
                    self.f1_cycle_months = 0
                if cc_next >= self.n:
                    self.f1_state = F1_RISKOFF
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
            # F1 clock: this strobe counts (same-edge, mirrors cc_next)
            cm_next = 31 if self.f1_cycle_months == 31 \
                else self.f1_cycle_months + 1
            self.f1_cycle_months = cm_next
            if self.f1_state == F1_RISKOFF and cm_next >= 18:
                self.f1_state = F1_NEUTRAL
        return self.out_bits(uio)

    def out_bits(self, uio):
        if uio & F2_MODE:
            armed = int(not self.out and self.cycle_alive()
                        and self.n <= self.cut_count <= self.n + 2)
            return ((self.invested << 7) | (armed << 6) | (self.out << 5)
                    | (self.cycle_alive() << 4) | (self.cut_count & 0xF))
        f1_out = int(self.f1_state == F1_RISKOFF)
        f1_armed = int(self.f1_state == F1_ARMED)
        return ((self.f1_invested << 7) | (f1_armed << 6) | (f1_out << 5)
                | (self.cycle_alive() << 4) | (self.cut_count & 0xF))
