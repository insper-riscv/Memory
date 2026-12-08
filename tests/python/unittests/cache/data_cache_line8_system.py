"""Testa a cache de dados de linhas de oito palavras diante da SDRAM.

O caminho vai da cache às pontes AXI4 e ao controlador, e a linha de 32
bytes é movida em uma única abertura da linha do chip. Os testes contam
os comandos que o controlador emite e comparam o que o núcleo lê, e o
que chega ao modelo do chip depois do flush, com uma cópia em Python da
memória. O modelo do chip falha a simulação diante de qualquer regra do
chip quebrada, como nos testes do sistema SDRAM.

"""

import cocotb
from cocotb.triggers import RisingEdge

from tests.python.unittests.cache.data_cache import (
    SAME_INDEX,
    Mirror,
    begin,
    flush,
)
from tests.python.unittests.checks import Prng, check_equal, check_true
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.sdram_helpers import model_word

HIT_CLOCKS = 3  # Ciclos de um acerto da cache, no máximo
HALF = 0.5  # Probabilidade das escolhas aleatórias
LINE_WORDS = 8  # Palavras de uma linha da cache
SPAN_CYCLES = 3000  # Ciclos de memória que o monitor de comandos observa


class Commands:
    """Conta os comandos que o controlador envia ao chip."""

    def __init__(self, dut: Dut):
        """Inicializa Commands."""
        ctrl = dut.inst_sdram.inst_ctrl
        self.pins = (
            ctrl.o_dram_cs_n,
            ctrl.o_dram_ras_n,
            ctrl.o_dram_cas_n,
            ctrl.o_dram_we_n,
        )
        self.clk = dut.i_clk_mem
        self.active = 0
        self.read = 0
        self.write = 0
        self.task = cocotb.start_soon(self._watch())

    async def _watch(self):
        """Amostra os pinos de comando a cada clock de memória."""
        while True:
            await RisingEdge(self.clk)
            cmd = "".join(str(int(p.value)) for p in self.pins)
            if cmd == "0011":
                self.active += 1
            elif cmd == "0101":
                self.read += 1
            elif cmd == "0100":
                self.write += 1

    def stop(self):
        """Para o monitor."""
        self.task.cancel()


@cocotb.test()
async def test_a_miss_fills_eight_words_in_one_opening(dut: Dut):
    """Verifica que a falta traz a linha toda com uma abertura da SDRAM.

    As oito palavras ficam na cache, e a palavra seguinte é outra falta.

    """
    await begin(dut)
    m = Mirror(dut)
    for k in range(2 * LINE_WORDS):
        await m.word(0x000100 + k)
    cmds = Commands(dut)
    miss = await m.read(0x000100)
    check_equal(cmds.active, 1, "a miss must open the row once")
    check_equal(cmds.read, LINE_WORDS, "a miss must read eight words")
    check_equal(cmds.write, 0)
    for k in range(1, LINE_WORDS):
        hit = await m.read(0x000100 + k)
        check_true(hit <= HIT_CLOCKS, f"word {k} took {hit} cycles")
    check_equal(cmds.active, 1, "the line must have been fully filled")
    next_line = await m.read(0x000100 + LINE_WORDS)
    check_true(next_line > HIT_CLOCKS, "the next line is a new miss")
    check_equal(cmds.active, 2)
    check_true(miss > HIT_CLOCKS)
    cmds.stop()


@cocotb.test()
async def test_a_dirty_line_goes_back_in_one_opening(dut: Dut):
    """Verifica que a linha suja volta inteira, em uma abertura.

    As oito palavras chegam ao chip antes de qualquer flush, inclusive
    as quatro últimas, e a falta custa duas aberturas (volta e busca).

    """
    await begin(dut)
    m = Mirror(dut)
    base = 0x000200
    for k in range(LINE_WORDS):
        await m.write(base + k, 0xA0B0C000 + k * 0x111)
    for k in range(LINE_WORDS):
        await m.word(base + SAME_INDEX + k)
    cmds = Commands(dut)
    await m.read(base + SAME_INDEX)
    check_equal(cmds.write, LINE_WORDS, "the dirty line is eight writes")
    check_equal(cmds.read, LINE_WORDS)
    check_equal(cmds.active, 2, "one opening to write back, one to fill")
    for k in range(LINE_WORDS):
        got = await model_word(dut, base + k)
        check_equal(
            got,
            m.mem[base + k],
            f"word {k} of the evicted line: 0x{got:08X}",
        )
    cmds.stop()
    await flush(dut)
    await m.check_chip()


@cocotb.test()
async def test_byte_enables_in_every_word_of_the_line(dut: Dut):
    """Verifica que cada máscara de bytes vale nas oito palavras.

    A linha suja volta ao chip sem apagar os bytes que a máscara poupou.

    """
    await begin(dut)
    m = Mirror(dut)
    for k in range(LINE_WORDS):
        w = 0x000400 + k
        await m.write(w, 0x11223344 + k)
        await m.write(w, 0xA5B6C7D8, (k * 5 + 1) & 0xF)
    await m.read(0x000400 + SAME_INDEX)
    for k in range(LINE_WORDS):
        got = await model_word(dut, 0x000400 + k)
        check_equal(got, m.mem[0x000400 + k], f"word {k}: 0x{got:08X}")
    await flush(dut)
    await m.check_chip()


@cocotb.test()
async def test_flush_writes_every_dirty_line_and_keeps_them(dut: Dut):
    """Verifica que o flush grava as linhas sujas e as mantém."""
    await begin(dut)
    m = Mirror(dut)
    words = [0x000800 + 8 * i + (3 * i) % LINE_WORDS for i in range(10)]
    for i, w in enumerate(words):
        await m.write(w, 0xCAFE0000 + i)
    await flush(dut)
    await m.check_chip()
    for w in words:
        check_true(await m.read(w) <= HIT_CLOCKS, "a flushed line stays")


@cocotb.test()
async def test_random_traffic_against_a_model(dut: Dut):
    """Faz leituras e escritas aleatórias em poucas linhas conflitantes.

    O resultado é comparado com a cópia em Python, antes e depois do
    flush, com palavras em todas as posições da linha.

    """
    await begin(dut)
    m = Mirror(dut)
    rng = Prng(11)
    base = [0x000010, 0x000018, 0x00001F, 0x000203, 0x000400, 0x000FF8]
    words: list[int] = []
    for b in base:
        words += [b + k for k in range(0, LINE_WORDS, 3)]
        words += [b + SAME_INDEX, b + SAME_INDEX + 5, b + 3 * SAME_INDEX + 7]
    for _ in range(400):
        w = rng.choice(words)
        if rng.random() < HALF:
            await m.write(
                w,
                rng.getrandbits(32),
                rng.choice([0xF, 0xF, 0x3, 0xC, 0x1, 0x8, 0x5]),
            )
        else:
            await m.read(w, hold=rng.choice([0, 0, 0, 2]))
    await flush(dut)
    await m.check_chip()
    for w in words:
        await m.read(w)
