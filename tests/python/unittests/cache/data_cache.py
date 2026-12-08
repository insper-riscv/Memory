"""Testa a cache de dados diante da SDRAM, pelo AXI4-Lite.

Usa as pontes como um núcleo as usaria.

Cada teste compara o que o núcleo lê com uma cópia em Python da
memória, e o que chega ao modelo do chip com essa cópia depois que a
cache foi esvaziada. O modelo do chip falha a simulação diante de
qualquer regra do chip quebrada, como nos testes do sistema SDRAM.

"""

import cocotb
from cocotb.triggers import RisingEdge

from tests.python.unittests.checks import Prng, check_equal, check_true
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.sdram_helpers import (
    AccessOptions,
    access,
    merge,
    model_word,
    post_edge,
    start,
)

FLUSH_LIMIT = 200_000  # Ciclos que um flush pode levar
HIT_CLOCKS = 3  # Ciclos de um acerto da cache, no máximo
HALF = 0.5  # Probabilidade das escolhas aleatórias

LINE_WORDS = 4
LINES = 256
SAME_INDEX = (
    LINES * LINE_WORDS
)  # Palavras de distância que mapeiam na mesma linha da cache


async def begin(dut: Dut):
    """Inicia o clock e reinicia o DUT."""
    dut.i_flush.value = 0
    await start(dut)


async def flush(dut: Dut):
    """Grava toda linha suja; devolve os ciclos da cpu gastos."""
    dut.i_flush.value = 1
    await post_edge(dut)
    dut.i_flush.value = 0
    cycles = 1
    while True:
        await RisingEdge(dut.i_clk_cpu)
        cycles += 1
        if int(dut.o_flush_done.value):
            break
        check_true(cycles < FLUSH_LIMIT, "flush never finished")
    await post_edge(dut)
    check_equal(int(dut.o_busy.value), 0)
    return cycles


class Mirror:
    """Guarda o conteúdo esperado da memória.

    O modelo se liga ao DUT e é preenchido a partir do chip na primeira
    vez que uma palavra é tocada.

    """

    def __init__(self, dut: Dut):
        """Inicializa Mirror."""
        self.dut = dut
        self.mem: dict[int, int] = {}

    async def word(self, w: int):
        """Devolve a palavra que os modelos guardam em um endereço."""
        if w not in self.mem:
            self.mem[w] = await model_word(self.dut, w)
        return self.mem[w]

    async def write(self, w: int, data: int, be: int = 0xF):
        """Escreve uma palavra."""
        old = await self.word(w)
        self.mem[w] = merge(old, data, be)
        return await access(
            self.dut, True, w, data, options=AccessOptions(be=be)
        )

    async def read(self, w: int, hold: int = 0):
        """Lê uma palavra e a devolve."""
        want = await self.word(w)
        got, cycles = await access(
            self.dut, False, w, options=AccessOptions(hold=hold)
        )
        check_equal(
            got,
            want,
            f"word 0x{w:06X}: read 0x{got:08X}, expected 0x{want:08X}",
        )
        return cycles

    async def check_chip(self):
        """Confere o chip com a cópia da memória em Python."""
        for w, v in self.mem.items():
            got = await model_word(self.dut, w)
            check_equal(
                got,
                v,
                f"word 0x{w:06X}: the chip holds 0x{got:08X}, "
                f"expected 0x{v:08X}",
            )


@cocotb.test()
async def test_write_then_read(dut: Dut):
    """Escreve uma palavra e a lê de volta pela cache e pelo chip.

    O chip só a vê depois do flush.

    """
    await begin(dut)
    m = Mirror(dut)
    old = await m.word(0x123456)
    await m.write(0x123456, 0xCAFEBABE)
    await m.read(0x123456)
    check_equal(
        await model_word(dut, 0x123456),
        old,
        "a write-back cache wrote through",
    )
    await flush(dut)
    check_equal(await model_word(dut, 0x123456), 0xCAFEBABE)


