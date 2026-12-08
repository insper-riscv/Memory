"""Testa a memória interna da cache de dados, diante da SDRAM.

Um acesso dentro da janela é servido pelas block RAMs da cache no tempo
de um acerto e nunca chega ao chip, e os acessos fora da janela se
comportam como antes. A janela tem 4 KiB no endereço de palavra 0x2000
(byte 0x00008000 da SDRAM).

"""

import cocotb

from tests.python.unittests.cache.data_cache import Mirror, begin, flush
from tests.python.unittests.checks import Prng, check_equal, check_true
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.sdram_helpers import (
    AccessOptions,
    access,
    model_word,
)

SCRATCH_WORD = 0x2000  # Primeira palavra da janela (0x8000 / 4)
SCRATCH_WORDS = 1024  # Palavras da janela (4 KiB)
HIT_CLOCKS = 3  # Ciclos de um acesso à janela, no máximo
HALF = 0.5  # Probabilidade das escolhas aleatórias


@cocotb.test()
async def test_the_window_answers_like_a_hit_and_stays_off_the_chip(
    dut: Dut,
):
    """Verifica que uma palavra da janela é rápida e não vai ao chip."""
    await begin(dut)
    before = await model_word(dut, SCRATCH_WORD + 5)
    _, cycles = await access(dut, True, SCRATCH_WORD + 5, 0xCAFEBABE)
    check_true(cycles <= HIT_CLOCKS + 2, f"store took {cycles} clocks")
    got, cycles = await access(dut, False, SCRATCH_WORD + 5)
    check_equal(got, 0xCAFEBABE)
    check_true(cycles <= HIT_CLOCKS, f"load took {cycles} clocks")
    await flush(dut)
    check_equal(
        await model_word(dut, SCRATCH_WORD + 5),
        before,
        "a store of the window reached the chip",
    )


@cocotb.test()
async def test_byte_enables_and_every_word(dut: Dut):
    """Verifica os byte enables e que as palavras não se sobrepõem."""
    await begin(dut)
    mem: dict[int, int] = {}
    rng = Prng(5)
    for w in range(0, SCRATCH_WORDS, 7):
        v = rng.getrandbits(32)
        await access(dut, True, SCRATCH_WORD + w, v)
        mem[w] = v
    for w in range(0, SCRATCH_WORDS, 7):
        v = rng.getrandbits(32)
        be = rng.choice([0x1, 0x2, 0x4, 0x8, 0x3, 0xC, 0xA])
        await access(
            dut, True, SCRATCH_WORD + w, v, options=AccessOptions(be=be)
        )
        old = mem[w]
        for b in range(4):
            if be >> b & 1:
                old = (old & ~(0xFF << (8 * b))) | (v & (0xFF << (8 * b)))
        mem[w] = old
    for w, v in mem.items():
        got, _ = await access(dut, False, SCRATCH_WORD + w)
        check_equal(got, v, f"word {w}")


@cocotb.test()
async def test_outside_the_window_is_the_cache(dut: Dut):
    """Verifica que as palavras ao lado da janela usam a cache."""
    await begin(dut)
    m = Mirror(dut)
    for w in (SCRATCH_WORD - 1, SCRATCH_WORD + SCRATCH_WORDS):
        await m.write(w, 0x12345678)
        await m.read(w)
    for _ in range(100):
        w = SCRATCH_WORD - 8 + int(Prng(w).random() * 16) * 200
        if SCRATCH_WORD <= w < SCRATCH_WORD + SCRATCH_WORDS:
            continue
        await m.write(w, 0xA5A5A5A5)
        await m.read(w)
    await flush(dut)
    await m.check_chip()
