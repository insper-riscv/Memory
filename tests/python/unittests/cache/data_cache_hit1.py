"""Testa o acerto de um clock da cache de dados (hit_latency = 1).

Um modelo do pipeline do núcleo conduz a cache como o núcleo faria:
o acesso de MEM fica em i_addr até o ready, o acesso de EX aparece em
i_addr_nx (a saída do somador da ULA, também com endereço lixo quando EX
não é um acesso), e o pipeline inteiro para enquanto o acesso de MEM não
termina. O dado de cada load é conferido contra uma cópia em Python da
memória, e os ciclos de cada acesso contra o que o projeto promete.

"""

from dataclasses import dataclass

import cocotb

from tests.python.unittests.cache.data_cache import (
    LINE_WORDS,
    LINES,
    SAME_INDEX,
    begin,
    flush,
)
from tests.python.unittests.checks import Prng, check_equal, check_true
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.sdram_helpers import (
    merge,
    model_word,
    post_edge,
)

BASE = 0x40000000  # Base dos endereços de byte da SDRAM no modelo
HALF = 0.5  # Probabilidade das escolhas aleatórias
SCRATCH_WORD = 0x2000  # Primeira palavra da memória interna (0x8000 / 4)
SCRATCH_WORDS = 1024  # Palavras da memória interna (4 KiB)
LIMIT = 100_000  # Ciclos que uma sequência pode levar


@dataclass
class Op:
    """Um load ou store do programa."""

    we: bool
    word: int
    data: int = 0
    be: int = 0xF


@dataclass
class Done:
    """O que um acesso deixou: o dado lido e os ciclos em MEM."""

    op: Op
    rdata: int
    cycles: int
    frozen: int


@dataclass
class Pipe:
    """Os estágios EX e MEM e a fonte de instruções que os alimenta."""

    stream: list[Op | None]
    pos: int = 0
    mem: Op | None = None
    ex: Op | None = None
    age: int = 0
    frozen: int = 0

    def empty(self) -> bool:
        """Diz se a fonte acabou e os dois estágios estão vazios."""
        return self.pos >= len(self.stream) and not (self.mem or self.ex)

    def shift(self) -> None:
        """Avança o pipeline: EX vai a MEM e a fonte entrega a EX."""
        self.age = 0
        self.frozen = 0
        self.mem = self.ex
        self.ex = None
        if self.pos < len(self.stream):
            self.ex = self.stream[self.pos]
            self.pos += 1


class Core:
    """O pipeline EX/MEM do núcleo diante da cache.

    A fonte de instruções traz acessos e instruções que não acessam a
    memória (bolhas). O avanço do pipeline é o mem_advance do núcleo:
    sobe quando MEM não tem acesso ou o ready chegou, e uma parada de
    fora (um muldiv) pode segurá-lo.
    """

    def __init__(
        self,
        dut: Dut,
        rng: Prng,
        bubble: float = 0.0,
        freeze: float = 0.0,
        wrong_nx: float = 0.0,
    ) -> None:
        """Inicializa Core."""
        self.dut = dut
        self.rng = rng
        self.bubble = bubble
        self.freeze = freeze
        self.wrong_nx = wrong_nx

    def junk(self) -> int:
        """Devolve um endereço qualquer, como o somador sem acesso."""
        return BASE | (self.rng.getrandbits(24) << 2)

    def drive_mem(self, mem: Op | None) -> None:
        """Apresenta o acesso de MEM."""
        dut = self.dut
        if mem is None:
            dut.i_addr.value = self.junk()
            dut.i_rden.value = 0
            dut.i_wren.value = 0
            return
        dut.i_addr.value = BASE | (mem.word << 2)
        dut.i_wdata.value = mem.data
        dut.i_byteena.value = mem.be
        dut.i_wren.value = 1 if mem.we else 0
        dut.i_rden.value = 0 if mem.we else 1

    def drive_ex(self, ex: Op | None) -> None:
        """Apresenta o endereço efetivo do estágio EX."""
        if ex is None or self.rng.random() < self.wrong_nx:
            self.dut.i_addr_nx.value = self.junk()
        else:
            self.dut.i_addr_nx.value = BASE | (ex.word << 2)

    def program(self, ops: list[Op]) -> list[Op | None]:
        """Monta a fonte de instruções, com bolhas entre os acessos."""
        stream: list[Op | None] = []
        for op in ops:
            while self.rng.random() < self.bubble:
                stream.append(None)
            stream.append(op)
        return stream + [None, None, None]

    async def cycle(self, pipe: Pipe, done: list[Done]) -> None:
        """Roda um ciclo do pipeline e anota o acesso que terminou."""
        dut = self.dut
        self.drive_mem(pipe.mem)
        self.drive_ex(pipe.ex)
        held = self.rng.random() < self.freeze
        advance = not held and (pipe.mem is None or bool(dut.o_ready.value))
        if pipe.mem is not None:
            pipe.age += 1
            pipe.frozen += 1 if held else 0
        dut.i_mem_advance.value = 1 if advance else 0
        await post_edge(dut)
        if not advance:
            return
        if pipe.mem is not None:
            rdata = int(dut.o_rdata.value)
            done.append(Done(pipe.mem, rdata, pipe.age, pipe.frozen))
        pipe.shift()

    async def run(self, ops: list[Op]) -> list[Done]:
        """Executa a lista e devolve o que cada acesso deixou."""
        pipe = Pipe(self.program(ops))
        done: list[Done] = []
        for _ in range(LIMIT):
            if pipe.empty():
                break
            await self.cycle(pipe, done)
        else:
            raise AssertionError("the sequence never finished")
        self.drive_mem(None)
        self.dut.i_mem_advance.value = 0
        return done


