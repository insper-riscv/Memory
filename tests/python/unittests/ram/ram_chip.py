"""O ram_chip.

O modelo de RAM que faz o papel da SDRAM da placa nas plataformas
simuladas, com as duas portas, bytes, linhas, a janela e o contrato do
bridge (o ready fica alto até o advance e o dado muda no advance).
"""

from collections.abc import Awaitable, Callable

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.clocking import (
    release_reset,
    settle,
    wait_ready,
)
from tests.python.unittests.dut import Dut

BASE = 0x40000000
LATENCY = 8  # O valor padrão do generic.
WINDOW = 1 << 20  # 1 MB.


def word(addr: int) -> int:
    """Devolve uma palavra de dado que depende do endereço."""
    return ((addr * 2654435761) ^ 0x5A5A0000) & 0xFFFFFFFF


def idle_data_port(dut: Dut) -> None:
    """Deixa a porta de dados na base, sem dado a escrever."""
    dut.i_addr.value = BASE
    dut.i_wdata.value = 0
    dut.i_byteena.value = 0xF
    dut.i_wdata_x.value = 0
    dut.i_byteena_x.value = 0xFFF


async def start(dut: Dut):
    """Inicia o clock e reinicia o DUT."""
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    dut.i_rst.value = 1
    for name in ("i_rden", "i_wren", "i_mem_advance", "i_line"):
        getattr(dut, name).value = 0
    dut.i_ins_rden.value = 0
    dut.i_ins_advance.value = 0
    dut.i_ins_line.value = 0
    idle_data_port(dut)
    dut.i_dbg_word_addr.value = 0
    await release_reset(dut)


async def finish(dut: Dut, addr: int, timeout: int = 100):
    """Segura o acesso da porta de dados até o ready e então avança.

    Devolve (palavra 0, palavras 1 a 3, clocks até o ready).
    """
    dut.i_addr.value = addr
    n = await wait_ready(dut, addr, timeout)
    dut.i_mem_advance.value = 1
    await settle(dut)
    # O dado do acesso aparece na borda do advance.
    result = (int(dut.o_rdata.value), int(dut.o_rdata_x.value), n)
    dut.i_mem_advance.value = 0
    dut.i_rden.value = 0
    dut.i_wren.value = 0
    dut.i_line.value = 0
    return result


async def load(dut: Dut, addr: int, line: bool = False):
    """Lê uma palavra, ou uma linha, pela porta de dados."""
    dut.i_line.value = int(line)
    dut.i_rden.value = 1
    return await finish(dut, addr)


async def store(
    dut: Dut,
    addr: int,
    value: int,
    be: int = 0xF,
    words_x: int | None = None,
):
    """Escreve uma palavra, ou uma linha com words_x preenchido.

    O words_x guarda as palavras 1 a 3 da linha.
    """
    dut.i_line.value = int(words_x is not None)
    dut.i_wdata.value = value
    dut.i_byteena.value = be
    dut.i_wdata_x.value = words_x or 0
    dut.i_wren.value = 1
    return await finish(dut, addr)


async def instruction(
    dut: Dut, addr: int, line: bool = False, timeout: int = 100
):
    """Faz um acesso da porta de instruções.

    Devolve (palavra 0, palavras 1 a 3, clocks até o ready).
    """
    dut.i_ins_addr.value = addr
    dut.i_ins_line.value = int(line)
    dut.i_ins_rden.value = 1
    for n in range(1, timeout):
        await settle(dut)
        if int(dut.o_ins_ready.value) == 1:
            dut.i_ins_advance.value = 1
            await settle(dut)
            result = (
                int(dut.o_ins_rdata.value),
                int(dut.o_ins_rdata_x.value),
                n,
            )
            dut.i_ins_advance.value = 0
            dut.i_ins_rden.value = 0
            dut.i_ins_line.value = 0
            return result
    raise AssertionError(f"no ready for {addr:#x}")


async def debug_word(dut: Dut, index: int) -> int:
    """Lê uma palavra do chip pela porta de debug."""
    dut.i_dbg_word_addr.value = index
    await settle(dut)
    return int(dut.o_dbg_word_data.value)


