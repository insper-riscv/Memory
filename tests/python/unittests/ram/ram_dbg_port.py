"""O ram_dbg_port, com o core e o host diante de um chip de RAM.

O chip tem uma só porta. O teste dirige o core e o toggle do master de
debug e faz o papel do chip, um modelo do contrato da RAM que responde
após alguns clocks e muda seu único registrador de leitura no advance de
uma leitura.
"""

from dataclasses import dataclass, field

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge

from tests.python.unittests.checks import check_equal
from tests.python.unittests.clocking import wait_clocks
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


@dataclass(eq=False)
class Chip:
    """Chip de RAM de 32 bits que responde após DELAY clocks.

    Começa com um armazenamento vazio.
    """

    dut: Dut
    words: dict[int, int] = field(init=False, default_factory=dict[int, int])
    waited: int = field(init=False, default=0)
    ready: bool = field(init=False, default=False)

    def _complete(self) -> None:
        """Consome o acesso no advance da porta."""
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
        """Atende as requisições, dirigindo na borda de descida."""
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
    """Inicia o clock e o chip e reinicia a porta."""
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    dut.i_rst.value = 1
    for name in INPUTS:
        getattr(dut, name).value = 0
    await wait_clocks(dut, 3)
    dut.i_rst.value = 0
    chip = Chip(dut)
    cocotb.start_soon(chip.run())
    await FallingEdge(dut.i_clk)
    return chip


async def core(dut: Dut, address: int, data: int | None = None) -> int:
    """Executa um acesso do core e devolve o que ele lê depois."""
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
    """Executa um acesso do master de debug e devolve a palavra lida."""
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
    """Verifica que o que um lado escreve o outro lê."""
    await start(dut)
    await host(dut, 4, 0x11111111)
    check_equal(await core(dut, 16), 0x11111111, "core reads the host")
    await core(dut, 20, 0x22222222)
    check_equal(await host(dut, 5), 0x22222222, "host reads the core")


@cocotb.test()
async def test_the_host_does_not_change_the_data_of_the_core(
    dut: Dut,
) -> None:
    """Verifica que o registrador de leitura do core é só dele."""
    await start(dut)
    await host(dut, 1, 0xAAAA5555)
    await host(dut, 2, 0x12345678)
    check_equal(await core(dut, 4), 0xAAAA5555, "first read")
    check_equal(await host(dut, 2), 0x12345678, "host read")
    check_equal(int(dut.o_rdata.value), 0xAAAA5555, "core keeps its data")


@cocotb.test()
async def test_both_are_served_when_they_ask_together(dut: Dut) -> None:
    """Verifica que nenhum lado deixa o outro em starvation."""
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
    """Verifica que a carga de um programa não precisa do core."""
    await start(dut)
    dut.i_cpu_rst.value = 1
    dut.i_rden.value = 1
    await host(dut, 7, 0xCAFEBABE)
    check_equal(await host(dut, 7), 0xCAFEBABE, "read back")
    check_equal(int(dut.o_ready.value), 0, "the core gets no answer")


@cocotb.test()
async def test_a_reset_in_the_middle_frees_the_chip(dut: Dut) -> None:
    """Verifica que um acesso que o core abandona termina sozinho."""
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
