"""Three RAM chips behind the data and instruction RAM ports of the SoC.

The system joins an SRAM, an emulated block RAM and an SDRAM bridge pair
in contiguous ranges of 4 KiB. Each port follows the data contract of
the
RAM chip: ready is a level until the advance, and the read data only
changes on the advance of a read. Every transaction is checked against a
reference memory, and the read data is checked on every clock.

"""

from dataclasses import dataclass

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import (
    Prng,
    check_equal,
    check_true,
)
from tests.python.unittests.dut import Dut

MASK32 = 0xFFFFFFFF
RANGE = 4096
RANGES = 3
END = RANGES * RANGE
# The data cache reaches the RAM through this alias of the window.
BASE = 0x40000000
# The instruction side only reads the upper half of each range while the
# data side writes the lower half, so both have one expected value.
HALF = RANGE // 2
# Requests of each port in the concurrent test.
REQUESTS = 600
# No wait reaches this: its own access and one of the other port.
LONGEST_WAIT = 120
DATA_INPUTS = (
    "i_ramd_addr",
    "i_ramd_wdata",
    "i_ramd_byteena",
    "i_ramd_rden",
    "i_ramd_wren",
    "i_ramd_line",
    "i_ramd_advance",
    "i_ramd_wdata_x",
)
INSTRUCTION_INPUTS = (
    "i_rami_addr",
    "i_rami_rden",
    "i_rami_line",
    "i_rami_advance",
)


@dataclass
class Access:
    """One request of a port.

    Attributes
    ----------
    offset : int
        Byte offset from the start of the RAM.
    line : bool
        A line of four words.
    write : bool
        A write instead of a read.
    data : int
        Words to write, word 0 in the low bits.
    byteena : int
        Byte enables of a word write; a line writes every byte.
    hold : int
        Clocks between ready and the advance; negative keeps the advance
        high during the whole request, as a cache does.
    """

    offset: int
    line: bool = False
    write: bool = False
    data: int = 0
    byteena: int = 0xF
    hold: int = 0


