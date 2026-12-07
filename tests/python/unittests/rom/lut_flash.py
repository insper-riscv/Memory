"""Testa a lut_flash com MLAB: duas leituras e escrita pela porta B."""

import cocotb

from tests.python.unittests.block_ram.common import cycle
from tests.python.unittests.block_ram.rom import WORDS
from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut


def idle(dut: Dut) -> None:
    """Desliga leitura e escrita, pois a porta A da flash só lê."""
    for port in ("a", "b"):
        getattr(dut, f"i_rden_{port}").value = 0
        getattr(dut, f"i_address_{port}").value = 0
    dut.i_wren_b.value = 0
    dut.i_data_b.value = 0


async def read_b(dut: Dut, address: int) -> int:
    """Lê uma palavra pela porta B."""
    idle(dut)
    dut.i_address_b.value = address
    dut.i_rden_b.value = 1
    await cycle(dut)
    return int(dut.o_q_b.value)


@cocotb.test()
async def both_ports_start_with_the_mif(dut: Dut) -> None:
    """Lê o conteúdo inicial nas duas portas ao mesmo tempo."""
    idle(dut)
    dut.i_rden_a.value = 1
    dut.i_rden_b.value = 1
    for address, word in enumerate(WORDS):
        dut.i_address_a.value = address
        dut.i_address_b.value = 15 - address
        await cycle(dut)
        check_equal(int(dut.o_q_a.value), word, f"porta A em {address}")
        check_equal(int(dut.o_q_b.value), WORDS[15 - address], "porta B")


@cocotb.test()
async def the_loader_write_reaches_the_fetch_port(dut: Dut) -> None:
    """Lê na porta A o que a porta B escreveu, como o carregador."""
    idle(dut)
    dut.i_address_b.value = 9
    dut.i_data_b.value = 0x600DF00D
    dut.i_wren_b.value = 1
    await cycle(dut)
    idle(dut)
    dut.i_address_a.value = 9
    dut.i_rden_a.value = 1
    await cycle(dut)
    check_equal(int(dut.o_q_a.value), 0x600DF00D, "busca")
    check_equal(await read_b(dut, 9), 0x600DF00D, "dado")
