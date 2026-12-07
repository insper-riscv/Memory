"""Testa a cache de dados write-through com buffer de quatro palavras.

Um store termina sem esperar o chip, os stores chegam ao chip na ordem
do programa, e uma leitura nunca ultrapassa um store. Os testes
comparam o que o núcleo lê com uma cópia da memória em Python, e o chip
com a mesma cópia quando o flush termina (o flush só acaba com o buffer
vazio).

"""

import cocotb

from tests.python.unittests.cache.data_cache import (
    SAME_INDEX,
    Mirror,
    begin,
    flush,
)
from tests.python.unittests.checks import Prng, check_true
from tests.python.unittests.dut import Dut

STORE_CLOCKS = 6  # Ciclos de um store que entra no buffer, no máximo
HALF = 0.5  # Probabilidade das escolhas aleatórias
CHECK_EVERY = 20  # Acessos entre duas conferências do chip


@cocotb.test()
async def test_a_store_does_not_wait_for_the_chip(dut: Dut):
    """Verifica que um store termina em poucos ciclos."""
    await begin(dut)
    m = Mirror(dut)
    await m.word(0x000500)  # Preenche a cópia antes de medir o store
    _, cycles = await m.write(0x000500, 0xCAFEBABE)
    check_true(
        cycles <= STORE_CLOCKS,
        f"the store waited for the chip ({cycles} clocks)",
    )
    await flush(dut)
    await m.check_chip()


@cocotb.test()
async def test_a_read_sees_the_stores_before_it(dut: Dut):
    """Verifica que a leitura após um store devolve a palavra."""
    await begin(dut)
    m = Mirror(dut)
    for k in range(4):
        await m.word(0x000600 + k * 4)
    for k in range(4):
        await m.write(0x000600 + k * 4, 0x11110000 + k)
    for k in range(4):  # As linhas não estão na cache e são preenchidas
        await m.read(0x000600 + k * 4)
    await flush(dut)
    await m.check_chip()


@cocotb.test()
async def test_more_stores_than_the_buffer_holds(dut: Dut):
    """Verifica que uma rajada de stores maior que o buffer chega."""
    await begin(dut)
    m = Mirror(dut)
    for k in range(24):
        await m.write(0x000700 + k * 7, 0xA0000000 + k, 0xF)
    await flush(dut)
    await m.check_chip()


@cocotb.test()
async def test_random_traffic_keeps_the_chip_current(dut: Dut):
    """Verifica que o tráfego aleatório deixa o chip igual à cópia."""
    await begin(dut)
    m = Mirror(dut)
    rng = Prng(29)
    base = [0x000010, 0x000011, 0x000012, 0x0003FF, 0x000400, 0x000FFF]
    words: list[int] = []
    for b in base:
        words += [b, b + SAME_INDEX, b + 3 * SAME_INDEX]
    for i in range(400):
        w = rng.choice(words)
        if rng.random() < HALF:
            await m.write(
                w,
                rng.getrandbits(32),
                rng.choice([0xF, 0xF, 0x3, 0xC, 0x1, 0x8, 0x5]),
            )
        else:
            await m.read(w, hold=rng.choice([0, 0, 2]))
        if i % CHECK_EVERY == CHECK_EVERY - 1:
            await flush(dut)
            await m.check_chip()
    await flush(dut)
    await m.check_chip()
