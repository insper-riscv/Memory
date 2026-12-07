"""Testa a cache de dados write-through, atrás do AXI4-Lite.

Usa as pontes e a SDRAM.

Todo store chega ao chip antes de terminar, sem flush, e um store que
erra não traz a linha para a cache. Os testes comparam o que o núcleo
lê com uma cópia da memória em Python, e o chip com a mesma cópia após
cada grupo de acessos.

"""

import cocotb

from tests.python.unittests.cache.data_cache import (
    SAME_INDEX,
    Mirror,
    begin,
)
from tests.python.unittests.checks import Prng, check_equal, check_true
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.sdram_helpers import model_word

HIT_CLOCKS = 3  # Ciclos de um acerto da cache, no máximo
HALF = 0.5  # Probabilidade das escolhas aleatórias
FLUSH_EVERY = 25  # Acessos entre duas conferências do chip


@cocotb.test()
async def test_a_store_reaches_the_chip_at_once(dut: Dut):
    """Verifica que um store chega ao chip de imediato."""
    await begin(dut)
    m = Mirror(dut)
    await m.write(0x123456, 0xCAFEBABE)
    check_equal(
        await model_word(dut, 0x123456),
        0xCAFEBABE,
        "the store stayed in the cache",
    )
    await m.write(0x123456, 0x11, 0x1)
    check_equal(await model_word(dut, 0x123456), 0xCAFEBA11)
    await m.check_chip()


@cocotb.test()
async def test_a_store_that_misses_does_not_bring_the_line_in(dut: Dut):
    """Verifica que um store que erra não traz a linha para a cache."""
    await begin(dut)
    m = Mirror(dut)
    await m.write(0x000100, 0xAA)
    hit_read = await m.read(0x000100)  # Primeira leitura, e a linha não entrou
    again = await m.read(0x000100)
    check_true(
        hit_read > 4 * again,
        f"the read after a missing store was a hit "
        f"({hit_read} against {again} clocks)",
    )


@cocotb.test()
async def test_a_store_that_hits_updates_the_line_and_the_chip(dut: Dut):
    """Verifica que um store que acerta atualiza a linha e o chip."""
    await begin(dut)
    m = Mirror(dut)
    await m.read(0x000200)  # A linha entrou
    await m.write(0x000201, 0xBEEF)  # Mesma linha
    check_equal(await model_word(dut, 0x000201), 0xBEEF)
    cycles = await m.read(0x000201)
    check_true(
        cycles <= HIT_CLOCKS,
        f"the updated word is a hit, it took {cycles} clocks",
    )
    await m.check_chip()


@cocotb.test()
async def test_random_traffic_keeps_the_chip_current(dut: Dut):
    """Verifica que o tráfego aleatório mantém o chip atualizado."""
    await begin(dut)
    m = Mirror(dut)
    rng = Prng(11)
    base = [
        0x000010,
        0x000011,
        0x000012,
        0x000013,
        0x0003FF,
        0x000400,
        0x000FFF,
    ]
    words: list[int] = []
    for b in base:
        words += [b, b + SAME_INDEX, b + 3 * SAME_INDEX]
    for i in range(300):
        w = rng.choice(words)
        if rng.random() < HALF:
            await m.write(
                w,
                rng.getrandbits(32),
                rng.choice([0xF, 0xF, 0x3, 0xC, 0x1, 0x8, 0x5]),
            )
        else:
            await m.read(w, hold=rng.choice([0, 0, 2]))
        if i % FLUSH_EVERY == FLUSH_EVERY - 1:
            await m.check_chip()  # Sem flush, pois o chip já está atualizado
    await m.check_chip()
