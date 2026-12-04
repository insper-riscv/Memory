"""lut_ram de uma porta: a RAM de dados em lógica."""

import cocotb

from tests.python.unittests.block_ram.common import cycle, idle
from tests.python.unittests.block_ram.sram import read, write
from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut


@cocotb.test()
async def starts_zeroed(dut: Dut) -> None:
    """Leia zero numa palavra nunca escrita."""
    idle(dut)
    check_equal(await read(dut, 7), 0)


@cocotb.test()
async def writes_the_enabled_bytes_and_holds(dut: Dut) -> None:
    """Preserve os bytes não habilitados e conserve a saída."""
    await write(dut, 3, 0x11223344)
    await write(dut, 4, 0x55667788)
    await write(dut, 3, 0xAABBCCDD, lanes=0b0101)
    check_equal(await read(dut, 3), 0x11BB33DD)
    check_equal(await read(dut, 4), 0x55667788)
    await write(dut, 4, 1)
    check_equal(int(dut.o_q_a.value), 0x55667788, "saída conservada")


@cocotb.test()
async def collision_is_undefined(dut: Dut) -> None:
    """Não garanta a leitura no ciclo da escrita."""
    idle(dut)
    dut.i_address_a.value = 5
    dut.i_byteena_a.value = 0xF
    dut.i_rden_a.value = 1
    dut.i_wren_a.value = 1
    await cycle(dut)
    check_true(not dut.o_q_a.value.is_resolvable, "leitura definida")
