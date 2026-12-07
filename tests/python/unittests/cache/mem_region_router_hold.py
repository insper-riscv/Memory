"""Testa o mem_region_router com hold_rdata.

O mestre não guarda o dado que leu, então o seu endereço continua
mudando após o fim do pedido. O dado lido continua sendo o da região do
último pedido concluído, até que o próximo conclua.

"""

import cocotb
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.cache.mem_region_router import (
    FLASH,
    SDRAM,
    start,
    word,
)
from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut


async def complete(dut: Dut, addr: int, rd: int = 0, wr: int = 0) -> None:
    """Segura o pedido até o ready, avança um ciclo e o solta.

    Ao contrário do auxiliar de pedido simples, não lê nada antes do
    advance, pois com hold_rdata o dado lido só é o do próprio pedido
    depois dele.

    """
    dut.i_addr.value = addr
    dut.i_rden.value = rd
    dut.i_wren.value = wr
    for _ in range(100):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        if int(dut.o_ready.value) == 1:
            dut.i_advance.value = 1
            await RisingEdge(dut.i_clk)
            await Timer(1, unit="ns")
            dut.i_rden.value = 0
            dut.i_wren.value = 0
            dut.i_advance.value = 0
            return
    raise AssertionError(f"no ready for {addr:#x}")


@cocotb.test()
async def test_flash_data_survives_a_new_address(dut: Dut):
    """Verifica que a palavra da FLASH fica após o endereço sair."""
    await start(dut)
    await complete(dut, FLASH + 0x400, rd=1)
    wanted = word(0x22220000, (FLASH + 0x400) & ~0xF)
    check_equal(int(dut.o_rdata.value), wanted)
    dut.i_addr.value = SDRAM + 0x40
    await Timer(1, unit="ns")
    check_equal(int(dut.o_rdata.value), wanted)


@cocotb.test()
async def test_sdram_data_survives_a_new_address(dut: Dut):
    """Verifica a palavra da SDRAM após o endereço ir à FLASH."""
    await start(dut)
    await complete(dut, SDRAM + 0x80, rd=1)
    wanted = word(0x11110000, (SDRAM + 0x80) & ~0xF)
    check_equal(int(dut.o_rdata.value), wanted)
    dut.i_addr.value = FLASH + 0x10
    await Timer(1, unit="ns")
    check_equal(int(dut.o_rdata.value), wanted)


@cocotb.test()
async def test_an_absorbed_store_leaves_zero(dut: Dut):
    """Verifica que um store absorvido deixa zero como dado."""
    await start(dut)
    await complete(dut, SDRAM + 0x80, rd=1)
    await complete(dut, FLASH + 0x20, wr=1)
    check_equal(int(dut.o_rdata.value), 0)
