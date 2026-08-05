"""cocotb testbench for tt_um_rowles_fedmodel — RTL vs bit-exact reference.

Coverage: reset, the F1 2006 production machine (trigger at N cuts,
immediate hike-exit, 18-month cycle-start clock into NEUTRAL, cuts
ignored while NEUTRAL, hike re-arm), the seven graded episodes from the
P4 H4 ledger (1983, 1985, 1989-94, 2001-04, 2008-15, 2020-22, 2024-live)
as directed tests, hike reset, idle-cycle death, F2 trend gating (the
1984/2026 soft-landing skip AND the 2001/2008 honored exits), F2 stay-out
clock restart on repeated window cuts, programmable N (the optimized
variant), invested-through-tightening, and a random event soak.

Episode tests drive the ledger's calendar as event strobes: one CUT/HIKE
per Fed action, one MONTH per month boundary (18 months = 18 MONTH
strobes from the cycle-start cut). Exact intra-month day spacing is
below the chip's abstraction and does not exist here.

Reads settle 1 us past the rising edge (chip-one lesson: reading at the
edge races the flip-flop updates, at RTL and GL alike).
"""
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer

from reference_model import (FedModelRef, CUT, HIKE, MONTH, TREND_OK,
                             F2_MODE, LOAD_N,
                             F1_ARMED, F1_RISKOFF, F1_NEUTRAL)


async def start(dut):
    clock = Clock(dut.clk, 20, units="us")
    cocotb.start_soon(clock.start())
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 1)
    await Timer(1, units="us")
    return FedModelRef()


async def ev(dut, ref, ui, uio, msg=""):
    dut.ui_in.value = ui
    dut.uio_in.value = uio
    await ClockCycles(dut.clk, 1)
    await Timer(1, units="us")
    expected = ref.step(ui, uio)
    got = int(dut.uo_out.value)
    assert got == expected, (
        f"{msg}: uo_out={got:#04x} expected={expected:#04x} "
        f"(n={ref.n} cc={ref.cut_count} idle={ref.months_idle} "
        f"out={ref.out} out_m={ref.out_months} f1_st={ref.f1_state} "
        f"f1_cm={ref.f1_cycle_months})")


async def months(dut, ref, k, msg, out_expected):
    """k MONTH strobes, asserting the F1 call after each."""
    for m in range(k):
        await ev(dut, ref, 0, MONTH, f"{msg}[{m + 1}/{k}]")
        assert ref.f1_invested != out_expected, \
            f"{msg}[{m + 1}/{k}]: expected {'OUT' if out_expected else 'IN'}"


@cocotb.test()
async def test_reset_invested(dut):
    ref = await start(dut)
    assert int(dut.uo_out.value) & 0x80, "must be INVESTED out of reset"
    assert int(dut.uo_out.value) & 0x40, "trigger must be ARMED out of reset"
    assert int(dut.uio_oe.value) == 0


@cocotb.test()
async def test_f1_exit_at_four_neutral_at_eighteen(dut):
    """The core 2006 machine: 4th cut -> out; 18 MONTH strobes from the
    cycle-start cut -> NEUTRAL (invested, disarmed); hike -> re-armed."""
    ref = await start(dut)
    for i in range(3):
        await ev(dut, ref, 0, CUT, f"cut{i+1}")
        assert ref.f1_invested, "three cuts must not exit"
    await ev(dut, ref, 0, CUT, "cut4")
    assert not ref.f1_invested, "fourth cut exits (F1 original)"
    assert ref.f1_state == F1_RISKOFF
    # cuts came back-to-back: the clock has 18 strobes left to run
    await months(dut, ref, 17, "riskoff", out_expected=1)
    await ev(dut, ref, 0, MONTH, "month18")
    assert ref.f1_invested, "18 months after cycle start: NEUTRAL, invested"
    assert ref.f1_state == F1_NEUTRAL
    await ev(dut, ref, 0, CUT, "cut_in_neutral")
    assert ref.f1_invested, "NEUTRAL ignores cuts: no re-trigger"
    await ev(dut, ref, 0, HIKE, "hike_rearms")
    assert ref.f1_state == F1_ARMED, "hike re-arms the machine"
    for i in range(4):
        await ev(dut, ref, 0, CUT, f"cut{i+1}b")
    assert not ref.f1_invested, "re-armed machine triggers again at four"


