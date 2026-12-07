"""O onchip_ram_port e o ram_chip como sua referência.

O adaptador que põe a block RAM da FPGA atrás do contrato de linha do
lado da memória, com bytes, linhas, a janela e a porta de debug. Os
mesmos testes rodam no ram_chip (generic USE_CHIP), que é a referência
do contrato, então uma diferença entre as duas entradas é uma diferença
de comportamento. A latência é a única coisa não compartilhada e fica no
onchip_ram_latency.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.ram_chip import (
    BASE,
    load,
    store,
    word,
)

WINDOW = 1 << 12  # 4 KB, o SIZE_BYTES das entradas.
DEBUG_CLOCKS = 6  # Clocks que a porta de debug leva para mostrar a palavra.


def drive(dut: Dut, **values: int) -> None:
    """Dirige as portas de entrada nomeadas pelos argumentos."""
    for name, value in values.items():
        getattr(dut, name).value = value


async def clock_edges(dut: Dut, count: int = 1) -> None:
    """Espera count bordas de clock e deixa os sinais assentarem."""
    for _ in range(count):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")


async def advance(dut: Dut) -> None:
    """Deixa o pipeline avançar por uma borda e retira a requisição."""
    drive(dut, i_mem_advance=1)
    await clock_edges(dut)
    drive(dut, i_mem_advance=0, i_rden=0)


async def stall_then_advance(dut: Dut, addr: int, clocks: int):
    """Segura uma leitura por alguns clocks e então avança.

    Devolve (ready, dado durante a espera, dado depois do advance).
    """
    drive(dut, i_addr=addr, i_rden=1)
    await clock_edges(dut, clocks)
    held = (int(dut.o_ready.value), int(dut.o_rdata.value))
    await advance(dut)
    return held[0], held[1], int(dut.o_rdata.value)


async def start(dut: Dut):
    """Inicia o clock e reinicia o DUT."""
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    drive(
        dut,
        i_rst=1,
        i_rden=0,
        i_wren=0,
        i_mem_advance=0,
        i_line=0,
        i_flush=0,
        i_addr=BASE,
        i_wdata=0,
        i_byteena=0xF,
        i_wdata_x=0,
        i_byteena_x=0xFFF,
        i_dbg_word_addr=0,
    )
    await clock_edges(dut, 3)
    drive(dut, i_rst=0)
    await clock_edges(dut, 3)


async def debug_word(dut: Dut, index: int) -> int:
    """Lê uma palavra da memória pela porta de debug."""
    drive(dut, i_dbg_word_addr=index)
    await clock_edges(dut, DEBUG_CLOCKS)
    return int(dut.o_dbg_word_data.value)


@cocotb.test()
async def test_a_word_is_written_and_read_back(dut: Dut):
    """Verifica que a palavra guardada volta, inclusive pelo debug."""
    await start(dut)
    await store(dut, BASE + 0x100, 0xDEADBEEF)
    value, _, _ = await load(dut, BASE + 0x100)
    check_equal(value, 0xDEADBEEF)
    check_equal(await debug_word(dut, 0x100 // 4), 0xDEADBEEF)


@cocotb.test()
async def test_byte_enables_keep_the_other_bytes(dut: Dut):
    """Verifica que só os bytes habilitados mudam, para cada máscara."""
    await start(dut)
    a = BASE + 0x40
    for be in range(16):
        await store(dut, a, 0x11223344)
        await store(dut, a, 0xAABBCCDD, be=be)
        value, _, _ = await load(dut, a)
        expected = 0x11223344
        for b in range(4):
            if (be >> b) & 1:
                mask = 0xFF << (8 * b)
                expected = (expected & ~mask) | (0xAABBCCDD & mask)
        check_equal(value, expected, f"mask {be:04b}")


@cocotb.test()
async def test_a_line_is_written_and_read_back(dut: Dut):
    """Verifica que uma linha escrita e lida move quatro palavras."""
    await start(dut)
    a = BASE + 0x200
    words = [word(a + 4 * i) for i in range(4)]
    await store(
        dut,
        a,
        words[0],
        words_x=words[1] | (words[2] << 32) | (words[3] << 64),
    )
    for i, w in enumerate(words):
        check_equal(await debug_word(dut, 0x200 // 4 + i), w)
    value, extra, _ = await load(dut, a + 8, line=True)
    check_equal(value, words[0], "a line starts at the 16-byte boundary")
    check_equal(extra, words[1] | (words[2] << 32) | (words[3] << 64))


@cocotb.test()
async def test_a_line_write_keeps_the_masked_bytes(dut: Dut):
    """Verifica os byte enables das palavras 1 a 3 de uma linha."""
    await start(dut)
    a = BASE + 0x300
    for i in range(4):
        await store(dut, a + 4 * i, 0xFFFFFFFF)
    dut.i_byteena_x.value = 0x020
    await store(dut, a, 0, words_x=0, be=0x0)
    dut.i_byteena_x.value = 0xFFF
    value, extra, _ = await load(dut, a, line=True)
    check_equal(value, 0xFFFFFFFF)
    check_equal(extra, 0xFFFFFFFF | (0xFFFF00FF << 32) | (0xFFFFFFFF << 64))


@cocotb.test()
async def test_the_read_data_changes_on_advance(dut: Dut):
    """Verifica que o ready se mantém e o dado só muda no advance."""
    await start(dut)
    await store(dut, BASE + 0x10, 0x1111)
    await store(dut, BASE + 0x14, 0x2222)
    first, _, _ = await load(dut, BASE + 0x10)
    check_equal(first, 0x1111)
    ready, held, after = await stall_then_advance(dut, BASE + 0x14, 20)
    check_equal(ready, 1, "ready waits for advance")
    check_equal(held, 0x1111, "the old word until advance")
    check_equal(after, 0x2222)


@cocotb.test()
async def test_outside_the_window_reads_zero_and_drops_stores(dut: Dut):
    """Verifica que a janela termina onde deveria."""
    await start(dut)
    writes = {BASE + WINDOW - 4: 0xAAAA5555, BASE + WINDOW: 0x12345678}
    for addr, value in writes.items():
        await store(dut, addr, value)
    expected = {
        BASE + WINDOW: 0,  # Uma leitura fora da janela dá zero.
        BASE + WINDOW - 4: 0xAAAA5555,  # A última palavra é mantida.
        BASE: 0,  # A escrita fora da janela não deu a volta.
    }
    for addr, want in expected.items():
        value, _, _ = await load(dut, addr)
        check_equal(value, want, f"{addr:#x}")


@cocotb.test()
async def test_the_debug_port_ends_with_the_window(dut: Dut):
    """Verifica que a porta de debug lê zero além da última palavra."""
    await start(dut)
    await store(dut, BASE + WINDOW - 4, 0xCAFE0001)
    check_equal(await debug_word(dut, WINDOW // 4 - 1), 0xCAFE0001)
    check_equal(await debug_word(dut, WINDOW // 4), 0)
    check_equal(await debug_word(dut, 1 << 20), 0)
