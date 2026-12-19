"""Mapa dos testes das caches com o endereço físico estreito.

A largura sai da porta de endereço do DUT, e as regiões são as dos
generics de cada entrada do tests.json.
"""

from dataclasses import dataclass

from tests.python.unittests.dut import Dut


@dataclass(frozen=True)
class NarrowMap:
    """Regiões de um espaço físico estreito.

    ``high`` difere de um endereço de dados só no bit mais alto que o
    mapa usa, e ``top`` é a última linha que o pedido alcança.
    """

    instr: int
    data: int
    high: int
    top: int


MAPS = {
    14: NarrowMap(0x400, 0x1000, 0x3000, 0x3FF0),
    28: NarrowMap(0x04000000, 0x08000000, 0x09000000, 0x0BFFFFF0),
}


def narrow_map(dut: Dut) -> NarrowMap:
    """Devolva o mapa da largura do DUT."""
    return MAPS[len(dut.i_addr.value)]
