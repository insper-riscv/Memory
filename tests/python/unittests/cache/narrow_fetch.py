"""Testa a icache e o ifetch_bridge com o endereço físico estreito.

O pedido à memória tem de levar o endereço que o núcleo usou, sem cortar
bit algum, com 14 bits (abaixo da janela pedida) e com 28 bits (acima
dela, com a base da região nos bits de cima).

"""

import cocotb
from cocotb.triggers import RisingEdge

from tests.python.unittests.cache.fetch_port import fetch
from tests.python.unittests.cache.line_memory import LineMemory, word
from tests.python.unittests.cache.narrow_map import NarrowMap, narrow_map
from tests.python.unittests.checks import check_equal
from tests.python.unittests.clocking import wait_clocks
from tests.python.unittests.dut import Dut
from tests.python.unittests.startup import fetch_idle, reset

SWEEP = 270  # Ciclos da varredura que zera a validade de 256 linhas


async def start(dut: Dut) -> tuple[LineMemory, NarrowMap]:
    """Inicia o clock, reinicia o DUT e liga o modelo de memória."""
    area = narrow_map(dut)
    clocks = [dut.i_clk_cpu] if hasattr(dut, "i_clk_cpu") else []
    await reset(dut, fetch_idle(area.data), also=clocks)
    memory = LineMemory(dut)
    cocotb.start_soon(memory.run())
    dut.i_sel.value = 0
    await wait_clocks(dut, SWEEP)
    dut.i_sel.value = 1
    return memory, area


async def check_fetch(dut: Dut, addr: int, version: int = 0) -> None:
    """Busca um endereço e confere a palavra."""
    data, _ = await fetch(dut, addr)
    check_equal(data, word(addr, version), f"{addr:#x}")


@cocotb.test()
async def test_requests_keep_every_address_bit(dut: Dut) -> None:
    """Verifica que nenhum bit do endereço se perde no pedido."""
    memory, area = await start(dut)
    top = (1 << area.width) - 16
    # Os dois do meio diferem só no bit mais alto da região de dados.
    high = area.data | (1 << (area.width - 1 if area.width == 14 else 24))
    addrs = (area.instr + 0x20, area.data + 0x230, high + 0x230)
    for addr in addrs:
        await check_fetch(dut, addr)
    check_equal(memory.requests, [a & ~0xF for a in addrs])
    if area.width == 14:
        await check_fetch(dut, top)
        check_equal(memory.requests[-1], top)


@cocotb.test()
async def test_invalidate_refetches_a_narrow_address(dut: Dut) -> None:
    """Verifica o fence.i num endereço estreito."""
    memory, area = await start(dut)
    addr = area.data + 0x1F0
    await check_fetch(dut, addr)
    memory.version = 1
    dut.i_invalidate.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_invalidate.value = 0
    await check_fetch(dut, addr, 1)
