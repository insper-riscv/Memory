"""O controlador da SDRAM contra o modelo do chip.

O testbench faz o papel do requisitante. Ele preenche o barramento de
requisição, inverte o toggle de requisição e espera o toggle de
acknowledge. O modelo do chip falha a simulação em qualquer regra de
chip quebrada (tempos, ordem de comandos, sequência de energização,
intervalo de refresh), então uma execução aprovada também prova que o
controlador obedece ao chip. Os testes comparam o que o controlador lê
com uma cópia da memória em Python e com o conteúdo guardado no modelo.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Timer

from tests.python.unittests.checks import Prng, check_equal, check_true
from tests.python.unittests.clocking import settle, wait_clocks
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.sdram_helpers import (
    last_word,
    mem_ns,
    merge,
)

TIMEOUT = 200  # Ciclos de clock que um acknowledge pode levar.
INIT_TIMEOUT = 40_000  # Ciclos de clock da espera da energização, com margem.
LINE = 4  # Palavras em uma linha.
ALL = 0xF
MIN_REFRESHES = 8  # A sequência de energização sozinha emite oito.
REFRESHES_IN_TRAFFIC = 2  # Refreshes durante o tráfego sustentado.
LINE_WRITE = 2  # A escolha de uma escrita de linha no tráfego aleatório.
SEED = 7
RANDOM_ACCESSES = 60


def _set(dut: Dut, **values: int) -> None:
    """Dirige as entradas nomeadas do design."""
    for name, value in values.items():
        getattr(dut, name).value = value


async def start(dut: Dut) -> None:
    """Inicia o clock, reinicia e espera a sequência de energização."""
    cocotb.start_soon(Clock(dut.i_clk, mem_ns(dut), unit="ns").start())
    _set(dut, i_req_tog=0, i_we=0, i_addr=0, i_wdata=0, i_be=0, i_line=0)
    _set(dut, i_wdata_x=0, i_be_x=0, i_dbg_word_addr=0, i_rst=1)
    await wait_clocks(dut, 4)
    dut.i_rst.value = 0
    for _ in range(INIT_TIMEOUT):
        await settle(dut)
        if int(dut.o_init_done.value) and int(dut.o_dbg_init_ok.value):
            return
    raise AssertionError("the controller never finished its power-up")


async def request(dut: Dut, tog: int) -> int:
    """Inverte o toggle de requisição e espera o acknowledge.

    Devolve os ciclos de clock que o controlador levou.
    """
    dut.i_req_tog.value = tog
    for cycles in range(1, TIMEOUT):
        await settle(dut)
        if int(dut.o_ack_tog.value) == tog:
            return cycles
    raise AssertionError("the acknowledge never came")


class Requester:
    """O lado de requisição do controlador, com uma cópia da memória.

    Guarda o design e o toggle de requisição.
    """

    def __init__(self, dut: Dut) -> None:
        """Inicializa Requester."""
        self.dut = dut
        self.tog = 0
        self.cycles = 0  # clock cycles of the last access
        self.memory: dict[int, int] = {}

    async def word(
        self, we: bool, addr: int, wdata: int = 0, be: int = ALL
    ) -> int:
        """Move uma palavra e devolve a palavra lida."""
        dut = self.dut
        dut.i_we.value = int(we)
        dut.i_addr.value = addr
        dut.i_wdata.value = wdata
        dut.i_be.value = be
        dut.i_line.value = 0
        self.tog ^= 1
        self.cycles = await request(dut, self.tog)
        if we:
            old = self.memory.get(addr, 0)
            self.memory[addr] = merge(old, wdata, be)
        return int(dut.o_rdata.value)

    async def line(
        self, we: bool, addr: int, words: list[int] | None = None
    ) -> list[int]:
        """Move uma linha de quatro palavras e devolve o que leu."""
        dut = self.dut
        words = words or [0] * LINE
        dut.i_we.value = int(we)
        dut.i_addr.value = addr
        dut.i_wdata.value = words[0]
        dut.i_be.value = ALL
        dut.i_wdata_x.value = words[1] | (words[2] << 32) | (words[3] << 64)
        dut.i_be_x.value = 0xFFF
        dut.i_line.value = 1
        self.tog ^= 1
        self.cycles = await request(dut, self.tog)
        dut.i_line.value = 0
        if we:
            base = addr & ~3
            for i, value in enumerate(words):
                self.memory[base + i] = value
        extra = int(dut.o_rdata_x.value)
        return [int(dut.o_rdata.value), *_split(extra)]


def _split(value: int) -> list[int]:
    """Separa as três palavras extras de uma linha, da mais baixa."""
    return [(value >> (32 * i)) & 0xFFFFFFFF for i in range(3)]


async def model_word(dut: Dut, word: int) -> int:
    """Devolve a palavra como guardada no modelo do chip."""
    dut.i_dbg_word_addr.value = word
    await wait_clocks(dut, 3)
    await Timer(1, unit="ns")
    return int(dut.o_dbg_word_data.value)


@cocotb.test()
async def test_power_up(dut: Dut):
    """Verifica a energização e o recebimento dos refreshes."""
    await start(dut)
    check_equal(int(dut.o_dbg_init_ok.value), 1)
    check_true(int(dut.o_dbg_refreshes.value) >= MIN_REFRESHES)


@cocotb.test()
async def test_word_write_then_read(dut: Dut):
    """Verifica que a palavra escrita volta e fica no chip."""
    await start(dut)
    req = Requester(dut)
    await req.word(True, 0x123456, 0xCAFEBABE)
    check_equal(await req.word(False, 0x123456), 0xCAFEBABE)
    check_equal(await model_word(dut, 0x123456), 0xCAFEBABE)


@cocotb.test()
async def test_byte_enables(dut: Dut):
    """Verifica que cada máscara escreve só os bytes habilitados."""
    await start(dut)
    req = Requester(dut)
    for be in range(16):
        word = 0x000100 + be
        await req.word(True, word, 0x11223344)
        await req.word(True, word, 0xA5B6C7D8, be)
        got = await req.word(False, word)
        want = merge(0x11223344, 0xA5B6C7D8, be)
        check_equal(got, want, f"be={be:04b}: 0x{got:08X} != 0x{want:08X}")


@cocotb.test()
async def test_address_decode(dut: Dut):
    """Verifica que bancos, rows e colunas distintos ficam separados."""
    await start(dut)
    req = Requester(dut)
    words = [0, 1, 0x1FF, 0x200, 0x400, 0x600, 0x800, 0x7FFFF, last_word(dut)]
    for i, word in enumerate(words):
        await req.word(True, word, (0x9E3779B1 * (i + 1)) & 0xFFFFFFFF)
    for word in words:
        got = await req.word(False, word)
        check_equal(got, req.memory[word], f"word 0x{word:06X}")
        check_equal(await model_word(dut, word), req.memory[word])


@cocotb.test()
async def test_line_write_then_read(dut: Dut):
    """Verifica que uma linha move quatro palavras de uma vez.

    O acesso parte do endereço alinhado.
    """
    await start(dut)
    req = Requester(dut)
    words = [0x01020304, 0x05060708, 0x090A0B0C, 0x0D0E0F10]
    await req.line(True, 0x002000, words)
    check_equal(await req.line(False, 0x002000), words)
    check_equal(await req.line(False, 0x002002), words, "low bits ignored")
    for i, word in enumerate(words):
        check_equal(await model_word(dut, 0x002000 + i), word)


@cocotb.test()
async def test_line_and_word_accesses_agree(dut: Dut):
    """Verifica a escrita por palavra e a leitura por linha.

    Vale também o inverso.
    """
    await start(dut)
    req = Requester(dut)
    for i in range(LINE):
        await req.word(True, 0x003000 + i, 0xA0000000 + i)
    check_equal(
        await req.line(False, 0x003000), [0xA0000000 + i for i in range(LINE)]
    )
    await req.line(True, 0x003100, [0xB0000000 + i for i in range(LINE)])
    for i in range(LINE):
        check_equal(await req.word(False, 0x003100 + i), 0xB0000000 + i)


@cocotb.test()
async def test_refresh_runs_between_accesses(dut: Dut):
    """Verifica refreshes durante o tráfego sustentado de linhas."""
    await start(dut)
    req = Requester(dut)
    before = int(dut.o_dbg_refreshes.value)
    words = [0xC0DE0000 + i for i in range(LINE)]
    for n in range(400):
        base = 0x004000 + 4 * (n % 8)
        await req.line(True, base, words)
        check_equal(await req.line(False, base), words, f"line {n}")
    after = int(dut.o_dbg_refreshes.value)
    check_true(
        after - before >= REFRESHES_IN_TRAFFIC,
        f"refreshes {before} -> {after}",
    )


async def random_access(req: Requester, rng: Prng) -> None:
    """Faz um acesso aleatório e confere o que uma leitura devolve."""
    await random_op(req, rng, 0x005000 + rng.randrange(64))


async def random_op(req: Requester, rng: Prng, word: int) -> None:
    """Faz um acesso aleatório à palavra e confere a leitura."""
    choice = rng.randrange(4)
    if choice == 0:
        await req.word(True, word, rng.getrandbits(32), rng.randrange(16))
    elif choice == 1:
        got = await req.word(False, word)
        check_equal(got, req.memory.get(word, 0), f"word 0x{word:06X}")
    elif choice == LINE_WRITE:
        await req.line(True, word, [rng.getrandbits(32) for _ in range(LINE)])
    else:
        base = word & ~3
        want = [req.memory.get(base + i, 0) for i in range(LINE)]
        check_equal(await req.line(False, base), want, f"0x{base:06X}")


@cocotb.test()
async def test_random_traffic(dut: Dut):
    """Verifica que o tráfego misto bate com uma cópia da memória."""
    await start(dut)
    req = Requester(dut)
    rng = Prng(SEED)
    for _ in range(RANDOM_ACCESSES):
        await random_access(req, rng)
    for word, value in req.memory.items():
        check_equal(await model_word(dut, word), value, f"0x{word:06X}")
