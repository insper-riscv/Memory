"""lut_ram com duas leituras e escrita pela porta B."""

import cocotb

from tests.python.unittests.block_ram.common import (
    cycle,
    drive_read,
    read_both_ports,
    write_b,
)
from tests.python.unittests.block_ram.rom import WORDS
from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut


@cocotb.test()
async def both_ports_read_the_mif(dut: Dut) -> None:
    """Leia o conteúdo inicial nas duas portas ao mesmo tempo."""
    await read_both_ports(dut, WORDS)


@cocotb.test()
async def port_b_writes_what_both_read(dut: Dut) -> None:
    """Leia nas duas portas o que a porta B escreveu."""
    await write_b(dut, 9, 0x600DF00D)
    drive_read(dut, "a", 9)
    drive_read(dut, "b", 9)
    await cycle(dut)
    check_equal(int(dut.o_q_a.value), 0x600DF00D)
    check_equal(int(dut.o_q_b.value), 0x600DF00D)
