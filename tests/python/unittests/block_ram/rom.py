"""block_ram com conteúdo inicial: a ROM de máscara de uma porta."""

import cocotb

from tests.python.unittests.block_ram.common import cycle, idle
from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut

# Conteúdo de data/rom.mif.
WORDS = [0x00000013, 0xDEADBEEF, 0x12345678, 0x0000ABCD] + [0x5A5A5A5A] * 12


@cocotb.test()
async def reads_the_mif_with_one_cycle(dut: Dut) -> None:
    """Leia cada palavra do .mif depois de uma borda."""
    idle(dut)
    dut.i_rden_a.value = 1
    for address, word in enumerate(WORDS):
        dut.i_address_a.value = address
        await cycle(dut)
        check_equal(int(dut.o_q_a.value), word, f"endereço {address}")


@cocotb.test()
async def ignores_writes_and_holds_without_read(dut: Dut) -> None:
    """Ignore a escrita e conserve a saída sem leitura."""
    idle(dut)
    dut.i_rden_a.value = 1
    dut.i_address_a.value = 1
    await cycle(dut)
    dut.i_rden_a.value = 0
    dut.i_wren_a.value = 1
    dut.i_data_a.value = 0xFFFFFFFF
    dut.i_address_a.value = 2
    await cycle(dut)
    check_equal(int(dut.o_q_a.value), WORDS[1], "saída conservada")
    dut.i_wren_a.value = 0
    dut.i_rden_a.value = 1
    await cycle(dut)
    check_equal(int(dut.o_q_a.value), WORDS[2], "conteúdo inalterado")
