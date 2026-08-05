/*
 * Copyright (c) 2026 Shaun M. Rowles
 * SPDX-License-Identifier: Apache-2.0
 *
 * tt_um_rowles_fedmodel — the Fed Model in silicon.
 *
 * WHAT THIS CHIP DOES (for readers who have never seen hardware code):
 * This is a risk-management model the author built in the mid-2000s and
 * ran for two decades, cast in metal. The rule is old-school simple:
 * count the Federal Reserve's rate cuts. Easing cycles that go deep
 * usually mean something is breaking; when the count reaches the
 * threshold, step out of the market. Stay invested through tightening
 * cycles: hiking has historically been a rising-market regime.
 *
 * The chip holds THREE generations of the model:
 *   F1 (2006 original): the production state machine, ported from the
 *      recovered WatchPoint workbook spec and graded in study P4
 *      (PREREG_P4_F1_TRUE_SPEC_2026-08-05). Three states:
 *        ARMED   — invested, trigger armed; the cycle's Nth cut fires.
 *        RISKOFF — out of the market. A HIKE exits immediately (the
 *                  1983/1985 fix); otherwise the exit comes 18 months
 *                  after the CYCLE START — the cycle's FIRST cut, not
 *                  the trigger (the 2001/2020 fix) — into NEUTRAL.
 *        NEUTRAL — invested, trigger DISARMED: further cuts are ignored
 *                  (the 1991/2003/2008 structural rule) until a HIKE
 *                  re-arms the machine.
 *   Optimized variant: same rule, threshold moved from 4 to 6 (load N).
 *   F2 (2026 validated revision): the cut window (cuts N..N+2) only
 *      ARMS; the exit fires only if the trend is also broken (TREND_OK
 *      pin low), and each qualifying cut restarts a 12-month stay-out.
 *      The revision exists because the unconditional trigger's exits in
 *      1982 and 1984 were soft-landing false positives, while 2001,
 *      2008, and 2020 — where the trend HAD broken — were the real ones.
 *      (F1's own hike-exit cut those two false positives to three
 *      months each; F2 avoids them entirely.)
 *
 * EVENT INTERFACE: the chip advances on discrete events, not wall time.
 * One event per clock edge (priority: LOAD_N > HIKE > CUT > MONTH):
 *   uio_in[0] : CUT   — the Fed cut rates (one strobe per cut)
 *   uio_in[1] : HIKE  — the Fed raised rates (resets the easing cycle)
 *   uio_in[2] : MONTH — one month has passed (drives all the clocks)
 *   uio_in[3] : TREND_OK — level: 1 = price above its 10-month average
 *   uio_in[4] : F2_MODE  — level: 1 = trend-gated (F2), 0 = original (F1)
 *   uio_in[7] : LOAD_N   — latch ui_in as the cut threshold (default 4)
 *
 * CYCLE SEMANTICS: the easing cycle resets on any hike or after 12
 * months without any Fed action. F1's risk-off clock is calendar
 * abstracted to strobes: the workbook's 18*(365/12)-day clock becomes
 * 18 MONTH strobes counted from the cycle's first cut. F2's exit window
 * is cuts N through N+2 of a live cycle; each qualifying cut restarts
 * the 12-month stay-out clock.
 *
 * OUTPUTS (same pins in both modes; bits 6..5 carry each generation's
 * own internals):
 *   uo_out[7]   : INVESTED — the call (1 = in the market)
 *   uo_out[6]   : F2: WINDOW_ARMED (inside cuts N..N+2 of a live cycle)
 *                 F1: TRIGGER_ARMED (state ARMED; low in NEUTRAL)
 *   uo_out[5]   : OUT_STATE — out of the market (= !INVESTED)
 *   uo_out[4]   : CYCLE_ALIVE — an easing cycle is in progress
 *   uo_out[3:0] : cut count (saturates at 15), for observability
 */

