"""cocotb testbench for tt_um_rowles_fedmodel — RTL vs bit-exact reference.

Coverage: reset, F1 unconditional exit at N cuts, 12-month stay-out and
resume, hike reset, idle-cycle death, F2 trend gating (the 1984/2026
soft-landing skip AND the 2001/2008 honored exits), stay-out clock
restart on repeated window cuts, programmable N (the optimized variant),
invested-through-tightening, and a random event soak.

Reads settle 1 us past the rising edge (chip-one lesson: reading at the
edge races the flip-flop updates, at RTL and GL alike).
"""
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer

from reference_model import FedModelRef, CUT, HIKE, MONTH, TREND_OK, F2_MODE, LOAD_N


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
        f"out={ref.out} out_m={ref.out_months})")


@cocotb.test()
async def test_reset_invested(dut):
    ref = await start(dut)
    assert int(dut.uo_out.value) & 0x80, "must be INVESTED out of reset"
    assert int(dut.uio_oe.value) == 0


@cocotb.test()
async def test_f1_exit_at_four_and_resume(dut):
    ref = await start(dut)
    for i in range(3):
        await ev(dut, ref, 0, CUT, f"cut{i+1}")
        assert ref.invested, "three cuts must not exit"
    await ev(dut, ref, 0, CUT, "cut4")
    assert not ref.invested, "fourth cut exits (F1 original)"
    for m in range(11):
        await ev(dut, ref, 0, MONTH, f"out_month{m+1}")
        assert not ref.invested, "stay out the full 12 months"
    await ev(dut, ref, 0, MONTH, "out_month12")
    assert ref.invested, "resume after 12 months"
    assert ref.cut_count == 0, "clean slate on re-entry"


@cocotb.test()
async def test_hike_resets_cycle(dut):
    ref = await start(dut)
    for i in range(3):
        await ev(dut, ref, 0, CUT, f"cut{i+1}")
    await ev(dut, ref, 0, HIKE, "hike")
    for i in range(3):
        await ev(dut, ref, 0, CUT, f"cut{i+1}b")
    assert ref.invested, "hike reset the count; 3 more cuts stay invested"
    await ev(dut, ref, 0, CUT, "cut4b")
    assert not ref.invested


@cocotb.test()
async def test_idle_year_kills_cycle(dut):
    ref = await start(dut)
    for i in range(3):
        await ev(dut, ref, 0, CUT, f"cut{i+1}")
    for m in range(12):
        await ev(dut, ref, 0, MONTH, f"idle{m+1}")
    await ev(dut, ref, 0, CUT, "cut_after_dead_cycle")
    assert ref.invested and ref.cut_count == 1, \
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
        assert ref.invested, "five cuts under N=6 stay invested"
    await ev(dut, ref, 0, CUT, "cut6")
    assert not ref.invested, "sixth cut exits under the optimized threshold"


@cocotb.test()
async def test_invested_through_tightening(dut):
    ref = await start(dut)
    for i in range(10):
        await ev(dut, ref, 0, HIKE, f"hike{i+1}")
        assert ref.invested, "stay invested through the entire hiking cycle"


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
