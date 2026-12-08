"""Face de leitura dos chips de flash: pedido, handshake e clocks.

Os adaptadores da flash serial e da flash do MAX 10 dão ao SoC a face
do controlador NOR paralelo. O pedido fica nas entradas de endereço,
leitura e linha até o ready subir, o ready se mantém até o advance e
o dado se mantém com ele.
"""

from collections.abc import Callable

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import Prng, check_equal
from tests.python.unittests.clocking import settle, wait_clocks
from tests.python.unittests.dut import Dut

MASK32 = 0xFFFFFFFF
WORD, LINE = 0, 1

Expected = Callable[[Dut, int, int], list[int]]


async def start(dut: Dut, period_ns: int = 10) -> None:
    """Inicia o clock e reseta uma face de leitura sem pedido."""
    cocotb.start_soon(Clock(dut.i_clk, period_ns, unit="ns").start())
    dut.i_rst.value = 1
    dut.i_rden.value = 0
    dut.i_line.value = 0
    dut.i_advance.value = 0
    dut.i_addr.value = 0
    await wait_clocks(dut, 3)
    dut.i_rst.value = 0
    await settle(dut)


async def finish_read(dut: Dut, line: int) -> list[int]:
    """Lê o dado com o ready em cima, confere a retenção e avança.

    Devolve as palavras lidas, uma ou quatro para uma linha.
    """
    check_equal(int(dut.o_busy.value), 0, "busy and ready together")
    words = [int(dut.o_rdata.value)]
    if line:
        x = int(dut.o_rdata_x.value)
        words += [(x >> (32 * i)) & MASK32 for i in range(3)]
    # O dado e o ready se mantêm até o pedido avançar.
    await settle(dut)
    check_equal(int(dut.o_ready.value), 1, "ready has to hold")
    check_equal(int(dut.o_rdata.value), words[0], "data has to hold")
    dut.i_rden.value = 0
    dut.i_advance.value = 1
    await settle(dut)
    dut.i_advance.value = 0
    check_equal(int(dut.o_ready.value), 0, "ready drops on advance")
    return words


async def read(
    dut: Dut, addr: int, line: int, timeout: int = 4000
) -> tuple[list[int], int]:
    """Mantém um pedido até o ready, confere a retenção e avança.

    Devolve as palavras lidas (uma, ou quatro para uma linha) e os
    clocks do pedido até o ready.
    """
    dut.i_addr.value = addr
    dut.i_line.value = line
    dut.i_rden.value = 1
    for clocks in range(1, timeout):
        await settle(dut)
        if int(dut.o_ready.value) == 1:
            return await finish_read(dut, line), clocks
    raise AssertionError(f"no ready for {addr:#x}")


async def command(dut: Dut, op: int, addr: int = 0):
    """Envia um comando durante um clock."""
    dut.i_cmd_valid.value = 1
    dut.i_cmd_op.value = op
    dut.i_cmd_addr.value = addr
    await RisingEdge(dut.i_clk)
    dut.i_cmd_valid.value = 0
    await Timer(1, unit="ns")


def generic(dut: Dut, name: str) -> int:
    """Retorna um generic inteiro do projeto."""
    return int(getattr(dut, name).value)


async def release(dut: Dut) -> None:
    """Solta o pedido e avança um clock."""
    dut.i_rden.value = 0
    dut.i_advance.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_advance.value = 0
    await Timer(1, unit="ns")


def check_zero_answer(dut: Dut, line: int) -> None:
    """Confere a resposta imediata e zerada fora da janela."""
    check_equal(int(dut.o_ready.value), 1, "answers at once")
    check_equal(int(dut.o_rdata.value), 0, "word 0 is zero")
    if line:
        check_equal(int(dut.o_rdata_x.value), 0, "words 1 to 3 are zero")


async def check_lines(dut: Dut, expected: Expected, addrs: tuple[int, ...]):
    """Lê uma linha em cada endereço e confere as palavras."""
    for addr in addrs:
        words, _ = await read(dut, addr, LINE)
        check_equal(words, expected(dut, addr, LINE), f"line {addr:#x}")


async def check_unaligned(dut: Dut, expected: Expected):
    """Confere que o adaptador alinha endereços desalinhados."""
    words, _ = await read(dut, 0x4C, LINE)
    check_equal(words, expected(dut, 0x40, LINE), "unaligned line address")
    words, _ = await read(dut, 0x4E, WORD)
    check_equal(words, expected(dut, 0x4C, WORD), "unaligned word address")


async def check_random(dut: Dut, expected: Expected, seed: int):
    """Lê palavras e linhas em endereços aleatórios e confere."""
    rng = Prng(seed)
    window = generic(dut, "window_bytes")
    for _ in range(24):
        addr = rng.randrange(window)
        line = rng.randrange(2)
        words, _ = await read(dut, addr, line)
        check_equal(words, expected(dut, addr, line), f"{addr:#x} {line}")


def request_outside(dut: Dut, line: int) -> None:
    """Pede uma palavra ou linha logo após o fim da janela."""
    dut.i_addr.value = generic(dut, "window_bytes")
    dut.i_line.value = line
    dut.i_rden.value = 1
