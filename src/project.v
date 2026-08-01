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
 * threshold, step out of the market and stay out for twelve months, then
 * resume. Stay invested through tightening cycles: hiking has
 * historically been a rising-market regime.
 *
 * The chip holds THREE generations of the model:
 *   F1 (2006 original): reach the cut threshold -> out, unconditionally.
 *   Optimized variant: same rule, threshold moved from 4 to 6 (load N).
 *   F2 (2026 validated revision): the cut window only ARMS; the exit
 *      fires only if the trend is also broken (TREND_OK pin low). The
 *      revision exists because the unconditional rule's exits in 1982
 *      and 1984 were soft-landing false positives, while 2001, 2008,
 *      and 2020 — where the trend HAD broken — were the real ones.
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
 * CYCLE SEMANTICS (validated spec): the easing cycle resets on any hike
 * or after 12 months without any Fed action. The exit window is cuts
 * N through N+2 of a live cycle (4-6 in the house configuration); each
 * qualifying cut restarts the 12-month stay-out clock.
 *
 * OUTPUTS:
 *   uo_out[7]   : INVESTED — the call (1 = in the market)
 *   uo_out[6]   : WINDOW_ARMED — inside cuts N..N+2 of a live cycle
 *   uo_out[5]   : OUT_STATE — in the 12-month stay-out (= !INVESTED)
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
  reg [3:0] out_months;    // months served of the 12-month stay-out
  reg       out;           // 1 = stepped out of the market

  wire trend_ok = uio_in[3];
  wire f2_mode  = uio_in[4];

  wire cycle_alive = (months_idle < 4'd12) && (cut_count != 4'd0);
  wire [3:0] cc_next = (cut_count == 4'd15) ? 4'd15 : cut_count + 4'd1;
  // window: cuts N..N+2 (this cut itself refreshes the idle clock)
  wire [4:0] win_hi = {1'b0, n} + 5'd2;    // 5-bit: no wrap at n=13
  wire in_window_next = ({1'b0, cc_next} >= {1'b0, n}) &&
                        ({1'b0, cc_next} <= win_hi);
  // F1 fires on the window unconditionally; F2 requires the trend broken
  wire fire = in_window_next && (f2_mode ? !trend_ok : 1'b1);

  always @(posedge clk) begin
    if (!rst_n) begin
      n           <= 4'd4;    // the 2006 original out of reset
      cut_count   <= 4'd0;
      months_idle <= 4'd0;
      out_months  <= 4'd0;
      out         <= 1'b0;
    end else if (ena) begin
      if (uio_in[7]) begin
        // clamp so the window N..N+2 stays representable in 4 bits
        n <= (ui_in[3:0] == 4'd0) ? 4'd4 :
             (ui_in[3:0] > 4'd13) ? 4'd13 : ui_in[3:0];
      end else if (uio_in[1]) begin
        // HIKE: tightening resets the easing cycle. Stay invested through
        // tightening; an in-progress stay-out serves its full 12 months.
        cut_count   <= 4'd0;
        months_idle <= 4'd0;
      end else if (uio_in[0]) begin
        // CUT
        months_idle <= 4'd0;
        cut_count   <= cc_next;
        if (fire) begin
          out        <= 1'b1;   // step out (or restart the clock if out)
          out_months <= 4'd0;
        end
      end else if (uio_in[2]) begin
        // MONTH tick
        if (months_idle != 4'd15)
          months_idle <= months_idle + 4'd1;
        if (months_idle >= 4'd11)
          cut_count <= 4'd0;    // 12 months of Fed silence: cycle is dead
        if (out) begin
          if (out_months >= 4'd11) begin
            out         <= 1'b0;   // 12 months served: resume
            out_months  <= 4'd0;
            cut_count   <= 4'd0;   // clean slate on re-entry
            months_idle <= 4'd0;
          end else begin
            out_months <= out_months + 4'd1;
          end
        end
      end
    end
  end

  wire window_armed = !out && cycle_alive &&
                      ({1'b0, cut_count} >= {1'b0, n}) &&
                      ({1'b0, cut_count} <= win_hi);

  assign uo_out  = {~out, window_armed, out, cycle_alive, cut_count};
  assign uio_out = 8'b0;
  assign uio_oe  = 8'b0;

  wire _unused = &{ui_in[7:4], uio_in[6:5], 1'b0};

endmodule
