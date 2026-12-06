"""Testa o flash_dual.

Cobre o modelo da FLASH com as duas portas, o chip de leitura na porta A
e a porta de comandos na porta B, sobre um armazenamento de duas portas.

"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

WREN, ERASE, PROGRAM = 1, 2, 3
SIZE = 16384
SECTOR = 4096
PAGE = 256
BASE = 0x20000000
ERASED = 0xFFFFFFFF
MIN_READS = 20


# O armazenamento mantém o conteúdo de um teste para o seguinte, então
# cada teste usa setores que os anteriores não tocaram (o setor 3 só é
# apagado pelo teste que o lê enquanto ele é apagado).
PATTERN = [0xC0DE0000 + i for i in range(PAGE // 4)]
PATTERN_AT = 2 * SECTOR + PAGE


async def start(dut: Dut):
    """Inicia o clock, carrega o armazenamento e reinicia o DUT."""
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    dut.i_rst.value = 1
    for name in ("i_rden", "i_line", "i_advance", "i_cmd_valid", "i_buf_we"):
        getattr(dut, name).value = 0
    dut.i_addr.value = 0
    dut.i_cmd_op.value = 0
    dut.i_cmd_addr.value = 0
    dut.i_buf_widx.value = 0
    dut.i_buf_wdata.value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await RisingEdge(dut.i_clk)


async def read_line(dut: Dut, addr: int, timeout: int = 200):
    """Lê uma linha pela porta A e devolve as suas quatro palavras."""
    dut.i_addr.value = addr
    dut.i_line.value = 1
    dut.i_rden.value = 1
    for _ in range(timeout):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        if int(dut.o_ready.value) == 1:
            x = int(dut.o_rdata_x.value)
            words = [int(dut.o_rdata.value)]
            words += [(x >> (32 * i)) & 0xFFFFFFFF for i in range(3)]
            dut.i_rden.value = 0
            dut.i_advance.value = 1
            await RisingEdge(dut.i_clk)
            dut.i_advance.value = 0
            await Timer(1, unit="ns")
            return words
    raise AssertionError(f"no line for {addr:#x}")


async def command(dut: Dut, op: int, addr: int = 0):
    """Envia um comando por um ciclo."""
    dut.i_cmd_valid.value = 1
    dut.i_cmd_op.value = op
    dut.i_cmd_addr.value = addr
    await RisingEdge(dut.i_clk)
    dut.i_cmd_valid.value = 0
    await Timer(1, unit="ns")


async def wait_idle(dut: Dut, limit: int = 20000):
    """Espera o busy cair."""
    for _ in range(limit):
        if int(dut.o_busy.value) == 0:
            return
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
    raise AssertionError("busy never fell")


async def fill_buffer(dut: Dut, words: list[int]):
    """Escreve as palavras de uma página no buffer."""
    for index in range(PAGE // 4):
        dut.i_buf_we.value = 1
        dut.i_buf_widx.value = index
        dut.i_buf_wdata.value = words[index] if index < len(words) else ERASED
        await RisingEdge(dut.i_clk)
    dut.i_buf_we.value = 0
    await Timer(1, unit="ns")


async def seed(dut: Dut):
    """Apaga o terceiro setor e programa nele uma página conhecida."""
    await command(dut, WREN)
    await command(dut, ERASE, BASE + 2 * SECTOR)
    await wait_idle(dut)
    await fill_buffer(dut, PATTERN)
    await command(dut, WREN)
    await command(dut, PROGRAM, BASE + PATTERN_AT)
    await wait_idle(dut)


@cocotb.test()
async def test_port_a_reads_the_loaded_content(dut: Dut):
    """Verifica que a porta A lê o que o armazenamento guarda."""
    await start(dut)
    check_equal(await read_line(dut, BASE + 0x40), [0] * 4)
    await seed(dut)
    check_equal(await read_line(dut, BASE + PATTERN_AT + 0x10), PATTERN[4:8])
    check_equal(await read_line(dut, BASE + PATTERN_AT - 16), [ERASED] * 4)


@cocotb.test()
async def test_port_a_sees_an_erase_and_a_program(dut: Dut):
    """Verifica que leituras após um comando veem o conteúdo novo."""
    await start(dut)
    await command(dut, WREN)
    await command(dut, ERASE, BASE + SECTOR)
    await wait_idle(dut)
    check_equal(await read_line(dut, BASE + SECTOR + 0x10), [ERASED] * 4)
    data = [0x11111111, 0x22222222, 0x33333333, 0x44444444]
    await fill_buffer(dut, data)
    await command(dut, WREN)
    await command(dut, PROGRAM, BASE + SECTOR + PAGE)
    await wait_idle(dut)
    check_equal(await read_line(dut, BASE + SECTOR + PAGE), data)
    check_equal(await read_line(dut, BASE + SECTOR + PAGE + 16), [ERASED] * 4)
    # O setor anterior não foi tocado.
    check_equal(await read_line(dut, BASE + SECTOR - 16), [0] * 4)


@cocotb.test()
async def test_reads_go_on_while_the_other_port_erases(dut: Dut):
    """Verifica que a porta A lê outro setor durante um apagamento."""
    await start(dut)
    await seed(dut)
    await command(dut, WREN)
    await command(dut, ERASE, BASE)
    reads = 0
    while int(dut.o_busy.value) == 1:
        words = await read_line(dut, BASE + PATTERN_AT + 0x20)
        check_equal(words, PATTERN[8:12])
        reads += 1
    check_true(reads >= MIN_READS, reads)
    check_equal(await read_line(dut, BASE), [ERASED] * 4)


@cocotb.test()
async def test_a_read_in_the_erased_sector_never_mixes_a_word(dut: Dut):
    """Verifica que a palavra lida ao apagar é antiga ou apagada."""
    await start(dut)
    await command(dut, WREN)
    await command(dut, ERASE, BASE + 3 * SECTOR)
    seen_old = seen_new = 0
    while int(dut.o_busy.value) == 1:
        words = await read_line(dut, BASE + 4 * SECTOR - 16)
        for word in words:
            check_true(word in (0, ERASED), hex(word))
            seen_old += word == 0
            seen_new += word == ERASED
    check_true(seen_old > 0 and seen_new > 0, (seen_old, seen_new))


@cocotb.test()
async def test_the_pulse_marks_the_region_of_the_program(dut: Dut):
    """Verifica a região de invalidação de uma programação."""
    await start(dut)
    await fill_buffer(dut, [0])
    await command(dut, WREN)
    await command(dut, PROGRAM, BASE + 3 * PAGE)
    first = last = None
    for _ in range(2000):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        if int(dut.o_inval_valid.value) == 1:
            first = int(dut.o_inval_first.value)
            last = int(dut.o_inval_last.value)
            check_equal(int(dut.o_busy.value), 0)
            break
    check_equal((first, last), (BASE + 3 * PAGE, BASE + 4 * PAGE - 1))