class Memory:
    """A cópia em Python do que a cache deve mostrar."""

    def __init__(self, dut: Dut) -> None:
        """Inicializa Memory."""
        self.dut = dut
        self.mem: dict[int, int] = {}

    async def load(self, words: list[int]) -> None:
        """Lê do chip as palavras que o teste vai tocar."""
        for w in words:
            if w not in self.mem:
                self.mem[w] = await model_word(self.dut, w)

    def apply(self, ops: list[Op]) -> list[int]:
        """Aplica os acessos em ordem e devolve o dado de cada load."""
        out = []
        for op in ops:
            if op.we:
                self.mem[op.word] = merge(self.mem[op.word], op.data, op.be)
                out.append(0)
            else:
                out.append(self.mem[op.word])
        return out

    async def check_chip(self, words: list[int]) -> None:
        """Confere o chip com a cópia, depois do flush."""
        for w in words:
            got = await model_word(self.dut, w)
            check_equal(got, self.mem[w], f"the chip word 0x{w:06X}")


def latency(dut: Dut) -> int:
    """Devolve o hit_latency do projeto sob teste."""
    return int(dut.hit_latency.value)


async def settle(dut: Dut, idle: int = 3) -> None:
    """Deixa o pipeline vazio por alguns ciclos."""
    dut.i_rden.value = 0
    dut.i_wren.value = 0
    dut.i_mem_advance.value = 0
    for _ in range(idle):
        await post_edge(dut)


async def run_checked(mirror: Memory, core: Core, ops: list[Op]) -> list[Done]:
    """Roda uma lista no modelo do núcleo e confere os loads."""
    await mirror.load([op.word for op in ops])
    want = mirror.apply(ops)
    done = await core.run(ops)
    check_equal(len(done), len(ops))
    for i, d in enumerate(done):
        if not d.op.we:
            check_equal(
                d.rdata,
                want[i],
                f"load {i} of word 0x{d.op.word:06X}: "
                f"0x{d.rdata:08X}, expected 0x{want[i]:08X}",
            )
    return done


async def warm(
    dut: Dut, seed: int, base: int, lines: int
) -> tuple[Memory, Core, list[int]]:
    """Inicia o projeto e traz por loads as linhas a partir de base."""
    await begin(dut)
    mirror = Memory(dut)
    core = Core(dut, Prng(seed))
    words = [base + i for i in range(LINE_WORDS * lines)]
    await run_checked(mirror, core, [Op(False, w) for w in words])
    return mirror, core, words


@cocotb.test()
async def test_a_warm_load_costs_one_stall_clock(dut: Dut):
    """Verifica que o acerto em sequência leva um clock de parada."""
    mirror, _, words = await warm(dut, 1, 0x100, 4)
    want = 2 if latency(dut) == 1 else 3
    for bubble in (0.0, 0.5):
        core = Core(dut, Prng(2), bubble=bubble)
        ops = [Op(False, words[(7 * i) % len(words)]) for i in range(64)]
        done = await run_checked(mirror, core, ops)
        for d in done:
            check_true(
                d.cycles <= want,
                f"load of 0x{d.op.word:06X} took {d.cycles} clocks in MEM",
            )
        check_equal(max(d.cycles for d in done), want)
        check_equal(min(d.cycles for d in done), want)