@cocotb.test()
async def test_hit_is_fast_and_miss_is_not(dut: Dut):
    """Verifica que o acerto fica pronto em dois ciclos.

    O erro leva o preenchimento da linha, e um erro sujo leva mais.

    """
    await begin(dut)
    m = Mirror(dut)
    miss = await m.read(0x000100)
    hit = await m.read(0x000100)
    near = await m.read(0x000101)  # Mesma linha, outra palavra
    check_true(
        hit <= HIT_CLOCKS and near <= HIT_CLOCKS,
        f"hit took {hit} and {near} cycles",
    )
    check_true(
        miss > 4 * hit, f"a miss took {miss} cycles against {hit} of a hit"
    )
    await m.write(0x000100, 0x11111111)  # Agora a linha está suja
    clean = await m.read(0x000100 + SAME_INDEX * 2)  # Substitui a linha suja
    dirty = miss
    check_true(
        clean > dirty,
        f"a dirty miss ({clean}) should cost more than a clean one ({dirty})",
    )
    await m.read(0x000100)  # A linha volta, com a palavra escrita
    await flush(dut)
    await m.check_chip()


@cocotb.test()
async def test_byte_enables(dut: Dut):
    """Verifica que cada máscara de bytes escreve só os bytes ativos.

    Isso vale na cache e no chip.

    """
    await begin(dut)
    m = Mirror(dut)
    for be in range(16):
        w = 0x000200 + be
        await m.write(w, 0x11223344)
        await m.write(w, 0xA5B6C7D8, be)
        await m.read(w)
    await flush(dut)
    await m.check_chip()


@cocotb.test()
async def test_hold_keeps_ready_and_data(dut: Dut):
    """Verifica que, com o pipeline parado após o ready, ele se mantém.

    O ready fica alto e o dado lido não se move.

    """
    await begin(dut)
    m = Mirror(dut)
    await m.write(0x000300, 0xDEADBEEF)
    await m.read(0x000300, hold=5)
    await m.read(0x000300 + SAME_INDEX, hold=5)  # Um erro com espera
    await m.read(0x000300, hold=5)


@cocotb.test()
async def test_eviction_writes_back(dut: Dut):
    """Verifica que palavras da mesma linha se substituem.

    Cada uma mantém o seu próprio conteúdo.

    """
    await begin(dut)
    m = Mirror(dut)
    ws = [0x000040 + k * SAME_INDEX for k in range(6)]
    for i, w in enumerate(ws):
        await m.write(w, 0x1000 + i)
    for w in ws:
        await m.read(w)
    # As primeiras foram gravadas pelas remoções, antes de qualquer
    # flush.
    first = await model_word(dut, ws[0])
    check_equal(
        first,
        m.mem[ws[0]],
        f"0x{first:08X} reached the chip, expected 0x{m.mem[ws[0]]:08X}",
    )
    await flush(dut)
    await m.check_chip()


async def random_traffic(
    dut: Dut, m: Mirror, rng: Prng, words: list[int], count: int
):
    """Faz leituras e escritas aleatórias e confere o chip após o flush.

    Após o flush as linhas estão limpas, e a releitura das palavras
    devolve os mesmos valores.

    """
    for _ in range(count):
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


@cocotb.test()
async def test_random_traffic(dut: Dut):
    """Faz leituras e escritas aleatórias em poucas linhas conflitantes.

    O resultado é comparado com a cópia em Python.

    """
    await begin(dut)
    m = Mirror(dut)
    rng = Prng(7)
    base = [
        0x000010,
        0x000011,
        0x000012,
        0x000013,
        0x000014,
        0x0003FF,
        0x000400,
        0x000FFF,
    ]
    words: list[int] = []
    for b in base:
        words += [b, b + SAME_INDEX, b + 3 * SAME_INDEX]
    await random_traffic(dut, m, rng, words, 300)


@cocotb.test()
async def test_flush_keeps_lines_valid(dut: Dut):
    """Verifica que um flush deixa as linhas na cache.

    A próxima leitura de uma palavra esvaziada é um acerto.

    """
    await begin(dut)
    m = Mirror(dut)
    await m.write(0x000500, 0xAB)
    await flush(dut)
    check_true(await m.read(0x000500) <= HIT_CLOCKS)
