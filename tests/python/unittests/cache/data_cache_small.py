"""Testa a dcache com size_bits igual a 4096.

A cache de dados de 4 kbit das plataformas de simulação, write-through:
32 linhas de 16 bytes, então dois endereços a 512 bytes de distância
dividem uma linha.

"""

import cocotb

from tests.python.unittests.cache.data_cache_flash import (
    HIT_CLOCKS,
    SDRAM,
    access,
    start,
    word,
)
from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

LINES = 32
LINE_BYTES = 16
CAPACITY = LINES * LINE_BYTES  # 512 bytes, o passo de um conflito


@cocotb.test()
async def test_the_whole_capacity_stays_resident(dut: Dut):
    """Verifica que 32 linhas cabem e a segunda passada acerta."""
    mem = await start(dut)
    for k in range(LINES):
        a = SDRAM + LINE_BYTES * k
        v, _ = await access(dut, a)
        check_equal(v, word(a), f"{a:#x}")
    check_equal(len(mem.reads), LINES)
    for k in range(LINES):
        a = SDRAM + LINE_BYTES * k
        v, hit = await access(dut, a)
        check_equal(v, word(a), f"{a:#x}")
        check_true(hit <= HIT_CLOCKS, f"line {k} missed on the second pass")
    check_equal(len(mem.reads), LINES, "the second pass is all hits")


@cocotb.test()
async def test_conflict_at_the_capacity_stride(dut: Dut):
    """Verifica que dois endereços a 512 bytes dividem uma linha."""
    mem = await start(dut)
    a, b = SDRAM + 0x040, SDRAM + 0x040 + CAPACITY
    for addr in (a, b, a):
        v, _ = await access(dut, addr)
        check_equal(v, word(addr))
    check_equal([r for r, _ in mem.reads], [a & ~0xF, b & ~0xF, a & ~0xF])


@cocotb.test()
async def test_no_conflict_below_the_capacity_stride(dut: Dut):
    """Verifica que dois endereços a 256 bytes mantêm as duas linhas."""
    mem = await start(dut)
    a, b = SDRAM + 0x040, SDRAM + 0x040 + CAPACITY // 2
    for addr in (a, b, a, b):
        v, _ = await access(dut, addr)
        check_equal(v, word(addr))
    check_equal([r for r, _ in mem.reads], [a & ~0xF, b & ~0xF])