@cocotb.test()
async def test_f1_neutral_ignores_cuts(dut):
    """The structural rule: once NEUTRAL, no cut count re-triggers —
    only a hike re-arms (1991-92 #10-22, 2002-03, 2008 #7-10 class)."""
    ref = await start(dut)
    for i in range(4):
        await ev(dut, ref, 0, CUT, f"cut{i+1}")
    for m in range(18):
        await ev(dut, ref, 0, MONTH, f"clock{m+1}")
    assert ref.f1_state == F1_NEUTRAL
    for i in range(15):
        await ev(dut, ref, 0, CUT, f"neutral_cut{i+1}")
        assert ref.f1_invested and ref.f1_state == F1_NEUTRAL, \
            "cuts in NEUTRAL are ignored, however many"
    for m in range(30):
        await ev(dut, ref, 0, MONTH, f"neutral_month{m+1}")
        assert ref.f1_state == F1_NEUTRAL, "time alone never exits NEUTRAL"
    await ev(dut, ref, 0, HIKE, "hike")
    assert ref.f1_state == F1_ARMED, "only the hike re-arms"


@cocotb.test()
async def test_f1_riskoff_cuts_do_not_restart_clock(dut):
    """The clock anchors at CYCLE START: cuts landing during the
    risk-off neither extend nor restart it (unlike the June rule)."""
    ref = await start(dut)
    for i in range(4):
        await ev(dut, ref, 0, CUT, f"cut{i+1}")
    await months(dut, ref, 10, "served", out_expected=1)
    for i in range(3):
        await ev(dut, ref, 0, CUT, f"late_cut{i+1}")
        assert not ref.f1_invested, "still out; late cuts change nothing"
    await months(dut, ref, 7, "served_b", out_expected=1)
    await ev(dut, ref, 0, MONTH, "month18")
    assert ref.f1_state == F1_NEUTRAL, \
        "NEUTRAL exactly 18 strobes after cycle start, late cuts or not"


# ---------------------------------------------------------------------------
# The seven graded episodes (P4 H4 per-cycle ledger), calendar -> strobes.
# ---------------------------------------------------------------------------

@cocotb.test()
async def test_episode_1983_hike_exit(dut):
    """Ledger #1: start 1982-10, trigger 1982-12, HIKE 1983-03 ends the
    risk-off at three months — the June rule sat out twelve."""
    ref = await start(dut)
    await ev(dut, ref, 0, CUT, "oct82_cut1")       # cycle start
    await ev(dut, ref, 0, MONTH, "oct82")
    await ev(dut, ref, 0, CUT, "nov82_cut2")
    await ev(dut, ref, 0, MONTH, "nov82")
    await ev(dut, ref, 0, CUT, "dec82_cut3")
    await ev(dut, ref, 0, CUT, "dec82_cut4")
    assert ref.f1_state == F1_RISKOFF, "4th cut Dec-82 triggers"
    await ev(dut, ref, 0, MONTH, "dec82")
    await months(dut, ref, 3, "jan-mar83", out_expected=1)   # 3 months out
    await ev(dut, ref, 0, HIKE, "hike_mar83")
    assert ref.f1_invested and ref.f1_state == F1_ARMED, \
        "the 1983-03 hike exits immediately AND re-arms"


@cocotb.test()
async def test_episode_1985_hike_exit(dut):
    """Ledger #2: start 1984-09, trigger 1984-10, HIKE 1985-01 — again a
    three-month lockout instead of thirteen."""
    ref = await start(dut)
    await ev(dut, ref, 0, CUT, "sep84_cut1")
    await ev(dut, ref, 0, MONTH, "sep84")
    for i in range(3):
        await ev(dut, ref, 0, CUT, f"oct84_cut{i+2}")
    assert ref.f1_state == F1_RISKOFF, "4th cut Oct-84 triggers"
    await ev(dut, ref, 0, MONTH, "oct84")
    await months(dut, ref, 3, "nov84-jan85", out_expected=1)
    await ev(dut, ref, 0, HIKE, "hike_jan85")
    assert ref.f1_invested and ref.f1_state == F1_ARMED


