"""Testa a dcache com a região FLASH.

Os loads são guardados na cache, e os stores na FLASH nunca a alteram.

"""

from dataclasses import dataclass, field

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

HIT_CLOCKS = 3  # Ciclos de um acerto da cache, no máximo
STORED = 0xCAFE0001  # Palavra que o teste grava

FLASH = 0x20000000
SDRAM = 0x40000000
LAT = 4


def word(addr: int, version: int = 0):
    """Devolve a palavra que os modelos guardam em um endereço."""
    return ((addr * 2654435761) ^ (0x77770000 + version)) & 0xFFFFFFFF


@dataclass(eq=False)
class Memory:
    """Modela o lado da memória.

    Responde às leituras de linha após uma latência, registra cada
    pedido e se liga ao DUT.
    """

    dut: Dut
    version: int = field(init=False, default=0)
    reads: list[tuple[int, int]] = field(
        init=False, default_factory=list[tuple[int, int]]
    )
    writes: list[tuple[int, int]] = field(
        init=False, default_factory=list[tuple[int, int]]
    )

    async def _answer_read(self):
        """Responde a uma leitura de linha após a latência."""
        dut = self.dut
        addr = int(dut.o_d_addr.value)
        self.reads.append((addr, int(dut.o_d_line.value)))
        for _ in range(LAT):
            await RisingEdge(dut.i_clk)
        w = [word(addr + 4 * i, self.version) for i in range(4)]
        # Como na ponte da SDRAM, o dado muda uma borda depois do
        # ready, e não junto com ele.
        dut.i_d_ready.value = 1
        await RisingEdge(dut.i_clk)
        dut.i_d_ready.value = 0
        dut.i_d_rdata.value = w[0]
        dut.i_d_rdata_x.value = w[1] | (w[2] << 32) | (w[3] << 64)

    async def _answer_write(self):
        """Responde a uma escrita após a latência."""
        dut = self.dut
        self.writes.append((int(dut.o_d_addr.value), int(dut.o_d_wdata.value)))
        for _ in range(LAT):
            await RisingEdge(dut.i_clk)
        dut.i_d_ready.value = 1
        await RisingEdge(dut.i_clk)
        dut.i_d_ready.value = 0

    async def run(self):
        """Dirige o lado escravo da porta, ciclo a ciclo."""
        dut = self.dut
        dut.i_d_ready.value = 0
        while True:
            await RisingEdge(dut.i_clk)
            if int(dut.o_d_rden.value) == 1:
                await self._answer_read()
            elif int(dut.o_d_wren.value) == 1:
                await self._answer_write()


async def start(dut: Dut):
    """Inicia o clock e reinicia o DUT."""
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    dut.i_rst.value = 1
    for n in (
        "i_rden",
        "i_wren",
        "i_mem_advance",
        "i_flush",
        "i_invalidate",
        "i_inval_region",
        "i_d_ready",
    ):
        getattr(dut, n).value = 0
    dut.i_addr.value = FLASH
    dut.i_wdata.value = 0
    dut.i_byteena.value = 0xF
    dut.i_d_rdata.value = 0
    dut.i_d_rdata_x.value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    mem = Memory(dut)
    cocotb.start_soon(mem.run())
    return mem


async def access(
    dut: Dut, addr: int, wr: int | None = None, timeout: int = 300
):
    """Faz um acesso do núcleo.

    Devolve (valor lido ou None, ciclos até o ready).

    """
    dut.i_addr.value = addr
    if wr is None:
        dut.i_rden.value = 1
    else:
        dut.i_wren.value = 1
        dut.i_wdata.value = wr
    for n in range(timeout):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        if int(dut.o_ready.value) == 1:
            dut.i_mem_advance.value = 1
            await RisingEdge(dut.i_clk)
            await Timer(1, unit="ns")
            dut.i_rden.value = 0
            dut.i_wren.value = 0
            dut.i_mem_advance.value = 0
            return (int(dut.o_rdata.value) if wr is None else None), n
    raise AssertionError(f"no ready for {addr:#x}")


@cocotb.test()
async def test_a_flash_load_is_cached(dut: Dut):
    """Verifica que um load da flash fica na cache."""
    mem = await start(dut)
    a = FLASH + 0x1230
    v, miss = await access(dut, a)
    check_true(v == word(a) and miss > LAT)
    check_equal(mem.reads, [(a & ~0xF, 1)])
    v, hit = await access(dut, a + 4)
    check_true(v == word(a + 4) and hit <= HIT_CLOCKS)
    check_equal(len(mem.reads), 1)


