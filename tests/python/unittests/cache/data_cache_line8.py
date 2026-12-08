"""Testa a dcache de linhas de oito palavras, no lado da memória.

Um modelo de memória em Python responde aos pedidos da cache: a linha
larga de oito palavras (SDRAM), as duas buscas de quatro palavras que
preenchem uma linha da FLASH, a palavra avulsa e a escrita de volta. Os
testes conferem os pedidos que a cache faz (endereço, tipo e dado), o
que o núcleo lê e o efeito do flush, da invalidação, da invalidação por
região e do bypass.

"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.cache.data_cache_region import pulse_region
from tests.python.unittests.checks import Prng, check_equal, check_true
from tests.python.unittests.dut import Dut

HIT_CLOCKS = 3  # Ciclos de um acerto da cache, no máximo
FLASH = 0x20000000  # Base da região da FLASH
SDRAM = 0x40000000  # Base da região da SDRAM
LAT = 4  # Ciclos que a memória leva para responder
LINE_BYTES = 32  # Bytes de uma linha da cache
CACHE_BYTES = 512  # Capacidade da cache de 4 kbit
WORD_MASK = 0xFFFFFFFF
HALF = 0.5  # Probabilidade das escolhas aleatórias
FLUSH_LIMIT = 4000  # Ciclos que um flush pode levar


def pattern(addr: int):
    """Devolve a palavra inicial da memória em um endereço."""
    return ((addr * 2654435761) ^ 0x77770000) & WORD_MASK


def merge(old: int, data: int, be: int):
    """Devolve a palavra com os bytes de data que be habilita."""
    for b in range(4):
        if be >> b & 1:
            old = (old & ~(0xFF << (8 * b))) | (data & (0xFF << (8 * b)))
    return old


class Memory:
    """Modela o lado da memória.

    Guarda as palavras escritas, registra cada pedido (endereço, tipo
    e dado) e responde com uma latência fixa.

    """

    def __init__(self, dut: Dut):
        """Inicializa Memory."""
        self.dut = dut
        self.words: dict[int, int] = {}
        self.reads: list[tuple[int, str]] = []
        self.writes: list[tuple[int, str, list[int]]] = []

    def word(self, addr: int):
        """Devolve a palavra que a memória guarda em um endereço."""
        return self.words.get(addr, pattern(addr))

    def kind(self):
        """Devolve o tipo do pedido em andamento: w, l4 ou l8."""
        dut = self.dut
        if not int(dut.o_d_line.value):
            check_equal(int(dut.o_d_line_wide.value), 0)
            return "w"
        return "l8" if int(dut.o_d_line_wide.value) else "l4"

    async def _answer_read(self):
        """Responde a uma leitura após a latência."""
        dut = self.dut
        addr = int(dut.o_d_addr.value)
        kind = self.kind()
        self.reads.append((addr, kind))
        for _ in range(LAT):
            await RisingEdge(dut.i_clk)
        count = {"w": 1, "l4": 4, "l8": 8}[kind]
        w = [self.word(addr + 4 * i) for i in range(count)] + [0] * 8
        # Como na ponte da SDRAM, o dado muda uma borda depois do
        # ready, e não junto com ele.
        dut.i_d_ready.value = 1
        await RisingEdge(dut.i_clk)
        dut.i_d_ready.value = 0
        dut.i_d_rdata.value = w[0]
        dut.i_d_rdata_x.value = w[1] | (w[2] << 32) | (w[3] << 64)
        dut.i_d_rdata_y.value = sum(w[4 + i] << (32 * i) for i in range(4))

    async def _answer_write(self):
        """Responde a uma escrita após a latência."""
        dut = self.dut
        addr = int(dut.o_d_addr.value)
        kind = self.kind()
        data = [int(dut.o_d_wdata.value)]
        if kind != "w":
            x = int(dut.o_d_wdata_x.value)
            data += [(x >> (32 * i)) & WORD_MASK for i in range(3)]
        if kind == "l8":
            y = int(dut.o_d_wdata_y.value)
            data += [(y >> (32 * i)) & WORD_MASK for i in range(4)]
        be = int(dut.o_d_byteena.value)
        self.writes.append((addr, kind, data))
        for i, d in enumerate(data):
            old = self.word(addr + 4 * i)
            self.words[addr + 4 * i] = merge(old, d, be if kind == "w" else 15)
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
        "i_bypass",
        "i_d_ready",
    ):
        getattr(dut, n).value = 0
    dut.i_addr.value = SDRAM
    dut.i_wdata.value = 0
    dut.i_byteena.value = 0xF
    dut.i_d_rdata.value = 0
    dut.i_d_rdata_x.value = 0
    dut.i_d_rdata_y.value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    mem = Memory(dut)
    cocotb.start_soon(mem.run())
    return mem


async def access(
    dut: Dut,
    addr: int,
    wr: int | None = None,
    be: int = 0xF,
    timeout: int = 400,
):
    """Faz um acesso do núcleo.

    Devolve (valor lido ou None, ciclos até o ready).

    """
    dut.i_addr.value = addr
    dut.i_byteena.value = be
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


async def flush(dut: Dut, invalidate: bool = False):
    """Pede o flush e espera o fim."""
    dut.i_invalidate.value = int(invalidate)
    dut.i_flush.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_flush.value = 0
    for _ in range(FLUSH_LIMIT):
        await RisingEdge(dut.i_clk)
        if int(dut.o_flush_done.value):
            dut.i_invalidate.value = 0
            await Timer(1, unit="ns")
            check_equal(int(dut.o_busy.value), 0)
            return
    raise AssertionError("flush never finished")


@cocotb.test()
async def test_a_sdram_miss_is_one_wide_request(dut: Dut):
    """Verifica que a falta da SDRAM é um pedido de oito palavras.

    O endereço é o da linha de 32 bytes, e as oito palavras acertam.

    """
    mem = await start(dut)
    a = SDRAM + 0x1234
    base = a & ~(LINE_BYTES - 1)
    v, miss = await access(dut, a)
    check_equal(v, pattern(a))
    check_true(miss > LAT)
    check_equal(mem.reads, [(base, "l8")])
    for k in range(8):
        w = base + 4 * k
        v, hit = await access(dut, w)
        check_equal(v, pattern(w), f"word {k}")
        check_true(hit <= HIT_CLOCKS, f"word {k} took {hit} cycles")
    check_equal(len(mem.reads), 1)
    _, miss = await access(dut, base + LINE_BYTES)
    check_true(miss > LAT)
    check_equal(mem.reads[-1], (base + LINE_BYTES, "l8"))


@cocotb.test()
async def test_a_flash_miss_is_two_four_word_requests(dut: Dut):
    """Verifica que a linha da FLASH vem em duas buscas de quatro.

    A segunda metade da linha vale também quando o acesso cai nela.

    """
    mem = await start(dut)
    for a in (FLASH + 0x1234, FLASH + 0x2058):
        base = a & ~(LINE_BYTES - 1)
        v, miss = await access(dut, a)
        check_equal(v, pattern(a))
        check_true(miss > 2 * LAT)
        check_equal(mem.reads[-2:], [(base, "l4"), (base + 16, "l4")])
        reads = len(mem.reads)
        for k in range(8):
            w = base + 4 * k
            v, hit = await access(dut, w)
            check_equal(v, pattern(w), f"word {k}")
            check_true(hit <= HIT_CLOCKS, f"word {k} took {hit} cycles")
        check_equal(len(mem.reads), reads)


@cocotb.test()
async def test_one_miss_pulse_per_filled_line(dut: Dut):
    """Verifica que há um pulso de erro por linha, mesmo na FLASH."""
    await start(dut)
    seen = 0

    async def count():
        nonlocal seen
        while True:
            await RisingEdge(dut.i_clk)
            await Timer(1, unit="ns")
            seen += int(dut.o_miss.value)

    task = cocotb.start_soon(count())
    await access(dut, FLASH + 0x100)
    await access(dut, FLASH + 0x11C)  # Mesma linha, outra metade
    await access(dut, SDRAM + 0x100)
    await access(dut, SDRAM + 0x100, wr=7)  # Um store, sem preenchimento
    check_equal(seen, 2)
    task.cancel()


@cocotb.test()
async def test_a_dirty_line_goes_back_as_one_wide_write(dut: Dut):
    """Verifica que a linha suja volta como um pedido de oito palavras.

    Cada palavra, inclusive as quatro últimas, chega com o seu dado e
    os bytes que a máscara poupou ficam como estavam.

    """
    mem = await start(dut)
    a = SDRAM + 0x2000
    expect: dict[int, int] = {}
    for k in range(8):
        w = a + 4 * k
        data, be = 0x10203040 + k * 0x01010101, (0xF if k % 2 else 0x6)
        await access(dut, w, wr=data, be=be)
        expect[w] = merge(pattern(w), data, be)
    check_equal(mem.writes, [], "a write-back cache must not write yet")
    await access(dut, a + CACHE_BYTES)  # Mesma linha da cache
    check_equal(len(mem.writes), 1)
    addr, kind, data = mem.writes[0]
    check_equal((addr, kind), (a, "l8"))
    check_equal(data, [expect[a + 4 * k] for k in range(8)])
    check_equal(mem.reads[-1], (a + CACHE_BYTES, "l8"))
    v, _ = await access(dut, a)  # A linha volta da memória com o dado
    check_equal(v, expect[a])


@cocotb.test()
async def test_flush_writes_dirty_lines_and_invalidate_drops_all(dut: Dut):
    """Verifica o flush, que mantém as linhas, e o com invalidate."""
    mem = await start(dut)
    lines = [SDRAM + 0x3000 + LINE_BYTES * i for i in range(3)]
    for i, base in enumerate(lines):
        await access(dut, base + 4 * (2 * i + 1), wr=0xAA55AA00 + i)
    await flush(dut)
    check_equal([(a, k) for a, k, _ in mem.writes], [(b, "l8") for b in lines])
    for i, (_, _, data) in enumerate(mem.writes):
        check_equal(data[2 * i + 1], 0xAA55AA00 + i)
    reads = len(mem.reads)
    _, hit = await access(dut, lines[0])
    check_true(hit <= HIT_CLOCKS, "a flush keeps the lines valid")
    await flush(dut, invalidate=True)
    check_equal(len(mem.writes), 3, "the clean lines are not written again")
    _, miss = await access(dut, lines[0])
    check_true(miss > LAT, "an invalidate drops every line")
    check_equal(len(mem.reads), reads + 1)


@cocotb.test()
async def test_the_region_works_in_lines_of_32_bytes(dut: Dut):
    """Verifica que a invalidação por região usa o índice de 32 bytes.

    Um endereço na segunda metade da linha derruba a linha toda, e as
    linhas vizinhas ficam. Uma linha suja nunca é derrubada.

    """
    mem = await start(dut)
    base = SDRAM + 0x4000
    for i in range(3):
        await access(dut, base + LINE_BYTES * i)
    await access(dut, base + 0x100, wr=0xD1)  # Linha suja, outro índice
    reads = len(mem.reads)
    await pulse_region(
        dut, base + LINE_BYTES + 16, base + LINE_BYTES + 20
    )  # Só a segunda metade da linha 1
    for i in (0, 2):
        _, hit = await access(dut, base + LINE_BYTES * i)
        check_true(hit <= HIT_CLOCKS, f"line {i} must stay")
    _, miss = await access(dut, base + LINE_BYTES)
    check_true(miss > LAT, "line 1 must have been dropped")
    check_equal(len(mem.reads), reads + 1)
    await pulse_region(dut, base + 0x100, base + 0x11F)
    v, hit = await access(dut, base + 0x100)
    check_equal(v, 0xD1)
    check_true(hit <= HIT_CLOCKS, "a dirty line survives the region")


@cocotb.test()
async def test_a_bypassed_load_is_a_single_word(dut: Dut):
    """Verifica que o load com bypass é um pedido de uma palavra."""
    mem = await start(dut)
    a = SDRAM + 0x5008
    dut.i_bypass.value = 1
    v, _ = await access(dut, a)
    check_equal(v, pattern(a))
    check_equal(mem.reads, [(a, "w")])
    dut.i_bypass.value = 0


@cocotb.test()
async def test_a_flash_store_never_changes_the_line(dut: Dut):
    """Verifica que um store à FLASH só é repassado."""
    mem = await start(dut)
    base = FLASH + 0x6000
    await access(dut, base)
    for off in (4, 0x14):  # Uma palavra de cada metade
        await access(dut, base + off, wr=0xDEAD0000 + off)
        v, hit = await access(dut, base + off)
        check_equal(v, pattern(base + off))
        check_true(hit <= HIT_CLOCKS)
    check_equal(
        [(a, k) for a, k, _ in mem.writes],
        [(base + 4, "w"), (base + 0x14, "w")],
    )


@cocotb.test()
async def test_random_traffic_against_a_model(dut: Dut):
    """Faz acessos aleatórios nas duas regiões e compara com um modelo.

    Loads em toda a faixa e stores só na SDRAM, em poucas linhas que
    se conflitam, com o resultado conferido na memória depois do flush.

    """
    mem = await start(dut)
    rng = Prng(3)
    model: dict[int, int] = {}

    def want(a: int):
        return model.get(a, pattern(a))

    sdram = [SDRAM + 0x100 + 4 * k for k in range(0, 24, 3)]
    sdram += [a + CACHE_BYTES for a in sdram[:5]]
    sdram += [a + 3 * CACHE_BYTES for a in sdram[:3]]
    flash = [FLASH + 0x100 + 4 * k for k in range(0, 24, 5)]
    flash += [a + CACHE_BYTES for a in flash[:4]]
    for _ in range(500):
        if rng.random() < HALF:
            a = rng.choice(sdram)
            data, be = rng.getrandbits(32), rng.choice([0xF, 0x3, 0xC, 0x1])
            await access(dut, a, wr=data, be=be)
            model[a] = merge(want(a), data, be)
        else:
            a = rng.choice(sdram + flash)
            v, _ = await access(dut, a)
            check_equal(v, want(a), f"read of {a:#x}")
    await flush(dut)
    for a, v in model.items():
        check_equal(mem.word(a), v, f"memory at {a:#x}")
    for a in sdram + flash:
        v, _ = await access(dut, a)
        check_equal(v, want(a))