@cocotb.test()
async def test_episode_1989_1994_neutral_span(dut):
    """Ledger #3: start 1989-06, trigger 1989-10, clock 1990-12 ->
    NEUTRAL; the 1991-92 cut barrage (#10-22) is ignored; the 1994-02
    hike re-arms."""
    ref = await start(dut)
    await ev(dut, ref, 0, CUT, "jun89_cut1")       # cycle start
    await ev(dut, ref, 0, MONTH, "jun89")
    await ev(dut, ref, 0, CUT, "jul89_cut2")
    await ev(dut, ref, 0, MONTH, "jul89")
    await ev(dut, ref, 0, CUT, "aug89_cut3")
    await ev(dut, ref, 0, MONTH, "aug89")
    await ev(dut, ref, 0, MONTH, "sep89")
    await ev(dut, ref, 0, CUT, "oct89_cut4")
    assert ref.f1_state == F1_RISKOFF, "4th cut Oct-89 triggers"
    await ev(dut, ref, 0, MONTH, "oct89")          # clock: 5 of 18
    # Nov-89 .. Nov-90: cuts trickle on while out; the anchor holds
    for i, mo in enumerate(["nov89", "dec89", "feb90", "jul90", "oct90"]):
        await ev(dut, ref, 0, CUT, f"{mo}_cut{i+5}")
        assert not ref.f1_invested
    await months(dut, ref, 12, "nov89-oct90", out_expected=1)
    await ev(dut, ref, 0, MONTH, "nov90")          # clock: 18 -> NEUTRAL
    assert ref.f1_state == F1_NEUTRAL, \
        "18 months after Jun-89: NEUTRAL at Dec-90 (ledger clock 1990-12-06)"
    # 1991-92: cuts #10-22 — thirteen cuts, all ignored
    for i in range(13):
        await ev(dut, ref, 0, CUT, f"cut{i+10}_9192")
        await ev(dut, ref, 0, MONTH, f"m_9192_{i+1}")
        assert ref.f1_invested and ref.f1_state == F1_NEUTRAL, \
            f"cut #{i+10} ignored in NEUTRAL"
    # 1993: a silent year; NEUTRAL holds regardless of cycle death
    for m in range(13):
        await ev(dut, ref, 0, MONTH, f"quiet93_{m+1}")
        assert ref.f1_state == F1_NEUTRAL
    await ev(dut, ref, 0, HIKE, "hike_feb94")
    assert ref.f1_state == F1_ARMED, "the 1994-02 hike re-arms"


@cocotb.test()
async def test_episode_2001_clock_expiry(dut):
    """Ledger #4: start 2001-01, trigger 2001-04, clock expiry Jul-2002
    (18 months from cycle START — one month longer out than the June
    rule, through the -7.9% July); cuts #12-13 in 2002-03 ignored;
    hike 2004-06 re-arms."""
    ref = await start(dut)
    await ev(dut, ref, 0, CUT, "jan01_cut1")       # 2001-01-03, cycle start
    await ev(dut, ref, 0, CUT, "jan01_cut2")       # 2001-01-31
    await ev(dut, ref, 0, MONTH, "jan01")          # clock: 1
    await ev(dut, ref, 0, MONTH, "feb01")          # clock: 2
    await ev(dut, ref, 0, CUT, "mar01_cut3")
    await ev(dut, ref, 0, MONTH, "mar01")          # clock: 3
    await ev(dut, ref, 0, CUT, "apr01_cut4")       # 2001-04-18: trigger
    assert ref.f1_state == F1_RISKOFF
    await ev(dut, ref, 0, MONTH, "apr01")          # clock: 4
    # cuts #5-11 through Dec-01, all while out, none move the clock
    for i, mo in enumerate(["may01", "jun01", "aug01", "sep01", "oct01",
                            "nov01", "dec01"]):
        await ev(dut, ref, 0, CUT, f"{mo}_cut{i+5}")
        await ev(dut, ref, 0, MONTH, mo)           # clock: 5..11
        assert not ref.f1_invested
    await months(dut, ref, 6, "jan-jun02", out_expected=1)   # clock: 12..17
    await ev(dut, ref, 0, MONTH, "jun02_end")      # clock: 18 -> NEUTRAL
    assert ref.f1_state == F1_NEUTRAL, \
        "clock expiry Jul-2002 (ledger 2002-07-05), 15 months out"
    # cuts #12 (Nov-02) and #13 (Jun-03): ignored in NEUTRAL
    await months(dut, ref, 4, "jul-oct02", out_expected=0)
    await ev(dut, ref, 0, CUT, "nov02_cut12")
    assert ref.f1_state == F1_NEUTRAL, "cut #12 ignored"
    await months(dut, ref, 7, "nov02-may03", out_expected=0)
    await ev(dut, ref, 0, CUT, "jun03_cut13")
    assert ref.f1_state == F1_NEUTRAL, "cut #13 ignored"
    await months(dut, ref, 12, "jun03-may04", out_expected=0)
    await ev(dut, ref, 0, HIKE, "hike_jun04")
    assert ref.f1_state == F1_ARMED, "the 2004-06 hike re-arms"


