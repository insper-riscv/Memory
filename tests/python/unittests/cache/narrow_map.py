"""Mapa dos testes das caches com o endereço físico estreito.

A largura sai da porta de endereço do DUT, e as regiões são as dos
generics de cada entrada do tests.json.
"""

from dataclasses import dataclass

from tests.python.unittests.dut import Dut


@dataclass(frozen=True)
class NarrowMap:
    """Regiões de um espaço físico estreito."""

    width: int
    instr: int
    data: int


MAPS = {
    14: NarrowMap(14, 0x400, 0x1000),
    28: NarrowMap(28, 0x04000000, 0x08000000),
}


def narrow_map(dut: Dut) -> NarrowMap:
    """Devolva o mapa da largura do DUT."""
    return MAPS[len(dut.i_addr.value)]
