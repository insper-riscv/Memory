"""Face de leitura dos chips de flash: pedido, handshake e clocks.

Os adaptadores da flash serial e da flash do MAX 10 dão ao SoC a face
do controlador NOR paralelo. O pedido fica nas entradas de endereço,
leitura e linha até o ready subir, o ready se mantém até o advance e
o dado se mantém com ele.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal
from tests.python.unittests.clocking import settle, wait_clocks
from tests.python.unittests.dut import Dut

MASK32 = 0xFFFFFFFF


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