@cocotb.test()
async def test_episode_2008_2015_neutral_span(dut):
    """Ledger #5: start 2007-09, trigger 2008-01, clock 2009-03 ->
    NEUTRAL; cuts #7-10 (late 2008) change nothing; NEUTRAL holds nearly
    seven years until the 2015-12 hike."""
    ref = await start(dut)
    await ev(dut, ref, 0, CUT, "sep07_cut1")       # 2007-09-18, cycle start
    await ev(dut, ref, 0, MONTH, "sep07")          # clock: 1
    await ev(dut, ref, 0, CUT, "oct07_cut2")
    await ev(dut, ref, 0, MONTH, "oct07")
    await ev(dut, ref, 0, MONTH, "nov07")
    await ev(dut, ref, 0, CUT, "dec07_cut3")
    await ev(dut, ref, 0, MONTH, "dec07")          # clock: 4
    await ev(dut, ref, 0, CUT, "jan08_cut4")       # 2008-01-22: trigger
    assert ref.f1_state == F1_RISKOFF
    await ev(dut, ref, 0, CUT, "jan08_cut5")       # 2008-01-30
    await ev(dut, ref, 0, MONTH, "jan08")          # clock: 5
    await ev(dut, ref, 0, CUT, "mar08_cut6")
    await months(dut, ref, 8, "feb-sep08", out_expected=1)   # clock: 6..13
    # cuts #7-10: Oct-08 x2, Dec-08 — deep-cycle cuts, no clock effect
    await ev(dut, ref, 0, CUT, "oct08_cut7")
    await ev(dut, ref, 0, CUT, "oct08_cut8")
    await ev(dut, ref, 0, MONTH, "oct08")          # clock: 14
    await ev(dut, ref, 0, MONTH, "nov08")          # clock: 15
    await ev(dut, ref, 0, CUT, "dec08_cut9")
    await ev(dut, ref, 0, CUT, "dec08_cut10")      # to the zero bound
    await ev(dut, ref, 0, MONTH, "dec08")          # clock: 16
    assert not ref.f1_invested, "still out through the cut barrage"
    await ev(dut, ref, 0, MONTH, "jan09")          # clock: 17
    await ev(dut, ref, 0, MONTH, "feb09")          # clock: 18 -> NEUTRAL
    assert ref.f1_state == F1_NEUTRAL, \
        "18 months after Sep-07: NEUTRAL at Mar-09 (ledger 2009-03-19)"
    # ZIRP: nearly seven silent years; NEUTRAL holds (cycle death included)
    for m in range(81):
        await ev(dut, ref, 0, MONTH, f"zirp{m+1}")
        assert ref.f1_state == F1_NEUTRAL and ref.f1_invested
    await ev(dut, ref, 0, HIKE, "hike_dec15")
    assert ref.f1_state == F1_ARMED, "the 2015-12 liftoff re-arms"


