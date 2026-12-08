"""block_ram sem conteúdo inicial: a SRAM de uma porta."""

import cocotb

from tests.python.unittests.block_ram.common import cycle, idle
from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut


async def write(dut: Dut, address: int, word: int, lanes: int = 0xF) -> None:
    """Escreva os bytes habilitados de uma palavra."""
    idle(dut)
    dut.i_address_a.value = address
    dut.i_data_a.value = word
    dut.i_byteena_a.value = lanes
    dut.i_wren_a.value = 1
    await cycle(dut)
    dut.i_wren_a.value = 0


async def read(dut: Dut, address: int) -> int:
    """Leia uma palavra."""
    idle(dut)
    dut.i_address_a.value = address
    dut.i_rden_a.value = 1
    await cycle(dut)
    return int(dut.o_q_a.value)


async def write_lanes(dut: Dut) -> None:
    """Escreva duas palavras e remende uma por bytes habilitados."""
    await write(dut, 3, 0x11223344)
    await write(dut, 4, 0x55667788)
    await write(dut, 3, 0xAABBCCDD, lanes=0b0101)
    check_equal(await read(dut, 3), 0x11BB33DD)
    check_equal(await read(dut, 4), 0x55667788)


async def collide(dut: Dut, address: int) -> None:
    """Leia e escreva o mesmo endereço no mesmo ciclo."""
    idle(dut)
    dut.i_address_a.value = address
    dut.i_byteena_a.value = 0xF
    dut.i_rden_a.value = 1
    dut.i_wren_a.value = 1
    await cycle(dut)


@cocotb.test()
async def starts_undefined(dut: Dut) -> None:
    """Leia indefinido numa palavra nunca escrita."""
    idle(dut)
    dut.i_address_a.value = 7
    dut.i_rden_a.value = 1
    await cycle(dut)
    check_true(not dut.o_q_a.value.is_resolvable, "conteúdo definido")


@cocotb.test()
async def writes_the_enabled_bytes(dut: Dut) -> None:
    """Preserve os bytes não habilitados."""
    await write_lanes(dut)


@cocotb.test()
async def has_no_write_through(dut: Dut) -> None:
    """Não ofereça write-through e conserve a saída."""
    await write(dut, 5, 0xCAFEF00D)
    check_equal(await read(dut, 5), 0xCAFEF00D)
    await write(dut, 6, 1)
    check_equal(int(dut.o_q_a.value), 0xCAFEF00D, "saída conservada")
    await collide(dut, 5)
    check_true(not dut.o_q_a.value.is_resolvable, "write-through definido")
