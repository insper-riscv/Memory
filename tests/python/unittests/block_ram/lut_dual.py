"""lut_ram com duas leituras e escrita pela porta B."""

import cocotb

from tests.python.unittests.block_ram.common import cycle, idle
from tests.python.unittests.block_ram.rom import WORDS
from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut


@cocotb.test()
async def both_ports_read_the_mif(dut: Dut) -> None:
    """Leia o conteúdo inicial nas duas portas ao mesmo tempo."""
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
async def port_b_writes_what_both_read(dut: Dut) -> None:
    """Leia nas duas portas o que a porta B escreveu."""
    idle(dut)
    dut.i_address_b.value = 9
    dut.i_data_b.value = 0x600DF00D
    dut.i_wren_b.value = 1
    await cycle(dut)
    idle(dut)
    dut.i_address_a.value = 9
    dut.i_address_b.value = 9
    dut.i_rden_a.value = 1
    dut.i_rden_b.value = 1
    await cycle(dut)
    check_equal(int(dut.o_q_a.value), 0x600DF00D)
    check_equal(int(dut.o_q_b.value), 0x600DF00D)