@cocotb.test()
async def test_a_store_that_hits_the_flash_line_does_not_change_it(dut: Dut):
    """Verifica que um store que acerta a linha da flash não a muda."""
    mem = await start(dut)
    a = FLASH + 0x2000
    await access(dut, a)  # A linha entrou
    await access(dut, a, wr=0xDEADBEEF)  # O chip ignora, então a cache também
    v, hit = await access(dut, a)
    check_equal(
        v, word(a), f"the cache shows {v:#x}, the chip has {word(a):#x}"
    )
    check_true(hit <= HIT_CLOCKS)
    # O store foi repassado, com a base da FLASH, para o roteador de
    # regiões absorver.
    check_equal(mem.writes, [(a, 0xDEADBEEF)])


@cocotb.test()
async def test_a_store_that_misses_the_flash_does_not_bring_the_line(dut: Dut):
    """Verifica que um store que erra a flash não traz a linha."""
    mem = await start(dut)
    a = FLASH + 0x3000
    await access(dut, a, wr=0x1234)
    check_true(mem.writes == [(a, 0x1234)] and mem.reads == [])
    v, waited = await access(dut, a)
    check_true(v == word(a) and waited > LAT)


@cocotb.test()
async def test_regions_do_not_alias(dut: Dut):
    """Verifica que as regiões não se sobrepõem."""
    mem = await start(dut)
    f, s = FLASH + 0x1230, SDRAM + 0x1230
    for a in (f, s):
        v, waited = await access(dut, a)
        check_true(v == word(a) and waited > LAT)
    check_equal([x >> 28 for x, _ in mem.reads], [0x2, 0x4])
    v, waited = await access(dut, f)  # A linha da SDRAM tomou o lugar
    check_true(v == word(f) and waited > LAT)


@cocotb.test()
async def test_a_sdram_store_still_updates_the_line(dut: Dut):
    """Verifica que um store na sdram ainda atualiza a linha."""
    mem = await start(dut)
    a = SDRAM + 0x500
    await access(dut, a)
    await access(dut, a, wr=0xCAFE0001)
    v, hit = await access(dut, a)
    check_true(v == STORED and hit <= HIT_CLOCKS)
    check_equal(mem.writes, [(a, 0xCAFE0001)])


@cocotb.test()
async def test_a_bypassed_load_goes_to_memory_every_time(dut: Dut):
    """Verifica que um load com bypass vai à memória sempre."""
    mem = await start(dut)
    a = SDRAM + 0x3FFF008
    dut.i_bypass.value = 1
    for _ in range(2):
        v, _ = await access(dut, a)
        check_equal(v, word(a))
    # Uma palavra lida por acesso, nunca uma linha, e nada ficou.
    check_equal(mem.reads, [(a, 0), (a, 0)])
    dut.i_bypass.value = 0
    v, waited = await access(dut, a)
    check_true(
        v == word(a) and waited > LAT,
        "the bypassed loads must not have filled the line",
    )


@cocotb.test()
async def test_a_bypassed_store_does_not_update_the_line(dut: Dut):
    """Verifica que um store com bypass não atualiza a linha."""
    mem = await start(dut)
    a = SDRAM + 0x600
    await access(dut, a)  # A linha entrou
    dut.i_bypass.value = 1
    await access(
        dut, a, wr=0x0BADF00D
    )  # O host é dono desta palavra, que só é repassada
    dut.i_bypass.value = 0
    v, hit = await access(dut, a)
    check_true(v == word(a) and hit <= HIT_CLOCKS)
    check_equal(mem.writes, [(a, 0x0BADF00D)])


async def count_misses(dut: Dut, cycles: int):
    """Conta os pulsos de erro vistos em um número de ciclos."""
    seen = 0
    for _ in range(cycles):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        seen += int(dut.o_miss.value)
    return seen


@cocotb.test()
async def test_one_miss_pulse_per_filled_line(dut: Dut):
    """Verifica que há um pulso de erro por linha preenchida."""
    await start(dut)
    monitor = cocotb.start_soon(count_misses(dut, 600))
    await access(dut, FLASH + 0x100)
    await access(dut, FLASH + 0x104)  # Mesma linha
    await access(dut, SDRAM + 0x100)
    await access(dut, SDRAM + 0x100, wr=7)  # Um store, sem preenchimento
    check_equal(await monitor, 2)
