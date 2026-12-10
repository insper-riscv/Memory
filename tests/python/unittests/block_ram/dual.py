"""block_ram de duas portas sem conteúdo inicial, a sram_2rw."""

import cocotb

from tests.python.unittests.block_ram.common import (
    cycle,
    drive_read,
    drive_write_b,
    idle,
)
from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut


@cocotb.test()
async def each_port_sees_the_other(dut: Dut) -> None:
    """Leia numa porta o que a outra escreveu."""
    idle(dut)
    dut.i_address_a.value = 2
    dut.i_data_a.value = 0x0BADC0DE
    dut.i_wren_a.value = 1
    drive_write_b(dut, 9, 0x600DF00D)
    await cycle(dut)
    idle(dut)
    drive_read(dut, "a", 9)
    drive_read(dut, "b", 2)
    await cycle(dut)
    check_equal(int(dut.o_q_a.value), 0x600DF00D)
    check_equal(int(dut.o_q_b.value), 0x0BADC0DE)
