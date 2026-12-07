"""The SDRAM controller with the open-page policy.

With the policy on, the controller remembers the open row of every bank:
a hit (same row of the same bank) skips ACTIVE and tRCD, a miss closes
the row with PRECHARGE and opens the new one, and a refresh closes all
rows first. The chip model fails the simulation on any broken chip rule
(tRAS, tRP, tRCD, tRC, tWR, tREFI, a command to a closed bank), so a
passing run also proves the controller obeys the chip. The tests check
the data against a Python copy of the memory and the cycles of each
access against the timings of `sdram_pkg`.

"""

import re
from pathlib import Path

import cocotb
from cocotb.triggers import RisingEdge

from tests.python.unittests.checks import (
    Prng,
    check_equal,
    check_true,
    log_info,
)
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.sdram_ctrl import (
    LINE,
    Requester,
    model_word,
    start,
)
from tests.python.unittests.ram.sdram_helpers import addr_bits, mem_ns

PKG = Path(__file__).parents[4] / "src/RAM/SoC/sdram/sdram_pkg.vhd"
PS_PER_NS = 1000
BANKS = 4
ROW_BITS = 13
SEED = 11
RANDOM_ACCESSES = 400
ROWS_IN_RANDOM = 3
HIT_TRAFFIC = 300  # accesses to one row, enough for several refreshes
MIN_REFRESHES = 2


def pkg_ps(name: str) -> int:
    """Return a timing constant of `sdram_pkg`, in picoseconds."""
    text = PKG.read_text(encoding="utf-8")
    found = re.search(rf"constant {name}\s*:\s*natural\s*:=\s*([0-9_]+)", text)
    if found is None:
        raise AssertionError(f"{name} not found in sdram_pkg")
    return int(found.group(1).replace("_", ""))


