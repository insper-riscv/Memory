"""Um chip de SDRAM em duas regiões, uma janela por bridge.

O bridge de dados força o bit mais significativo do endereço de palavra
do chip em 1 e o bridge de instruções o força em 0 (a divisão de 32 MiB
e 32 MiB da DE0-CV), de modo que o core alcança a metade alta do chip só
por dados e a metade baixa só por instruções. O host, pela porta de
debug, vê o chip inteiro.
"""

import cocotb

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.sdram_debug_port import (
    read,
    start_debug,
    write,
)
from tests.python.unittests.ram.sdram_helpers import (
    access,
    model_word,
    post_edge,
)

HALF = 1 << 23  # Endereço de palavra da metade alta do chip de 16 bits.
TIMEOUT = 400  # Ciclos de core que uma busca de instrução pode levar.


async def fetch(dut: Dut, addr: int) -> int:
    """Lê uma palavra pelo bridge de instruções."""
    dut.i_ins_addr.value = addr
    dut.i_ins_rden.value = 1
    for _ in range(TIMEOUT):
        await post_edge(dut)
        if int(dut.o_ins_ready.value):
            break
    else:
        raise AssertionError("the instruction fetch never finished")
    dut.i_ins_advance.value = 1
    await post_edge(dut)
    dut.i_ins_advance.value = 0
    dut.i_ins_rden.value = 0
    return int(dut.o_ins_rdata.value)


@cocotb.test()
async def test_a_data_write_lands_in_the_upper_half(dut: Dut):
    """Verifica que o bridge de dados escreve na metade alta."""
    await start_debug(dut)
    await write(dut, 0x001234, 0x11111111)  # A metade baixa, pelo host.
    await access(dut, True, 0x001234, 0xA5A5A5A5)
    check_equal(await model_word(dut, HALF | 0x1234), 0xA5A5A5A5, "upper")
    check_equal(await model_word(dut, 0x1234), 0x11111111, "lower alone")
    check_equal(await read(dut, HALF | 0x1234), 0xA5A5A5A5, "host view")
    got, _ = await access(dut, False, 0x001234)
    check_equal(got, 0xA5A5A5A5, "the core reads it back")


@cocotb.test()
async def test_a_data_address_in_the_upper_half_stays_in_it(dut: Dut):
    """Verifica que o bit mais alto ligado alcança a mesma palavra."""
    await start_debug(dut)
    await write(dut, HALF | 0x77, 0x77777777)
    got, _ = await access(dut, False, 0x77)
    check_equal(got, 0x77777777, "bit 23 of the address is not used")
    got, _ = await access(dut, False, HALF | 0x77)
    check_equal(got, 0x77777777)


@cocotb.test()
async def test_an_instruction_fetch_reads_the_lower_half(dut: Dut):
    """Verifica que o bridge de instruções lê a metade baixa.

    Isso vale qualquer que seja o bit.
    """
    await start_debug(dut)
    await write(dut, 0x000555, 0x0BADC0DE)
    await write(dut, HALF | 0x555, 0x600DF00D)
    check_equal(await fetch(dut, 0x555 << 2), 0x0BADC0DE, "low address")
    check_equal(
        await fetch(dut, (HALF | 0x555) << 2),
        0x0BADC0DE,
        "address with the top bit set",
    )
