"""ram_dbg_port: the core and the host in front of a one-port RAM chip.

The test drives the core and the toggle of the debug master and plays
the chip: a model of the RAM contract that answers after a few clocks
and changes its single read register on the advance of a read.

"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut

INPUTS = (
    "i_cpu_rst",
    "i_addr",
    "i_rden",
    "i_wren",
    "i_wdata",
    "i_byteena",
    "i_line",
    "i_wdata_x",
    "i_advance",
    "i_dbg_req_tog",
    "i_dbg_we",
    "i_dbg_addr",
    "i_dbg_wdata",
    "i_dbg_be",
    "i_ready",
    "i_rdata",
    "i_rdata_x",
)
DELAY = 3
LIMIT = 100


class Chip:
    """A RAM chip of 32-bit words that answers after DELAY clocks."""

    def __init__(self, dut: Dut) -> None:
        """Start with an empty store."""
        self.dut = dut
        self.words: dict[int, int] = {}
        self.waited = 0
        self.ready = False

    def _complete(self) -> None:
        """Consume the access on the advance of the port."""
        address = int(self.dut.o_addr.value) // 4
        if int(self.dut.o_wren.value):
            old = self.words.get(address, 0)
            new = int(self.dut.o_wdata.value)
            enable = int(self.dut.o_byteena.value)
            mask = sum(0xFF << (8 * b) for b in range(4) if enable >> b & 1)
            self.words[address] = (old & ~mask) | (new & mask)
        else:
            self.dut.i_rdata.value = self.words.get(address, 0)

    async def run(self) -> None:
        """Serve the requests forever, driving on the falling edge."""
        while True:
            await FallingEdge(self.dut.i_clk)
            asked = int(self.dut.o_rden.value) or int(self.dut.o_wren.value)
            self.waited = self.waited + 1 if asked else 0
            self.ready = bool(asked) and self.waited > DELAY
            self.dut.i_ready.value = int(self.ready)
            await RisingEdge(self.dut.i_clk)
            if self.ready and int(self.dut.o_advance.value):
                self._complete()
                self.waited = 0


async def start(dut: Dut) -> Chip:
    """Start the clock and the chip and reset the port."""
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    dut.i_rst.value = 1
    for name in INPUTS:
        getattr(dut, name).value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    chip = Chip(dut)
    cocotb.start_soon(chip.run())
    await FallingEdge(dut.i_clk)
    return chip


async def core(dut: Dut, address: int, data: int | None = None) -> int:
    """Run one access of the core and return what it reads after it."""
    await FallingEdge(dut.i_clk)
    dut.i_addr.value = address
    dut.i_byteena.value = 0xF
    if data is None:
        dut.i_rden.value = 1
    else:
        dut.i_wren.value = 1
        dut.i_wdata.value = data
    for _ in range(LIMIT):
        await FallingEdge(dut.i_clk)
        if int(dut.o_ready.value):
            break
    check_equal(int(dut.o_ready.value), 1, "the core is answered")
    dut.i_advance.value = 1
    await RisingEdge(dut.i_clk)
    await FallingEdge(dut.i_clk)
    for name in ("i_advance", "i_rden", "i_wren"):
        getattr(dut, name).value = 0
    return int(dut.o_rdata.value)


async def host(dut: Dut, word: int, data: int | None = None) -> int:
    """Run one access of the debug master and return the read word."""
    await FallingEdge(dut.i_clk)
    dut.i_dbg_addr.value = word
    dut.i_dbg_we.value = int(data is not None)
    dut.i_dbg_wdata.value = data or 0
    dut.i_dbg_be.value = 0xF
    asked = 1 - int(dut.i_dbg_req_tog.value)
    dut.i_dbg_req_tog.value = asked
    for _ in range(LIMIT):
        await FallingEdge(dut.i_clk)
        if int(dut.o_dbg_ack_tog.value) == asked:
            return int(dut.o_dbg_rdata.value)
    raise AssertionError("the host was not answered")


@cocotb.test()
async def test_the_host_and_the_core_share_the_words(dut: Dut) -> None:
    """What one writes, the other reads."""
    await start(dut)
    await host(dut, 4, 0x11111111)
    check_equal(await core(dut, 16), 0x11111111, "core reads the host")
    await core(dut, 20, 0x22222222)
    check_equal(await host(dut, 5), 0x22222222, "host reads the core")


@cocotb.test()
async def test_the_host_does_not_change_the_data_of_the_core(
    dut: Dut,
) -> None:
    """The read register of the core is its own."""
    await start(dut)
    await host(dut, 1, 0xAAAA5555)
    await host(dut, 2, 0x12345678)
    check_equal(await core(dut, 4), 0xAAAA5555, "first read")
    check_equal(await host(dut, 2), 0x12345678, "host read")
    check_equal(int(dut.o_rdata.value), 0xAAAA5555, "core keeps its data")


@cocotb.test()
async def test_both_are_served_when_they_ask_together(dut: Dut) -> None:
    """Neither side starves the other."""
    await start(dut)
    for word in range(8):
        await host(dut, 32 + word, word + 100)

    async def hammer() -> None:
        for word in range(8):
            check_equal(await host(dut, 32 + word), word + 100, "host")

    other = cocotb.start_soon(hammer())
    for index in range(8):
        await core(dut, 4 * index, index + 200)
        check_equal(await core(dut, 4 * index), index + 200, "core")
    await other


@cocotb.test()
async def test_the_host_works_with_the_core_in_reset(dut: Dut) -> None:
    """The load of a program does not need the core."""
    await start(dut)
    dut.i_cpu_rst.value = 1
    dut.i_rden.value = 1
    await host(dut, 7, 0xCAFEBABE)
    check_equal(await host(dut, 7), 0xCAFEBABE, "read back")
    check_equal(int(dut.o_ready.value), 0, "the core gets no answer")


@cocotb.test()
async def test_a_reset_in_the_middle_frees_the_chip(dut: Dut) -> None:
    """An access the core abandons ends by itself."""
    chip = await start(dut)
    await host(dut, 3, 0x0BADF00D)
    for wait in range(1, DELAY + 3):
        await FallingEdge(dut.i_clk)
        dut.i_addr.value = 12
        dut.i_rden.value = 1
        for _ in range(wait):
            await FallingEdge(dut.i_clk)
        dut.i_cpu_rst.value = 1
        dut.i_rden.value = 0
        check_equal(await host(dut, 3), 0x0BADF00D, f"host after {wait}")
        dut.i_cpu_rst.value = 0
        check_equal(await core(dut, 12), 0x0BADF00D, f"core after {wait}")
    check_equal(chip.words[3], 0x0BADF00D, "the word is intact")