@cocotb.test()
async def test_a_warm_store_costs_one_stall_clock(dut: Dut):
    """Verifica o store que acerta: um clock de parada."""
    mirror, core, words = await warm(dut, 3, 0x200, 2)
    ops = [
        Op(True, words[i % len(words)], 0x01010101 * (i + 1), 0xF)
        for i in range(2)
    ]
    done = await run_checked(mirror, core, ops)
    # o primeiro store chega com a cache parada; o segundo logo depois
    check_true(done[0].cycles <= 4, f"store took {done[0].cycles} clocks")
    if latency(dut) == 1:
        check_equal(done[0].cycles, 2)
    await settle(dut, 8)
    await flush(dut)
    await mirror.check_chip(words)


@cocotb.test()
async def test_a_load_after_a_store_sees_the_store(dut: Dut):
    """Verifica a colisão da leitura adiantada com um store."""
    mirror, core, words = await warm(dut, 4, 0x300, 2)
    rng = Prng(5)
    ops: list[Op] = []
    for i in range(120):
        w = words[rng.getrandbits(8) % len(words)]
        ops.append(
            Op(True, w, rng.getrandbits(32), rng.choice([0xF, 0x1, 0x6, 0x8]))
        )
        ops.append(Op(False, w))  # logo depois, a mesma palavra
        if i % 3 == 0:
            ops.append(Op(False, words[rng.getrandbits(8) % len(words)]))
    await run_checked(mirror, core, ops)
    await settle(dut, 8)
    await flush(dut)
    await mirror.check_chip(words)


@cocotb.test()
async def test_a_wrong_early_address_only_loses_the_gain(dut: Dut):
    """Verifica que i_addr_nx errado nunca dá dado errado."""
    rng = Prng(6)
    await begin(dut)
    mirror = Memory(dut)
    words = [0x400 + i * 5 for i in range(24)] + [
        0x400 + SAME_INDEX * 2 + i for i in range(8)
    ]
    for round_ in range(4):
        core = Core(
            dut, Prng(10 + round_), bubble=0.3, freeze=0.1, wrong_nx=0.4
        )
        ops = []
        for _ in range(150):
            w = words[rng.getrandbits(8) % len(words)]
            if rng.random() < HALF:
                ops.append(Op(False, w))
            else:
                ops.append(
                    Op(
                        True,
                        w,
                        rng.getrandbits(32),
                        rng.choice([0xF, 0x3, 0xC, 0x2]),
                    )
                )
        await run_checked(mirror, core, ops)
    await settle(dut, 8)
    await flush(dut)
    await mirror.check_chip(words)


@cocotb.test()
async def test_random_mix_with_stalls_conflicts_and_flushes(dut: Dut):
    """Verifica uma mistura longa, com conflitos de índice e flushes."""
    await begin(dut)
    mirror = Memory(dut)
    rng = Prng(7)
    pool = []
    for line in range(6):
        for conflict in range(3):
            pool += [
                0x800 + line * LINE_WORDS + SAME_INDEX * conflict + k
                for k in range(LINE_WORDS)
            ]
    for round_ in range(6):
        core = Core(
            dut,
            Prng(20 + round_),
            bubble=0.2 * (round_ % 3),
            freeze=0.05 * (round_ % 2),
        )
        ops = []
        for _ in range(200):
            w = pool[rng.getrandbits(16) % len(pool)]
            if rng.random() < HALF:
                ops.append(Op(False, w))
            else:
                ops.append(
                    Op(
                        True,
                        w,
                        rng.getrandbits(32),
                        rng.choice([0xF, 0x1, 0x2, 0x4, 0x8, 0x3, 0xC]),
                    )
                )
        await run_checked(mirror, core, ops)
        if round_ % 2 == 1:
            await settle(dut, 6)
            await flush(dut)
    await settle(dut, 8)
    await flush(dut)
    await mirror.check_chip(pool)