@cocotb.test()
async def test_episode_2020_reentry(dut):
    """Ledger #6: start 2019-08, trigger 2020-03, clock -> NEUTRAL at
    Feb-2021 — two months before the June rule's Apr-2021 re-entry;
    hike 2022-03 re-arms."""
    ref = await start(dut)
    await ev(dut, ref, 0, CUT, "aug19_cut1")       # 2019-08-01, cycle start
    await ev(dut, ref, 0, MONTH, "aug19")          # clock: 1
    await ev(dut, ref, 0, CUT, "sep19_cut2")
    await ev(dut, ref, 0, MONTH, "sep19")
    await ev(dut, ref, 0, CUT, "oct19_cut3")
    await ev(dut, ref, 0, MONTH, "oct19")          # clock: 3
    await months(dut, ref, 4, "nov19-feb20", out_expected=0)  # clock: 7, idle
    assert ref.f1_state == F1_ARMED and ref.cycle_alive(), \
        "four quiet months: cycle still alive, still armed"
    await ev(dut, ref, 0, CUT, "mar20_cut4")       # 2020-03-03: trigger
    assert ref.f1_state == F1_RISKOFF, "COVID emergency cut #4 triggers"
    await ev(dut, ref, 0, CUT, "mar20_cut5")       # 2020-03-15, to zero
    await ev(dut, ref, 0, MONTH, "mar20")          # clock: 8
    await months(dut, ref, 9, "apr-dec20", out_expected=1)    # clock: 9..17
    await ev(dut, ref, 0, MONTH, "jan21")          # clock: 18 -> NEUTRAL
    assert ref.f1_state == F1_NEUTRAL, \
        "18 months after Aug-19: invested Feb-2021 (ledger 2021-01-30)"
    for m in range(13):
        await ev(dut, ref, 0, MONTH, f"neutral21_{m+1}")
        assert ref.f1_invested
    await ev(dut, ref, 0, HIKE, "hike_mar22")
    assert ref.f1_state == F1_ARMED, "the 2022-03 hike re-arms"


@cocotb.test()
async def test_episode_2024_live_neutral(dut):
    """Ledger #7 (the live cycle): start 2024-09, slow trickle, trigger
    2025-09 at month 12, clock -> NEUTRAL at Mar-2026 after only six
    months out — the short residual clock. No hike yet: still NEUTRAL."""
    ref = await start(dut)
    await ev(dut, ref, 0, CUT, "sep24_cut1")       # 2024-09-19, cycle start
    await ev(dut, ref, 0, MONTH, "sep24")          # clock: 1
    await ev(dut, ref, 0, MONTH, "oct24")
    await ev(dut, ref, 0, CUT, "nov24_cut2")
    await ev(dut, ref, 0, MONTH, "nov24")
    await ev(dut, ref, 0, CUT, "dec24_cut3")
    await ev(dut, ref, 0, MONTH, "dec24")          # clock: 4
    await months(dut, ref, 8, "jan-aug25", out_expected=0)    # clock: 12
    assert ref.f1_state == F1_ARMED and ref.cycle_alive(), \
        "eight quiet months (<12): the 2024 cycle is still alive"
    await ev(dut, ref, 0, CUT, "sep25_cut4")       # 2025-09-18: trigger
    assert ref.f1_state == F1_RISKOFF, "cut #4 a year into the cycle"
    await ev(dut, ref, 0, MONTH, "sep25")          # clock: 13
    await months(dut, ref, 4, "oct25-jan26", out_expected=1)  # clock: 17
    await ev(dut, ref, 0, MONTH, "feb26")          # clock: 18 -> NEUTRAL
    assert ref.f1_state == F1_NEUTRAL, \
        "six months out, then NEUTRAL Mar-2026 (ledger 2026-03-21)"
    await ev(dut, ref, 0, MONTH, "mar26")
    assert ref.f1_invested and ref.f1_state == F1_NEUTRAL, \
        "live state: NEUTRAL, invested, disarmed, awaiting a hike"