class Reference:
    """The expected content of the RAM, one word per entry."""

    def __init__(self) -> None:
        """Start with every word at zero."""
        self.words = [0] * (END // 4)

    def read(self, offset: int, count: int) -> list[int]:
        """Return the words from offset; outside every range is zero."""
        if offset >= END:
            return [0] * count
        first = offset // 4
        end = first + count
        return self.words[first:end]

    def write(self, access: Access) -> None:
        """Apply a write; outside every range it is dropped."""
        if access.offset >= END:
            return
        count = 4 if access.line else 1
        enable = 0xF if access.line else access.byteena
        mask = sum(0xFF << (8 * b) for b in range(4) if (enable >> b) & 1)
        for i in range(count):
            index = access.offset // 4 + i
            new = (access.data >> (32 * i)) & MASK32
            self.words[index] = (self.words[index] & ~mask) | (new & mask)


class Port:
    """One RAM port of the SoC, driving requests and checking them."""

    def __init__(self, dut: Dut, name: str, reference: Reference):
        """Bind the port with prefix `name` (ramd or rami)."""
        self.dut = dut
        self.name = name
        self.reference = reference
        self.word: int | None = 0
        self.upper: int | None = 0
        self.longest = 0
        self.done = 0

    def _set(self, signal: str, value: int) -> None:
        getattr(self.dut, f"i_{self.name}_{signal}").value = value

    def _out(self, signal: str) -> int:
        return int(getattr(self.dut, f"o_{self.name}_{signal}").value)

    def check_held(self, where: str) -> None:
        """Check the data of the last read is still on the port."""
        if self.word is not None:
            check_equal(self._out("rdata"), self.word, f"{self.name} {where}")
        if self.upper is not None:
            check_equal(self._out("rdata_x"), self.upper, where)

    def _drive(self, access: Access) -> None:
        self._set("addr", BASE + access.offset)
        self._set("line", int(access.line))
        self._set("advance", int(access.hold < 0))
        if self.name == "rami":
            self._set("rden", 1)
            return
        self._set("rden", int(not access.write))
        self._set("wren", int(access.write))
        self._set("wdata", access.data & MASK32)
        self._set("wdata_x", access.data >> 32)
        # Uma linha é escrita com todos os bytes, como a cache faz.
        self._set("byteena", 0xF if access.line else access.byteena)

    def _release(self) -> None:
        self._set("rden", 0)
        self._set("advance", 0)
        if self.name == "ramd":
            self._set("wren", 0)

    async def _wait_ready(self) -> int:
        for clocks in range(1, 400):
            await RisingEdge(self.dut.i_clk)
            await Timer(1, unit="ns")
            self.check_held("while waiting")
            if self._out("ready") == 1:
                return clocks
        raise AssertionError(f"{self.name}: no ready")

    async def run(self, access: Access) -> int:
        """Run one transaction and return the clocks until ready."""
        self._drive(access)
        await Timer(1, unit="ns")
        check_equal(self._out("ready"), 0, "no ready at the request")
        clocks = await self._wait_ready()
        for _ in range(max(access.hold, 0)):
            await RisingEdge(self.dut.i_clk)
            await Timer(1, unit="ns")
            check_equal(self._out("ready"), 1, "ready is a level")
            self.check_held("while ready")
        self._set("advance", 1)
        await RisingEdge(self.dut.i_clk)
        self._release()
        await Timer(1, unit="ns")
        check_equal(self._out("ready"), 0, "ready drops on advance")
        self._finish(access)
        self.longest = max(self.longest, clocks)
        self.done += 1
        return clocks

    def _finish(self, access: Access) -> None:
        if access.write:
            self.reference.write(access)
            self.check_held("after a write")
            return
        count = 4 if access.line else 1
        words = self.reference.read(access.offset, count)
        self.word = words[0]
        # The words 1 to 3 of a word read are not part of the contract.
        self.upper = None
        if access.line:
            self.upper = sum(w << (32 * i) for i, w in enumerate(words[1:]))
        self.check_held(f"read {access.offset:#x}")


async def start(dut: Dut) -> tuple[Port, Port]:
    """Start the clock, reset, and return the data and fetch ports."""
    cocotb.start_soon(Clock(dut.i_clk, 20, unit="ns").start())
    dut.i_rst.value = 1
    for name in (*DATA_INPUTS, *INSTRUCTION_INPUTS):
        getattr(dut, name).value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await RisingEdge(dut.i_clk)
    await Timer(1, unit="ns")
    reference = Reference()
    data = Port(dut, "ramd", reference)
    fetch = Port(dut, "rami", reference)
    return data, fetch


def pattern(offset: int, count: int = 4) -> int:
    """Return distinct words for an offset, word 0 in the low bits."""
    return sum(
        ((0xA5000000 + offset + 4 * i) & MASK32) << (32 * i)
        for i in range(count)
    )


async def fill(data: Port, offsets: list[int]) -> None:
    """Write one line with its pattern at each offset."""
    for offset in offsets:
        await data.run(
            Access(offset, line=True, write=True, data=pattern(offset))
        )


@cocotb.test()
async def test_write_and_read_every_chip(dut: Dut):
    """Write each chip and read it back from both ports."""
    data, fetch = await start(dut)
    for chip in range(RANGES):
        base = chip * RANGE
        await fill(data, [base, base + 64])
        await data.run(Access(base + 128, write=True, data=0x12345678 + chip))
        for offset in (base, base + 64):
            await data.run(Access(offset, line=True))
            await fetch.run(Access(offset, line=True))
        for offset in (base + 4, base + 128):
            await data.run(Access(offset, hold=2))
            await fetch.run(Access(offset, hold=-1))


@cocotb.test()
async def test_every_byte_enable(dut: Dut):
    """Each byte enable pattern changes only its bytes."""
    data, _ = await start(dut)
    for chip in range(RANGES):
        offset = chip * RANGE + 32
        for byteena in range(16):
            await data.run(Access(offset, write=True, data=0xFFFFFFFF))
            await data.run(
                Access(offset, write=True, data=0x11223344, byteena=byteena)
            )
            await data.run(Access(offset))


@cocotb.test()
async def test_boundaries(dut: Dut):
    """The two lines around each boundary are distinct."""
    data, fetch = await start(dut)
    edges = [RANGE * i for i in range(1, RANGES)]
    offsets = [0, END - 16]
    for edge in edges:
        offsets += [edge - 16, edge]
    await fill(data, offsets)
    for offset in offsets:
        await data.run(Access(offset, line=True))
        await fetch.run(Access(offset, line=True, hold=-1))
    for edge in edges:
        await data.run(Access(edge - 4, write=True, data=0x0BADF00D))
        await data.run(Access(edge, write=True, data=0xCAFED00D))
        await data.run(Access(edge - 4))
        await data.run(Access(edge))
        await fetch.run(Access(edge - 4))


@cocotb.test()
async def test_outside_every_range(dut: Dut):
    """Outside every range, reads are zero and writes are dropped."""
    data, fetch = await start(dut)
    await fill(data, [0, END - 16])
    for offset in (END, END + RANGE, 0x03FFFFF0):
        await data.run(Access(0, line=True))
        clocks = await data.run(Access(offset, write=True, data=0xDEADBEEF))
        check_equal(clocks, 1, "a dropped write takes one clock")
        check_equal(await data.run(Access(offset, line=True)), 1)
        check_equal(await fetch.run(Access(offset, line=True)), 1)
    for offset in (0, END - 16):
        await data.run(Access(offset, line=True))


@cocotb.test()
async def test_each_chip_keeps_its_latency(dut: Dut):
    """The three chips answer after different numbers of clocks."""
    data, _ = await start(dut)
    await fill(data, [chip * RANGE for chip in range(RANGES)])
    clocks = [
        await data.run(Access(chip * RANGE, line=True))
        for chip in range(RANGES)
    ]
    check_equal(len(set(clocks)), RANGES, f"latencies {clocks}")


@cocotb.test()
async def test_each_port_keeps_its_data(dut: Dut):
    """The reads of one port never change what the other port sees."""
    data, fetch = await start(dut)
    for chip in range(RANGES):
        base = chip * RANGE
        await fill(data, [base, base + HALF, base + HALF + 16])
        await data.run(Access(base, line=True))
        for offset in (base + HALF, base + HALF + 16):
            await fetch.run(Access(offset, line=True))
            data.check_held("after a fetch of the same chip")
        await data.run(Access(base + HALF + 8))
        fetch.check_held("after a load of the same chip")


@cocotb.test()
async def test_a_fetch_sees_the_store(dut: Dut):
    """A fetch started after a store reads the new word."""
    data, fetch = await start(dut)
    for chip in range(RANGES):
        offset = chip * RANGE + 256
        for value in (0x01010101, 0x80000001):
            await data.run(Access(offset, write=True, data=value))
            await fetch.run(Access(offset))


async def data_traffic(data: Port, rng: Prng, count: int) -> None:
    """Random loads and stores in the lower half of every range."""
    for _ in range(count):
        chip = rng.randrange(RANGES + 1)
        line = rng.randrange(3) == 0
        step = 16 if line else 4
        offset = chip * RANGE + step * rng.randrange(64 // step)
        words = sum(rng.getrandbits(32) << (32 * i) for i in range(4))
        await data.run(
            Access(
                offset,
                line=line,
                write=rng.randrange(2) == 0,
                data=words,
                byteena=rng.randrange(16),
                hold=rng.randrange(4) - 1,
            )
        )
        for _ in range(rng.randrange(3)):
            await RisingEdge(data.dut.i_clk)
        await Timer(1, unit="ns")
        data.check_held("idle")


async def fetch_traffic(fetch: Port, rng: Prng, count: int) -> None:
    """Random fetches in the upper half of every range."""
    for _ in range(count):
        chip = rng.randrange(RANGES)
        line = rng.randrange(2) == 0
        step = 16 if line else 4
        offset = chip * RANGE + HALF + step * rng.randrange(64 // step)
        await fetch.run(Access(offset, line=line, hold=rng.randrange(4) - 1))
        for _ in range(rng.randrange(2)):
            await RisingEdge(fetch.dut.i_clk)
        await Timer(1, unit="ns")
        fetch.check_held("idle")


@cocotb.test()
async def test_data_and_instruction_together(dut: Dut):
    """Both ports run at once, on the same and on other chips."""
    data, fetch = await start(dut)
    for chip in range(RANGES):
        base = chip * RANGE
        await fill(data, [base + 16 * i for i in range(4)])
        await fill(data, [base + HALF + 16 * i for i in range(4)])
    tasks = [
        cocotb.start_soon(data_traffic(data, Prng(0x1234), REQUESTS)),
        cocotb.start_soon(fetch_traffic(fetch, Prng(0x9876), REQUESTS)),
    ]
    for task in tasks:
        await task
    check_true(fetch.done >= REQUESTS, "the fetches finished")
    check_true(data.longest < LONGEST_WAIT, f"data {data.longest}")
    check_true(fetch.longest < LONGEST_WAIT, f"fetch {fetch.longest}")
