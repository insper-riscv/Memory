"""Testa a invalidação da dcache por região.

Um apagamento ou uma programação da FLASH atrás da cache, como o
controlador da FLASH informa, descarta as linhas limpas da região e
nunca uma linha suja. Aqui a cache está no modo write-back.

"""

import cocotb
from cocotb.triggers import RisingEdge

from tests.python.unittests.cache.data_cache_flash import (
    FLASH,
    HIT_CLOCKS,
    LAT,
    SDRAM,
    access,
    start,
    word,
)
from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.clocking import wait_clocks
from tests.python.unittests.dut import Dut

SETTLE = 6  # Ciclos após o pulso até as linhas sumirem
INDEX_SPAN = 0x1000  # Bytes de distância que mapeiam na mesma linha


async def pulse_region(dut: Dut, first: int, last: int):
    """Levanta a invalidação da região por um ciclo e espera."""
    dut.i_inval_first.value = first
    dut.i_inval_last.value = last
    dut.i_inval_region.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_inval_region.value = 0
    await wait_clocks(dut, SETTLE)


@cocotb.test()
async def test_the_region_drops_its_line_and_keeps_the_others(dut: Dut):
    """Verifica que a região descarta sua linha e mantém as outras."""
    mem = await start(dut)
    inside, outside = FLASH + 0x1230, FLASH + 0x2450
    for a in (inside, outside):
        await access(dut, a)
    mem.version = 1
    await pulse_region(dut, inside & ~0xFF, (inside | 0xFF))
    check_equal((await access(dut, outside))[0], word(outside, 0))
    value, waited = await access(dut, inside)
    check_equal(value, word(inside, 1))
    check_true(waited > LAT, "the dropped line has to come again")
    check_equal(len(mem.reads), 3)


@cocotb.test()
async def test_a_region_of_many_lines_wraps_the_index(dut: Dut):
    """Verifica uma região que cruza a última linha do índice."""
    mem = await start(dut)
    lines = [FLASH + 0xFF0, FLASH + 0x1000, FLASH + 0x1010]
    near = [FLASH + 0xFE0, FLASH + 0x1020]
    for a in lines + near:
        await access(dut, a)
    mem.version = 1
    await pulse_region(dut, lines[0], lines[2] + 15)
    for a in near:
        check_equal((await access(dut, a))[0], word(a, 0))
    for a in lines:
        check_equal((await access(dut, a))[0], word(a, 1))


@cocotb.test()
async def test_a_dirty_line_survives_the_region(dut: Dut):
    """Verifica que uma linha suja do mesmo índice não é descartada."""
    mem = await start(dut)
    s = SDRAM + 0x540
    await access(dut, s, wr=0xCAFE0002)
    reads = len(mem.reads)
    mem.version = 1
    # A região é uma linha da flash com o índice da linha suja.
    await pulse_region(dut, FLASH + 0x540, FLASH + 0x54F)
    value, hit = await access(dut, s)
    check_equal(value, 0xCAFE0002)
    check_true(hit <= HIT_CLOCKS, hit)
    check_equal(len(mem.reads), reads)
    check_equal(mem.writes, [])


@cocotb.test()
async def test_a_region_as_big_as_the_cache_drops_every_clean_line(
    dut: Dut,
):
    """Verifica que 4 KB de região descartam toda linha limpa."""
    mem = await start(dut)
    addrs = [FLASH + 0x100, SDRAM + 0x6F0, FLASH + 0xA08]
    for a in addrs:
        await access(dut, a)
    mem.version = 1
    await pulse_region(dut, FLASH + 0x10000, FLASH + 0x10FFF)
    for a in addrs:
        value, waited = await access(dut, a)
        check_equal(value, word(a, 1))
        check_true(waited > LAT, hex(a))


@cocotb.test()
async def test_a_backwards_region_does_nothing(dut: Dut):
    """Verifica que um último abaixo do primeiro é ignorado."""
    mem = await start(dut)
    a = FLASH + 0x700
    await access(dut, a)
    mem.version = 1
    await pulse_region(dut, a + 0x100, a)
    value, hit = await access(dut, a)
    check_equal(value, word(a, 0))
    check_true(hit <= HIT_CLOCKS, hit)


@cocotb.test()
async def test_a_fill_under_way_inside_the_region_is_not_validated(
    dut: Dut,
):
    """Verifica que um preenchimento com dado antigo não vira válido."""
    mem = await start(dut)
    a = FLASH + 0x300
    task = cocotb.start_soon(access(dut, a))
    while not mem.reads:
        await RisingEdge(dut.i_clk)
    # A memória respondeu com o dado antigo e o preenchimento termina.
    for _ in range(LAT + 1):
        await RisingEdge(dut.i_clk)
    mem.version = 1
    await pulse_region(dut, a, a + 15)
    # O acesso que pediu a linha recebe o dado novo, porque a linha
    # preenchida com o dado antigo não é validada.
    first, _ = await task
    check_equal(first, word(a, 1))
    check_equal(len(mem.reads), 2)