# ---------------------------------------------------------------------------
# Shared machinery and the F2 generation (unchanged behavior).
# ---------------------------------------------------------------------------

@cocotb.test()
async def test_hike_resets_cycle(dut):
    ref = await start(dut)
    for i in range(3):
        await ev(dut, ref, 0, CUT, f"cut{i+1}")
    await ev(dut, ref, 0, HIKE, "hike")
    for i in range(3):
        await ev(dut, ref, 0, CUT, f"cut{i+1}b")
    assert ref.f1_invested, "hike reset the count; 3 more cuts stay invested"
    await ev(dut, ref, 0, CUT, "cut4b")
    assert not ref.f1_invested


@cocotb.test()
async def test_idle_year_kills_cycle(dut):
    ref = await start(dut)
    for i in range(3):
        await ev(dut, ref, 0, CUT, f"cut{i+1}")
    for m in range(12):
        await ev(dut, ref, 0, MONTH, f"idle{m+1}")
    await ev(dut, ref, 0, CUT, "cut_after_dead_cycle")
    assert ref.f1_invested and ref.cut_count == 1, \
        "12 silent months reset the cycle; this cut starts a fresh count"


@cocotb.test()
async def test_f2_soft_landing_skip(dut):
    """The 1984/2026 tape: six cuts, trend never breaks, model stays in."""
    ref = await start(dut)
    for i in range(6):
        await ev(dut, ref, 0, CUT | F2_MODE | TREND_OK, f"softcut{i+1}")
        assert ref.invested, "trend intact: window armed but never honored"


@cocotb.test()
async def test_f2_honored_on_trend_break(dut):
    """The 2001/2008 tape: window + broken trend = out."""
    ref = await start(dut)
    for i in range(4):
        await ev(dut, ref, 0, CUT | F2_MODE | TREND_OK, f"cut{i+1}")
    assert ref.invested
    await ev(dut, ref, 0, CUT | F2_MODE, "cut5_trend_broken")
    assert not ref.invested, "cut in window with trend broken fires the exit"


@cocotb.test()
async def test_f2_clock_restart_on_window_cut(dut):
    ref = await start(dut)
    for i in range(4):
        await ev(dut, ref, 0, CUT | F2_MODE, f"cut{i+1}")
    assert not ref.invested
    for m in range(6):
        await ev(dut, ref, 0, MONTH | F2_MODE, f"served{m+1}")
    await ev(dut, ref, 0, CUT | F2_MODE, "cut5_restarts_clock")
    assert ref.out_months == 0, "window cut restarts the stay-out clock"
    for m in range(11):
        await ev(dut, ref, 0, MONTH | F2_MODE, f"served_b{m+1}")
        assert not ref.invested
    await ev(dut, ref, 0, MONTH | F2_MODE, "served_b12")
    assert ref.invested


@cocotb.test()
async def test_optimized_n6(dut):
    ref = await start(dut)
    await ev(dut, ref, 6, LOAD_N, "load N=6")
    for i in range(5):
        await ev(dut, ref, 0, CUT, f"cut{i+1}")
        assert ref.f1_invested, "five cuts under N=6 stay invested"
    await ev(dut, ref, 0, CUT, "cut6")
    assert not ref.f1_invested, "sixth cut exits under the optimized threshold"


@cocotb.test()
async def test_invested_through_tightening(dut):
    ref = await start(dut)
    for i in range(10):
        await ev(dut, ref, 0, HIKE, f"hike{i+1}")
        assert ref.f1_invested, "stay invested through the entire hiking cycle"


@cocotb.test()
async def test_random_event_soak(dut):
    ref = await start(dut)
    rng = random.Random(2006)   # the vintage year
    events = [CUT, HIKE, MONTH, CUT | F2_MODE | TREND_OK, CUT | F2_MODE,
              MONTH | F2_MODE, (LOAD_N, 6), (LOAD_N, 4)]
    for i in range(1500):
        e = rng.choice(events)
        ui, uio = (e[1], e[0]) if isinstance(e, tuple) else (0, e)
        await ev(dut, ref, ui, uio, f"soak[{i}]")
