"""Testa a icache com size_bits igual a 4096.

A cache de instruções de 4 kbit das plataformas de simulação: 32 linhas
de 16 bytes, então dois endereços a 512 bytes de distância dividem uma
linha.

"""

import cocotb

from tests.python.unittests.cache.instruction_cache import (
    BASE,
    FLASH,
    fetch,
    start,
    word,
)
from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut

LINES = 32
LINE_BYTES = 16
CAPACITY = LINES * LINE_BYTES  # 512 bytes, o passo de um conflito


async def sweep(dut: Dut, base: int, count: int):
    """Busca count linhas consecutivas, uma palavra de cada."""
    for k in range(count):
        addr = base + LINE_BYTES * k
        data, _ = await fetch(dut, addr)
        check_equal(data, word(addr), f"{addr:#x}")


@cocotb.test()
async def test_the_whole_capacity_stays_resident(dut: Dut):
    """Verifica que 32 linhas cabem e a 2a passada não pede nada."""
    mem = await start(dut)
    await sweep(dut, BASE, LINES)
    check_equal(len(mem.requests), LINES)
    await sweep(dut, BASE, LINES)
    check_equal(len(mem.requests), LINES, "the second pass is all hits")


@cocotb.test()
async def test_the_next_line_evicts_the_first(dut: Dut):
    """Verifica que uma 33a linha toma o lugar da primeira."""
    mem = await start(dut)
    await sweep(dut, BASE, LINES + 1)
    check_equal(len(mem.requests), LINES + 1)
    data, _ = await fetch(dut, BASE)
    check_equal(data, word(BASE))
    check_equal(mem.requests[-1], BASE, "line 0 was evicted by line 32")


@cocotb.test()
async def test_conflict_at_the_capacity_stride(dut: Dut):
    """Verifica que dois endereços a 512 bytes dividem uma linha."""
    mem = await start(dut)
    a, b = BASE + 0x040, BASE + 0x040 + CAPACITY
    for addr in (a, b, a):
        data, _ = await fetch(dut, addr)
        check_equal(data, word(addr))
    check_equal(mem.requests, [a & ~0xF, b & ~0xF, a & ~0xF])


@cocotb.test()
async def test_no_conflict_below_the_capacity_stride(dut: Dut):
    """Verifica que dois endereços a 256 bytes mantêm as duas linhas."""
    mem = await start(dut)
    a, b = BASE + 0x040, BASE + 0x040 + CAPACITY // 2
    for addr in (a, b, a, b):
        data, _ = await fetch(dut, addr)
        check_equal(data, word(addr))
    check_equal(mem.requests, [a & ~0xF, b & ~0xF])


@cocotb.test()
async def test_the_flash_and_the_ram_are_told_apart(dut: Dut):
    """Verifica que o mesmo índice nas duas regiões é um conflito."""
    mem = await start(dut)
    s, f = BASE + 0x1230, FLASH + 0x1230
    for addr in (s, f, s):
        data, _ = await fetch(dut, addr)
        check_equal(data, word(addr))
    check_equal(len(mem.requests), 3)