@cocotb.test()
async def test_the_internal_memory_answers_in_the_same_time(dut: Dut):
    """Verifica a memória interna, se o projeto a tem: dado e ciclos."""
    await begin(dut)
    if int(dut.scratch_kib.value) == 0:
        return
    mirror = Memory(dut)
    rng = Prng(8)
    words = [SCRATCH_WORD + (i * 37) % SCRATCH_WORDS for i in range(40)]
    await mirror.load(words)
    core = Core(dut, Prng(30))
    ops = [Op(True, w, rng.getrandbits(32)) for w in words]
    await run_checked(mirror, core, ops)
    await settle(dut)
    ops = [Op(False, w) for w in words]
    done = await run_checked(mirror, core, ops)
    want = 2 if latency(dut) == 1 else 3
    check_equal(max(d.cycles for d in done), want)
    for round_ in range(3):
        core = Core(
            dut, Prng(40 + round_), bubble=0.3, freeze=0.1, wrong_nx=0.3
        )
        ops = []
        for _ in range(200):
            w = words[rng.getrandbits(8) % len(words)]
            if rng.random() < HALF:
                ops.append(Op(False, w))
            else:
                ops.append(
                    Op(
                        True,
                        w,
                        rng.getrandbits(32),
                        rng.choice([0xF, 0x5, 0xA, 0x1]),
                    )
                )
        await run_checked(mirror, core, ops)


@cocotb.test()
async def test_lines_never_touched_are_still_misses(dut: Dut):
    """Verifica que a leitura adiantada não inventa acertos."""
    await begin(dut)
    mirror = Memory(dut)
    core = Core(dut, Prng(9))
    ops = [Op(False, 0x10000 + i * LINES * LINE_WORDS // 8) for i in range(40)]
    done = await run_checked(mirror, core, ops)
    check_true(all(d.cycles > 4 for d in done), "a cold load was a hit")


@cocotb.test()
async def test_a_load_after_a_store_of_another_word_stays_fast(dut: Dut):
    """Verifica que só a mesma palavra perde o ganho."""
    mirror, core, words = await warm(dut, 11, 0x500, 2)
    ops: list[Op] = []
    for i in range(32):
        ops.append(Op(True, words[i % 4], 0x11111111 * (i % 15 + 1)))
        ops.append(Op(False, words[4 + i % 4]))  # outra palavra
    done = await run_checked(mirror, core, ops)
    want = 2 if latency(dut) == 1 else 3
    loads = [d for d in done if not d.op.we]
    check_equal(max(d.cycles for d in loads), want)
    await settle(
        dut, 60
    )  # a fila de escrita esvazia, o store seguinte entra nela na hora
    same = [Op(True, words[1], 0xDEADBEEF), Op(False, words[1])]
    done = await run_checked(mirror, core, same)
    check_equal(done[1].rdata, 0xDEADBEEF)
    if latency(dut) == 1:
        check_equal(done[1].cycles, 3)  # o caminho de dois clocks


async def flip_chip(dut: Dut, word: int, bit: int) -> None:
    """Inverte um bit de uma palavra do chip, por trás da cache."""
    dut.i_dbg_flip_addr.value = word
    dut.i_dbg_flip_bit.value = bit
    dut.i_dbg_flip.value = 1
    await post_edge(dut)
    dut.i_dbg_flip.value = 0
    await post_edge(dut)


@cocotb.test()
async def test_a_flush_with_invalidate_leaves_no_fast_hit(dut: Dut):
    """Verifica que a invalidação derruba também a validade adiantada.

    O chip muda por trás da cache, o flush com invalidate roda, e
    nenhum load, nem depois de a varredura terminar, devolve o dado
    velho. Depois da varredura o acerto de um clock volta.
    """
    await begin(dut)
    mirror = Memory(dut)
    words = [0x600 + i for i in range(LINE_WORDS * 4)]
    for round_ in range(2):
        core = Core(dut, Prng(50 + round_))
        await run_checked(mirror, core, [Op(False, w) for w in words])
        await run_checked(mirror, core, [Op(False, w) for w in words])
        for w in words[::3]:
            await flip_chip(dut, w, 5)
            mirror.mem[w] ^= 1 << 5
        await settle(dut, 6)
        dut.i_invalidate.value = 1
        await flush(dut)
        dut.i_invalidate.value = 0
        # logo depois e depois de a varredura de validade terminar
        for wait in (0, 2200):
            await settle(dut, wait + 1)
            ops = [Op(False, w) for w in words]
            await run_checked(mirror, core, ops)
            done = await run_checked(mirror, core, ops)
            if wait and latency(dut) == 1:
                check_equal(max(d.cycles for d in done), 2)
            if not wait:
                await flush(dut)
                await settle(dut, 6)
