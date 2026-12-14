"""Carregador da memória de instruções.

Um host reescreve a única cópia das instruções pelos registradores de
dados JTAG, só com o core parado, e a busca de instrução e a porta de
dados do estágio MEM leem essa mesma cópia.

O testbench faz o papel da instância Virtual JTAG: gera o clock JTAG, o
dado de entrada e os flags de estado (captura, deslocamento, update)
como a instância faz, com um registrador CMD de 64 bits selecionado
pela instrução 1 e um registrador STREAM selecionado pela instrução 2
(veja flash_jtag_core).

"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut
from tests.python.unittests.jtag import load_ir, shift_dr, tck

IF_NS = 10  # Clock da porta de busca de instrução.
MEM_NS = 10  # Clock da porta MEM e do carregador.
SLOW_MEM_NS = 4000  # Clock do carregador mais lento que o fluxo de palavras.
IR_CMD, IR_STREAM = 1, 2
OP_NOP, OP_HALT, OP_RUN, OP_WRITE, OP_READ, OP_SUMMARY, OP_CURSOR = range(7)
BUSY, HALTED, REFUSED, OVERRUN = 1, 2, 4, 8
INIT_WORDS = 10  # Palavras do arquivo de que a memória parte.
WORD_MASK = 0xFFFFFFFF
PATTERN = 0x9E3779B1  # Multiplicador que espalha as palavras de teste.


def word_at(index: int) -> int:
    """Retorna a palavra de teste guardada em um índice."""
    return (index * PATTERN + 0x1234) & WORD_MASK


async def command(dut: Dut, op: int, addr: int = 0, data: int = 0):
    """Desloca um comando para o registrador CMD.

    Retorna (status, endereço da palavra, dado) do comando anterior.

    """
    value = (op << 60) | ((addr & 0xFFFFFF) << 32) | (data & WORD_MASK)
    out = await shift_dr(dut, 64, value)
    return out >> 56, (out >> 32) & 0xFFFFFF, out & WORD_MASK


async def settle(dut: Dut):
    """Desloca comandos NOP até o comando anterior terminar.

    Retorna seu (status, endereço da palavra, dado).

    """
    status = 0
    for _ in range(200):
        status, word, data = await command(dut, OP_NOP)
        if not status & BUSY:
            return status, word, data
    raise AssertionError(f"the command never finished (status {status:#x})")


async def start(dut: Dut, mem_ns: int = MEM_NS):
    """Inicia os clocks, reinicia o carregador e seleciona CMD."""
    dut.i_rst.value = 1
    dut.i_if_address.value = 0
    dut.i_if_rden.value = 1
    dut.i_mem_address.value = 0
    dut.i_mem_rden.value = 1
    dut.i_jtag_tdi.value = 0
    cocotb.start_soon(Clock(dut.i_clk_if, IF_NS, unit="ns").start())
    cocotb.start_soon(Clock(dut.i_clk_mem, mem_ns, unit="ns").start())
    for _ in range(4):
        await RisingEdge(dut.i_clk_mem)
    dut.i_rst.value = 0
    await load_ir(dut, IR_CMD)
    await settle(dut)


async def stored(dut: Dut, index: int) -> int:
    """Retorna a palavra do modelo de memória."""
    return int(dut.inst_flash.mem[index].value)


async def read_if(dut: Dut, index: int) -> int:
    """Lê uma palavra pela porta de busca de instrução (porta A)."""
    dut.i_if_address.value = index
    await RisingEdge(dut.i_clk_if)
    await Timer(1, unit="ns")
    await RisingEdge(dut.i_clk_if)
    await Timer(1, unit="ns")
    return int(dut.o_if_q.value)


async def read_mem(dut: Dut, index: int) -> int:
    """Lê uma palavra pela porta de dados do estágio MEM (porta B)."""
    dut.i_mem_address.value = index
    await RisingEdge(dut.i_clk_mem)
    await Timer(1, unit="ns")
    await RisingEdge(dut.i_clk_mem)
    await Timer(1, unit="ns")
    return int(dut.o_mem_q.value)


async def stream(dut: Dut, words: list[int], delay: int = 0) -> None:
    """Desloca as palavras para o STREAM em uma só varredura.

    A varredura começa com o bit de início. Um atraso modela o hub do
    Virtual JTAG, que desloca o dado esse número de clocks depois que
    os flags de estado sobem.

    """
    await load_ir(dut, IR_STREAM)
    value = 0
    for i, word in enumerate(words):
        value |= word << (32 * i)
    value = ((value << 1) | 1) << delay
    await shift_dr(dut, 32 * len(words) + 1 + delay, value)
    await load_ir(dut, IR_CMD)
    await settle(dut)


@cocotb.test()
async def test_both_ports_read_the_same_copy(dut: Dut):
    """Verifica que a busca e a porta MEM veem o mesmo arquivo."""
    await start(dut)
    for index in range(INIT_WORDS):
        want = await stored(dut, index)
        check_equal(await read_if(dut, index), want, "port A")
        check_equal(await read_mem(dut, index), want, "port B")
    check_equal(int(dut.o_halt.value), 0, "the core must start running")


@cocotb.test()
async def test_write_and_read_back_with_the_core_halted(dut: Dut):
    """Verifica que as palavras escritas pelo host voltam na leitura."""
    await start(dut)
    await command(dut, OP_HALT)
    status, _, _ = await settle(dut)
    check_true(status & HALTED, f"not halted (status {status:#x})")
    check_equal(int(dut.o_halt.value), 1)
    words = {0: 0x11111111, 1: 0x22222222, 0x2A5: 0xCAFEBABE, 1023: 0xDEADBEEF}
    for index, value in words.items():
        await command(dut, OP_WRITE, index, value)
        await settle(dut)
    for index, value in words.items():
        check_equal(await stored(dut, index), value, f"word {index}")
        await command(dut, OP_READ, index)
        _, word, data = await settle(dut)
        check_equal(word, index)
        check_equal(data, value, f"read back of word {index}")
    await command(dut, OP_RUN)
    status, _, _ = await settle(dut)
    check_true(not status & HALTED)
    check_equal(int(dut.o_halt.value), 0)
    for index, value in words.items():
        check_equal(await read_if(dut, index), value, "port A")
        check_equal(await read_mem(dut, index), value, "port B")


@cocotb.test()
async def test_nothing_is_written_with_the_core_running(dut: Dut):
    """Verifica que escrever com o core rodando nada altera."""
    await start(dut)
    before = [await stored(dut, i) for i in range(INIT_WORDS)]
    status = 0
    for index in range(INIT_WORDS):
        await command(dut, OP_WRITE, index, 0xA5A5A5A5)
        status, _, _ = await settle(dut)
    check_true(status & REFUSED, f"not reported (status {status:#x})")
    check_equal([await stored(dut, i) for i in range(INIT_WORDS)], before)
    await stream(dut, [0xFFFFFFFF] * 4)
    check_equal([await stored(dut, i) for i in range(INIT_WORDS)], before)
    await command(dut, OP_READ, 3)
    status, _, _ = await settle(dut)
    check_true(status & REFUSED)
    await command(dut, OP_HALT)
    status, _, _ = await settle(dut)
    check_true(not status & REFUSED, "a halt clears the refusals")


@cocotb.test()
async def test_the_stream_writes_from_the_cursor(dut: Dut):
    """Verifica que uma varredura de N palavras grava N seguidas."""
    await start(dut)
    await command(dut, OP_HALT)
    await settle(dut)
    count = 200
    words = [word_at(i) for i in range(count)]
    await command(dut, OP_CURSOR, 0x40)
    await settle(dut)
    await stream(dut, words)
    for i in (0, 1, 31, 32, 33, 100, count - 1):
        check_equal(await stored(dut, 0x40 + i), words[i], f"word {i}")
    check_equal(await stored(dut, 0x40 + count), 0, "word after the image")
    check_equal(await stored(dut, 0x40 - 1), 0, "word before the image")
    # Uma segunda varredura continua de onde a primeira parou.
    await stream(dut, [0x600DF00D])
    check_equal(await stored(dut, 0x40 + count), 0x600DF00D)
    # Uma escrita explícita move o cursor para depois de si mesma.
    await command(dut, OP_WRITE, 0x300, 0x0BADCAFE)
    await settle(dut)
    await stream(dut, [0xFEEDFACE])
    check_equal(await stored(dut, 0x301), 0xFEEDFACE)


@cocotb.test()
async def test_the_stream_does_not_depend_on_the_hub_delay(dut: Dut):
    """Verifica que clocks antes do bit de início não movem palavras."""
    await start(dut)
    await command(dut, OP_HALT)
    await settle(dut)
    words = [word_at(i) for i in range(40)]
    for delay in (0, 1, 7, 31, 33):
        await command(dut, OP_CURSOR, 0x80)
        await settle(dut)
        await stream(dut, words, delay)
        for i in (0, 1, 31, 32, 39):
            check_equal(
                await stored(dut, 0x80 + i), words[i], f"{delay}: word {i}"
            )
        await command(dut, OP_WRITE, 0x80, 0)
        await settle(dut)


@cocotb.test()
async def test_the_summary_tells_a_lost_or_misplaced_word(dut: Dut):
    """Verifica que a soma e a contagem seguem as palavras escritas."""
    await start(dut)
    await command(dut, OP_HALT)
    await settle(dut)
    count = 64
    words = [word_at(i) for i in range(count)]
    await command(dut, OP_CURSOR, 7)
    await settle(dut)
    await stream(dut, words)
    await command(dut, OP_SUMMARY)
    _, written, total = await settle(dut)
    check_equal(written, count)
    want = sum(w + 7 + i for i, w in enumerate(words)) & WORD_MASK
    check_equal(total, want, "checksum")
    await command(dut, OP_HALT)
    await command(dut, OP_SUMMARY)
    _, written, total = await settle(dut)
    check_equal((written, total), (0, 0), "a halt clears the summary")


@cocotb.test()
async def test_a_word_faster_than_the_loader_is_reported(dut: Dut):
    """Verifica que um fluxo mais rápido que o carregador perde."""
    await start(dut, mem_ns=SLOW_MEM_NS)
    await command(dut, OP_HALT)
    for _ in range(20):
        await settle(dut)
    await stream(dut, [word_at(i) for i in range(8)])
    status, _, _ = await command(dut, OP_NOP)
    status, _, _ = await settle(dut)
    check_true(status & OVERRUN, f"not reported (status {status:#x})")


@cocotb.test()
async def test_the_mem_port_is_the_cores_until_the_halt(dut: Dut):
    """Verifica que o endereço MEM chega à memória até o core parar."""
    await start(dut)
    for index in (1, 2, 3):
        check_equal(await read_mem(dut, index), await stored(dut, index))
    before = await stored(dut, 2)
    await command(dut, OP_HALT)
    await settle(dut)
    await command(dut, OP_WRITE, 5, 0x55555555)
    await settle(dut)
    # Com o core parado o endereço da porta MEM é ignorado e vale o do
    # carregador.
    dut.i_mem_address.value = 2
    await tck(dut)
    check_equal(await stored(dut, 2), before, "the MEM address wrote")
    check_equal(await stored(dut, 5), 0x55555555)
