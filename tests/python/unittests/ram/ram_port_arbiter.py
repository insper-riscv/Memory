"""O ram_port_arbiter, com os masters de dados e de instruções.

Os dois masters dividem um chip de RAM. O teste dirige os dois masters e
faz o papel do chip. Ele responde quando o teste manda e muda seu único
registrador de leitura no advance de uma leitura, como os chips de RAM
do repositório.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut

MASTER_INPUTS = (
    "i_a_addr",
    "i_a_rden",
    "i_a_wren",
    "i_a_wdata",
    "i_a_byteena",
    "i_a_line",
    "i_a_wdata_x",
    "i_a_advance",
    "i_b_addr",
    "i_b_rden",
    "i_b_line",
    "i_b_advance",
)


async def tick(dut: Dut) -> None:
    """Avança um clock e deixa a lógica combinacional assentar."""
    await RisingEdge(dut.i_clk)
    await Timer(1, unit="ns")


async def start(dut: Dut) -> None:
    """Inicia o clock, zera toda entrada e reinicia o árbitro."""
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    dut.i_rst.value = 1
    for name in (*MASTER_INPUTS, "i_ready", "i_rdata", "i_rdata_x"):
        getattr(dut, name).value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await tick(dut)


def request(dut: Dut, master: str, addr: int, write: int = 0) -> None:
    """Põe uma requisição do master `a` ou `b` no barramento."""
    getattr(dut, f"i_{master}_addr").value = addr
    if write:
        dut.i_a_wren.value = 1
    else:
        getattr(dut, f"i_{master}_rden").value = 1


async def finish(dut: Dut, master: str, data: int | None) -> None:
    """Responde ao dono, consome o pedido e muda o registrador."""
    dut.i_ready.value = 1
    await Timer(1, unit="ns")
    check_equal(int(getattr(dut, f"o_{master}_ready").value), 1, master)
    getattr(dut, f"i_{master}_advance").value = 1
    await Timer(1, unit="ns")
    check_equal(int(dut.o_advance.value), 1, "advance reaches the chip")
    await RisingEdge(dut.i_clk)
    dut.i_ready.value = 0
    if data is not None:
        dut.i_rdata.value = data
    for suffix in ("advance", "rden"):
        getattr(dut, f"i_{master}_{suffix}").value = 0
    if master == "a":
        dut.i_a_wren.value = 0
    await Timer(1, unit="ns")


def check_chip(dut: Dut, addr: int, rden: int, wren: int) -> None:
    """Verifica a requisição que o chip vê."""
    check_equal(int(dut.o_rden.value), rden, "rden")
    check_equal(int(dut.o_wren.value), wren, "wren")
    if rden or wren:
        check_equal(int(dut.o_addr.value), addr, "addr")


def check_data(dut: Dut, a: int, b: int) -> None:
    """Verifica o dado de leitura que cada master vê."""
    check_equal(int(dut.o_a_rdata.value), a, "data of the data master")
    check_equal(int(dut.o_b_rdata.value), b, "data of the fetch master")


@cocotb.test()
async def test_a_grant_takes_one_clock(dut: Dut):
    """Verifica que o chip vê a requisição um clock após o pedido."""
    await start(dut)
    request(dut, "b", 0x40)
    await Timer(1, unit="ns")
    check_chip(dut, 0, 0, 0)
    await tick(dut)
    check_chip(dut, 0x40, 1, 0)
    await finish(dut, "b", 0x11)


@cocotb.test()
async def test_both_asking_take_turns(dut: Dut):
    """Verifica que o master de dados vai primeiro e depois alternam."""
    await start(dut)
    request(dut, "a", 0x100)
    request(dut, "b", 0x200)
    for turn in range(6):
        master, addr = ("a", 0x100) if turn % 2 == 0 else ("b", 0x200)
        other = "b" if master == "a" else "a"
        await tick(dut)
        check_chip(dut, addr, 1, 0)
        ready = getattr(dut, f"o_{other}_ready")
        check_equal(int(ready.value), 0, "the other waits")
        await finish(dut, master, turn + 1)
        request(dut, master, addr)


@cocotb.test()
async def test_each_master_keeps_its_data(dut: Dut):
    """Verifica que leituras de um master não mudam o do outro."""
    await start(dut)
    request(dut, "a", 0x10)
    await tick(dut)
    check_data(dut, 0, 0)
    await finish(dut, "a", 0xAAAA)
    check_data(dut, 0xAAAA, 0)
    request(dut, "b", 0x20)
    await tick(dut)
    await finish(dut, "b", 0xBBBB)
    check_data(dut, 0xAAAA, 0xBBBB)
    await tick(dut)
    check_data(dut, 0xAAAA, 0xBBBB)


@cocotb.test()
async def test_a_write_keeps_the_read_data(dut: Dut):
    """Verifica que uma escrita chega ao chip sem mudar a leitura."""
    await start(dut)
    request(dut, "a", 0x10)
    await tick(dut)
    await finish(dut, "a", 0xAAAA)
    request(dut, "b", 0x20)
    await tick(dut)
    await finish(dut, "b", 0xBBBB)
    await tick(dut)
    dut.i_a_wdata.value = 0x12345678
    dut.i_a_byteena.value = 0b0110
    request(dut, "a", 0x30, write=1)
    await tick(dut)
    check_chip(dut, 0x30, 0, 1)
    check_equal(int(dut.o_wdata.value), 0x12345678)
    check_equal(int(dut.o_byteena.value), 0b0110)
    await finish(dut, "a", None)
    check_data(dut, 0xAAAA, 0xBBBB)
    await tick(dut)
    check_data(dut, 0xAAAA, 0xBBBB)