@cocotb.test()
async def test_a_word_is_written_and_read_back(dut: Dut):
    """Verifica que uma palavra guardada volta e leva a latência."""
    await start(dut)
    _, _, waited = await store(dut, BASE + 0x100, 0xDEADBEEF)
    check_true(waited >= LATENCY, f"the store took only {waited} clocks")
    value, _, waited = await load(dut, BASE + 0x100)
    check_equal(value, 0xDEADBEEF)
    check_true(waited >= LATENCY, f"the load took only {waited} clocks")
    check_equal(await debug_word(dut, 0x100 // 4), 0xDEADBEEF)


@cocotb.test()
async def test_byte_enables_keep_the_other_bytes(dut: Dut):
    """Verifica que só os bytes habilitados mudam."""
    await start(dut)
    a = BASE + 0x40
    await store(dut, a, 0x11223344)
    await store(dut, a, 0xAABBCCDD, be=0b0101)
    value, _, _ = await load(dut, a)
    check_equal(value, 0x11BB33DD)


@cocotb.test()
async def test_a_line_is_written_and_read_back(dut: Dut):
    """Verifica que uma linha escrita e lida move quatro palavras."""
    await start(dut)
    await line_roundtrip(
        dut, BASE + 0x200, (BASE + 0x200) // 4 % (1 << 18), debug_word
    )


@cocotb.test()
async def test_the_read_data_changes_on_advance(dut: Dut):
    """Verifica que o ready se mantém e o dado só muda no advance."""
    await start(dut)
    await prime_two_words(dut)
    dut.i_addr.value = BASE + 0x14
    dut.i_rden.value = 1
    for _ in range(LATENCY + 3):
        await RisingEdge(dut.i_clk)
    await Timer(1, unit="ns")
    check_equal(int(dut.o_ready.value), 1, "ready waits for advance")
    check_equal(int(dut.o_rdata.value), 0x1111, "the old word until advance")
    dut.i_mem_advance.value = 1
    await settle(dut)
    dut.i_mem_advance.value = 0
    dut.i_rden.value = 0
    check_equal(int(dut.o_rdata.value), 0x2222)


@cocotb.test()
async def test_the_instruction_port_sees_the_stores_of_the_data_port(
    dut: Dut,
):
    """Verifica que um store é buscado, como linha e como palavra."""
    await start(dut)
    a = BASE + 0x300
    for i in range(4):
        await store(dut, a + 4 * i, word(a + 4 * i))
    value, _, _ = await instruction(dut, a + 4)
    check_equal(value, word(a + 4))
    value, extra, _ = await instruction(dut, a, line=True)
    check_equal(value, word(a))
    check_equal(
        extra,
        word(a + 4) | (word(a + 8) << 32) | (word(a + 12) << 64),
    )


@cocotb.test()
async def test_outside_the_window_reads_zero_and_drops_stores(dut: Dut):
    """Verifica que a janela de 1 MB termina onde deveria."""
    await start(dut)
    inside = BASE + WINDOW - 4
    outside = BASE + WINDOW
    await store(dut, inside, 0xAAAA5555)
    await store(dut, outside, 0x12345678)
    value, _, _ = await load(dut, outside)
    check_equal(value, 0, "a read outside the window is zero")
    value, _, _ = await load(dut, inside)
    check_equal(value, 0xAAAA5555, "the last word of the window is kept")
    value, _, _ = await load(dut, BASE)
    check_equal(value, 0, "the store outside did not wrap around")


async def line_roundtrip(
    dut: Dut,
    addr: int,
    first_word: int,
    debug: Callable[[Dut, int], Awaitable[int]],
):
    """Escreve uma linha, confere o chip e lê a linha de volta.

    O ``first_word`` é o índice, na memória de depuração, da primeira
    palavra da linha.
    """
    words = [word(addr + 4 * i) for i in range(4)]
    await store(
        dut,
        addr,
        words[0],
        words_x=words[1] | (words[2] << 32) | (words[3] << 64),
    )
    for i, w in enumerate(words):
        check_equal(await debug(dut, first_word + i), w)
    value, extra, _ = await load(dut, addr + 8, line=True)
    check_equal(value, words[0], "a line starts at the 16-byte boundary")
    check_equal(extra, words[1] | (words[2] << 32) | (words[3] << 64))


OFFSET = 8 * 1024  # A base_kib igual a 8 dos testes de deslocamento.


async def check_offset_base(
    dut: Dut, debug: Callable[[Dut, int], Awaitable[int]]
):
    """Confere que a primeira palavra da memória é a palavra da base."""
    await store(dut, BASE + OFFSET, 0x11112222)
    value, _, _ = await load(dut, BASE + OFFSET)
    check_equal(value, 0x11112222)
    check_equal(await debug(dut, 0), 0x11112222)


async def check_offset_outside(dut: Dut, window: int):
    """Confere a palavra antes da base e a seguinte ao fim, zero."""
    first = BASE + OFFSET
    await store(dut, first, 0xAAAA0001)
    await store(dut, first - 4, 0xBBBB0002)
    await store(dut, first + window, 0xCCCC0003)
    value, _, _ = await load(dut, first - 4)
    check_equal(value, 0, "the word before the base is outside")
    value, _, _ = await load(dut, first + window)
    check_equal(value, 0, "the word after the end is outside")
    value, _, _ = await load(dut, first)
    check_equal(value, 0xAAAA0001, "the stores outside did not wrap around")


async def prime_two_words(dut: Dut):
    """Escreve duas palavras e lê a primeira."""
    await store(dut, BASE + 0x10, 0x1111)
    await store(dut, BASE + 0x14, 0x2222)
    first, _, _ = await load(dut, BASE + 0x10)
    check_equal(first, 0x1111)