`default_nettype none

module tt_um_rowles_fedmodel (
    input  wire [7:0] ui_in,    // dedicated inputs (config value for LOAD_N)
    output wire [7:0] uo_out,   // dedicated outputs
    input  wire [7:0] uio_in,   // bidirectional: used as inputs here
    output wire [7:0] uio_out,  // bidirectional: outputs (unused, tied 0)
    output wire [7:0] uio_oe,   // bidirectional: output enables (0 = input)
    input  wire       ena,      // high when design is selected
    input  wire       clk,      // clock
    input  wire       rst_n     // active-low reset
);

  reg [3:0] n;             // cut threshold (4 = 2006 original, 6 = optimized)
  reg [3:0] cut_count;     // cuts in the current easing cycle (sat 15)
  reg [3:0] months_idle;   // months since the last Fed action (sat 15)
  reg [3:0] out_months;    // F2: months served of the 12-month stay-out
  reg       out;           // F2: 1 = stepped out of the market

  // F1 (2006 production machine): three states + a cycle-start clock.
  localparam [1:0] F1_ARMED   = 2'd0,  // invested, trigger armed
                   F1_RISKOFF = 2'd1,  // out of the market (model floor)
                   F1_NEUTRAL = 2'd2;  // invested, trigger disarmed
  reg [1:0] f1_state;
  reg [4:0] f1_cycle_months;  // MONTH strobes since the cycle's first cut (sat 31)

  wire trend_ok = uio_in[3];
  wire f2_mode  = uio_in[4];

  wire cycle_alive = (months_idle < 4'd12) && (cut_count != 4'd0);
  wire [3:0] cc_next = (cut_count == 4'd15) ? 4'd15 : cut_count + 4'd1;
  // F2 window: cuts N..N+2 (this cut itself refreshes the idle clock)
  wire [4:0] win_hi = {1'b0, n} + 5'd2;    // 5-bit: no wrap at n=13
  wire in_window_next = ({1'b0, cc_next} >= {1'b0, n}) &&
                        ({1'b0, cc_next} <= win_hi);
  // F2 only: the window arms and fires only on a broken trend. (F1's
  // trigger is its state machine, not this path.)
  wire fire = in_window_next && f2_mode && !trend_ok;
  // F1 clock: 18 months = 18 MONTH strobes since cycle start; the strobe
  // being processed counts (same-edge semantics, mirroring cc_next).
  wire [4:0] f1_cm_next = (f1_cycle_months == 5'd31) ? 5'd31
                                                     : f1_cycle_months + 5'd1;

  always @(posedge clk) begin
    if (!rst_n) begin
      n               <= 4'd4;    // the 2006 original out of reset
      cut_count       <= 4'd0;
      months_idle     <= 4'd0;
      out_months      <= 4'd0;
      out             <= 1'b0;
      f1_state        <= F1_ARMED;
      f1_cycle_months <= 5'd0;
    end else if (ena) begin
      if (uio_in[7]) begin
        // clamp so the window N..N+2 stays representable in 4 bits
        n <= (ui_in[3:0] == 4'd0) ? 4'd4 :
             (ui_in[3:0] > 4'd13) ? 4'd13 : ui_in[3:0];
      end else if (uio_in[1]) begin
        // HIKE: tightening resets the easing cycle. Stay invested through
        // tightening; F2's in-progress stay-out serves its full 12 months.
        // F1: a hike ALWAYS re-arms — it exits a risk-off immediately
        // (the 1983/1985 fix) and re-arms a disarmed NEUTRAL.
        cut_count       <= 4'd0;
        months_idle     <= 4'd0;
        f1_state        <= F1_ARMED;
        f1_cycle_months <= 5'd0;
      end else if (uio_in[0]) begin
        // CUT
        months_idle <= 4'd0;
        cut_count   <= cc_next;
        if (fire) begin
          out        <= 1'b1;   // F2: step out (or restart the clock if out)
          out_months <= 4'd0;
        end
        // F1: only an ARMED machine listens to cuts. The first cut of a
        // new cycle anchors the 18-month clock; the cut that reaches the
        // threshold steps out. RISKOFF is already out (no clock restart —
        // the anchor holds); NEUTRAL ignores cuts entirely.
        if (f1_state == F1_ARMED) begin
          if (cut_count == 4'd0)
            f1_cycle_months <= 5'd0;   // cycle start: anchor the clock
          if (cc_next >= n)
            f1_state <= F1_RISKOFF;
        end
      end else if (uio_in[2]) begin
        // MONTH tick
        if (months_idle != 4'd15)
          months_idle <= months_idle + 4'd1;
        if (months_idle >= 4'd11)
          cut_count <= 4'd0;    // 12 months of Fed silence: cycle is dead
        if (out) begin
          if (out_months >= 4'd11) begin
            out         <= 1'b0;   // 12 months served: resume (F2)
            out_months  <= 4'd0;
            cut_count   <= 4'd0;   // clean slate on re-entry
            months_idle <= 4'd0;
          end else begin
            out_months <= out_months + 4'd1;
          end
        end
        // F1: the cycle clock runs on months, anchored at cycle start.
        // 18 strobes after the first cut, a risk-off ends in NEUTRAL —
        // invested but disarmed until the next hike (the 2001/2020 fix).
        f1_cycle_months <= f1_cm_next;
        if (f1_state == F1_RISKOFF && f1_cm_next >= 5'd18)
          f1_state <= F1_NEUTRAL;
      end
    end
  end

  wire window_armed = !out && cycle_alive &&
                      ({1'b0, cut_count} >= {1'b0, n}) &&
                      ({1'b0, cut_count} <= win_hi);
  wire f1_out   = (f1_state == F1_RISKOFF);
  wire f1_armed = (f1_state == F1_ARMED);

  // Same pin map in both modes; F1 NEUTRAL reads as INVESTED=1, ARMED=0.
  assign uo_out  = f2_mode
      ? {~out,    window_armed, out,    cycle_alive, cut_count}
      : {~f1_out, f1_armed,     f1_out, cycle_alive, cut_count};
  assign uio_out = 8'b0;
  assign uio_oe  = 8'b0;

  wire _unused = &{ui_in[7:4], uio_in[6:5], 1'b0};

endmodule