def to_cycles(dut: Dut, name: str) -> int:
    """Return a `sdram_pkg` timing in design clocks, rounded up."""
    tck_ps = round(mem_ns(dut) * PS_PER_NS)
    return -(-pkg_ps(name) // tck_ps)


def address(dut: Dut, row: int, bank: int, col: int) -> int:
    """Return the word address of a row, a bank and a word column."""
    word_col_bits = addr_bits(dut) - ROW_BITS - 2
    return (row << (word_col_bits + 2)) | (bank << word_col_bits) | col


async def idle(dut: Dut, clocks: int) -> None:
    """Let the requester stay quiet for some clocks."""
    for _ in range(clocks):
        await RisingEdge(dut.i_clk)


@cocotb.test()
async def test_hit_skips_active_and_trcd(dut: Dut):
    """A hit costs tRCD fewer clocks than the first access of a row."""
    await start(dut)
    req = Requester(dut)
    first = address(dut, 5, 1, 10)
    await req.word(False, first)
    cold = req.cycles
    await req.word(False, first + 1)
    hit = req.cycles
    log_info(f"cold={cold} hit={hit}")
    check_equal(cold - hit, to_cycles(dut, "T_RCD_PS"))
    await req.word(True, first + 2, 0x12345678)
    check_true(req.cycles <= hit, "a write hit is not slower than a read")


@cocotb.test()
async def test_miss_closes_and_reopens(dut: Dut):
    """A miss in an open bank costs a PRECHARGE, tRP and the ACTIVE."""
    await start(dut)
    req = Requester(dut)
    row_a = address(dut, 1, 2, 3)
    row_b = address(dut, 2, 2, 3)
    await req.word(True, row_a, 0xAAAA0001)
    await req.word(True, row_b, 0xBBBB0002)
    await req.word(False, row_a)
    await req.word(False, row_a + 1)
    hit = req.cycles
    await req.word(False, row_b)
    miss = req.cycles
    log_info(f"hit={hit} miss={miss}")
    extra = to_cycles(dut, "T_RP_PS") + to_cycles(dut, "T_RCD_PS")
    check_equal(miss, hit + extra)
    check_equal(await req.word(False, row_a), 0xAAAA0001)
    check_equal(await req.word(False, row_b), 0xBBBB0002)


@cocotb.test()
async def test_banks_keep_their_rows(dut: Dut):
    """Every bank keeps its own open row while the others are used."""
    await start(dut)
    req = Requester(dut)
    for bank in range(BANKS):
        await req.word(True, address(dut, 7 + bank, bank, 0), 0xC0 + bank)
    for bank in range(BANKS):
        got = await req.word(False, address(dut, 7 + bank, bank, 0))
        check_equal(got, 0xC0 + bank)
    hit = req.cycles
    await req.word(False, address(dut, 7, 0, 1))
    check_equal(req.cycles, hit, "the row of bank 0 is still open")
    # a bank switch to a closed or open bank never disturbs the others
    await req.word(False, address(dut, 9, 1, 0))
    await req.word(False, address(dut, 7, 0, 2))
    check_equal(req.cycles, hit, "bank 0 kept its row across a bank 1 miss")


@cocotb.test()
async def test_write_then_read_same_row(dut: Dut):
    """Reads right after writes to the same row return the new data."""
    await start(dut)
    req = Requester(dut)
    base = address(dut, 3, 0, 40)
    for i in range(8):
        await req.word(True, base + i, 0xD0000000 + i)
        check_equal(await req.word(False, base + i), 0xD0000000 + i)
    await req.word(True, base, 0x11223344)
    await req.word(True, base, 0xAABBCCDD, 0b0101)
    check_equal(await req.word(False, base), 0x11BB33DD)
    for i in range(1, 8):
        check_equal(await req.word(False, base + i), 0xD0000000 + i)
        check_equal(await model_word(dut, base + i), 0xD0000000 + i)


@cocotb.test()
async def test_write_then_miss_waits_twr(dut: Dut):
    """A write followed by a miss obeys tWR and tRAS."""
    await start(dut)
    req = Requester(dut)
    for n in range(16):
        await req.word(True, address(dut, 10 + n, 3, 5), 0xE0000000 + n)
        await req.word(True, address(dut, 40 + n, 3, 6), 0xF0000000 + n)
    for n in range(16):
        check_equal(
            await req.word(False, address(dut, 10 + n, 3, 5)),
            0xE0000000 + n,
        )
        check_equal(
            await req.word(False, address(dut, 40 + n, 3, 6)),
            0xF0000000 + n,
        )


@cocotb.test()
async def test_line_hits(dut: Dut):
    """Line accesses hit an open row and agree with word accesses."""
    await start(dut)
    req = Requester(dut)
    base = address(dut, 4, 2, 64)
    words = [0x01010101 * (i + 1) for i in range(LINE)]
    await req.line(True, base, words)
    check_equal(await req.line(False, base), words)
    hit = req.cycles
    await req.line(False, address(dut, 5, 2, 64))
    miss = req.cycles
    log_info(f"line read hit={hit} miss={miss}")
    check_true(hit < miss, "a line read hit is faster than a miss")
    other = [0x0F0F0F0F + i for i in range(LINE)]
    await req.line(True, base + 4, other)
    check_equal(await req.line(False, base + 4), other)
    for i in range(LINE):
        check_equal(await req.word(False, base + i), words[i])
        check_equal(await req.word(False, base + 4 + i), other[i])
    await req.word(True, base + 1, 0x5A5A5A5A)
    check_equal(
        await req.line(False, base),
        [words[0], 0x5A5A5A5A, words[2], words[3]],
    )


@cocotb.test()
async def test_refresh_closes_rows_mid_sequence(dut: Dut):
    """A refresh in the middle of a run of hits closes the row."""
    base = address(dut, 6, 1, 100)
    await start(dut)
    req = Requester(dut)
    before = int(dut.o_dbg_refreshes.value)
    await req.word(True, base, 0)
    hit_w = hit_r = 0
    slow = 0
    for n in range(HIT_TRAFFIC):
        value = 0x77000000 + n
        await req.word(True, base + n % 16, value)
        hit_w = hit_w or req.cycles
        slow += req.cycles > hit_w
        check_equal(await req.word(False, base + n % 16), value)
        hit_r = hit_r or req.cycles
        slow += req.cycles > hit_r
    refreshes = int(dut.o_dbg_refreshes.value) - before
    log_info(f"refreshes={refreshes} slow accesses={slow}")
    check_true(refreshes >= MIN_REFRESHES, f"refreshes {refreshes}")
    check_true(slow >= refreshes, "each refresh reopens the row")


@cocotb.test()
async def test_refresh_with_idle_bus(dut: Dut):
    """Refreshes keep coming with open rows and no requests."""
    await start(dut)
    req = Requester(dut)
    for bank in range(BANKS):
        await req.word(True, address(dut, 8, bank, 8), 0x3300 + bank)
    before = int(dut.o_dbg_refreshes.value)
    await idle(dut, 3000)
    check_true(int(dut.o_dbg_refreshes.value) > before, "no refresh")
    for bank in range(BANKS):
        got = await req.word(False, address(dut, 8, bank, 8))
        check_equal(got, 0x3300 + bank)


async def random_access(dut: Dut, req: Requester, rng: Prng) -> None:
    """Make one random access in a few rows of every bank."""
    row = rng.randrange(ROWS_IN_RANDOM)
    bank = rng.randrange(BANKS)
    word = address(dut, 200 + row, bank, rng.randrange(8))
    choice = rng.randrange(4)
    if choice == 0:
        await req.word(True, word, rng.getrandbits(32), rng.randrange(16))
    elif choice == 1:
        got = await req.word(False, word)
        check_equal(got, req.memory.get(word, 0), f"word 0x{word:06X}")
    elif choice == 2:  # noqa: PLR2004
        await req.line(True, word, [rng.getrandbits(32) for _ in range(LINE)])
    else:
        base = word & ~3
        want = [req.memory.get(base + i, 0) for i in range(LINE)]
        check_equal(await req.line(False, base), want, f"0x{base:06X}")


@cocotb.test()
async def test_random_traffic(dut: Dut):
    """Mixed traffic over four banks and a few rows matches a copy."""
    await start(dut)
    req = Requester(dut)
    rng = Prng(SEED)
    for _ in range(RANDOM_ACCESSES):
        await random_access(dut, req, rng)
        if rng.randrange(8) == 0:
            await idle(dut, rng.randrange(40))
    for word, value in req.memory.items():
        check_equal(await model_word(dut, word), value, f"0x{word:06X}")
