"""A janela de um bridge dentro do chip de SDRAM.

Um bridge força o bit mais significativo do endereço de palavra do chip
(`fixed_msb`) e soma uma constante (`word_offset`), para que um chip
sirva duas regiões de tamanhos quaisquer, como 32 MiB cada, 16 MiB e 48
MiB, ou 48 MiB e 16 MiB. O teste lê os dois generics do design sob teste
e confere o endereço de palavra que o controlador recebe contra uma
tabela de valores calculados à mão para cada configuração do tests.json.
"""

import cocotb

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.sdram_cpu_bridge import (
    CPU_100_PS,
    AccessOptions,
    access,
    advance,
    start,
)

WORD_BITS = 24  # Bits do endereço de palavra do chip (64 MiB em 32 bits).
MIB_WORDS = 1 << 18  # Palavras de 32 bits em 1 MiB.

# (fixed_msb, word_offset) -> {endereço de palavra do core: endereço de
# palavra do chip}
EXPECTED: dict[tuple[str, int], dict[int, int]] = {
    # Padrões neutros, em que o endereço passa sem mudar.
    ("U", 0): {0x000000: 0x000000, 0x123456: 0x123456, 0xFFFFFF: 0xFFFFFF},
    # A metade baixa do chip, as instruções em 32 MiB.
    ("0", 0): {0x000000: 0x000000, 0x800000: 0x000000, 0xFFFFFF: 0x7FFFFF},
    # A metade alta do chip, os dados em 32 MiB.
    ("1", 0): {0x000000: 0x800000, 0x000123: 0x800123, 0x7FFFFF: 0xFFFFFF},
    # 16 MiB de instruções abaixo de 48 MiB de dados, que começam em 16
    # MiB.
    ("U", 16 * MIB_WORDS): {
        0x000000: 16 * MIB_WORDS,
        0x000010: 16 * MIB_WORDS + 0x10,
        48 * MIB_WORDS - 1: (1 << WORD_BITS) - 1,
        48 * MIB_WORDS: 0,
    },
    # 48 MiB de instruções abaixo de 16 MiB de dados, que começam em 48
    # MiB.
    ("U", 48 * MIB_WORDS): {
        0x000000: 48 * MIB_WORDS,
        16 * MIB_WORDS - 1: (1 << WORD_BITS) - 1,
    },
    # Os dois ao mesmo tempo, com o bit forçado primeiro e o offset
    # depois.
    ("1", 0x000010): {0x000000: 0x800010, 0x000001: 0x800011},
}


def generics(dut: Dut) -> tuple[str, int]:
    """Devolve os dois generics do design.

    São o fixed_msb e o word_offset.
    """
    msb = str(dut.fixed_msb.value)
    return msb, int(dut.word_offset.value)


@cocotb.test()
async def test_the_chip_address_follows_the_window(dut: Dut):
    """Verifica que o controlador recebe o endereço que a janela dá."""
    key = generics(dut)
    table = EXPECTED[key]
    controller = await start(dut, CPU_100_PS)
    for index, (word, chip) in enumerate(table.items()):
        await access(dut, False, word)
        await advance(dut)
        we, addr, _, _, _ = controller.seen[-1]
        check_equal(
            (we, addr),
            (0, chip),
            f"{key}: core word 0x{word:06X} reached 0x{addr:06X}",
        )
        check_equal(len(controller.seen), index + 1, "one request each")


@cocotb.test()
async def test_a_write_and_a_line_use_the_same_window(dut: Dut):
    """Verifica que escrita e leitura de linha caem como palavra."""
    key = generics(dut)
    word, chip = next(iter(EXPECTED[key].items()))
    controller = await start(dut, CPU_100_PS)
    await access(dut, True, word, 0xA5A5A5A5, options=AccessOptions(be=0xF))
    await advance(dut)
    we, addr, _, _, line = controller.seen[-1]
    check_equal((we, addr, line), (1, chip, 0), "write")
    await access(dut, False, word, options=AccessOptions(line=True))
    await advance(dut)
    we, addr, _, _, line = controller.seen[-1]
    check_equal((we, addr, line), (0, chip, 1), "line read")
