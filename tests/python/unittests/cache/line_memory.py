"""Modelo de memória de linhas de 16 bytes dos testes de busca.

Atrás da porta de linha do ifetch_bridge e da icache, o modelo
responde a cada pedido de linha após uma latência, com o conteúdo de
``word``.
"""

from dataclasses import dataclass, field

from cocotb.triggers import RisingEdge

from tests.python.unittests.cache.fetch_port import fetch
from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut

LAT = 5


def word(addr: int, version: int = 0) -> int:
    """Devolve o conteúdo do modelo de memória em um endereço."""
    return ((addr * 2654435761) ^ (0xA5A50000 + version)) & 0xFFFFFFFF


@dataclass(eq=False)
class LineMemory:
    """Responde a cada pedido de linha após uma latência e os registra.

    O modelo se liga ao DUT. Com ``strict`` ele atende todo pedido
    de leitura, registra a linha e os erros, e confere que o pedido é
    mantido até a resposta e que a ponte avança; sem ele, atende só
    os pedidos de linha.
    """

    dut: Dut
    latency: int = LAT
    strict: bool = False
    version: int = field(init=False, default=0)
    requests: list[int] = field(init=False, default_factory=list[int])
    lines: list[int] = field(init=False, default_factory=list[int])
    misses: int = field(init=False, default=0)

    def wants(self) -> bool:
        """Diz se há um pedido a atender neste ciclo."""
        dut = self.dut
        if int(dut.o_d_rden.value) != 1:
            return False
        return self.strict or int(dut.o_d_line.value) == 1

    async def wait_latency(self, addr: int) -> None:
        """Espera a latência, conferindo que o pedido é mantido."""
        dut = self.dut
        for _ in range(self.latency):
            await RisingEdge(dut.i_clk)
            if self.strict:
                check_equal(int(dut.o_d_rden.value), 1)
                check_equal(int(dut.o_d_addr.value), addr)

    async def run(self):
        """Dirige o lado escravo da porta, ciclo a ciclo."""
        dut = self.dut
        dut.i_d_ready.value = 0
        while True:
            await RisingEdge(dut.i_clk)
            if self.strict:
                self.misses += int(dut.o_miss.value)
            if not self.wants():
                continue
            addr = int(dut.o_d_addr.value)
            self.requests.append(addr)
            if self.strict:
                self.lines.append(int(dut.o_d_line.value))
            await self.wait_latency(addr)
            words = [word(addr + 4 * i, self.version) for i in range(4)]
            dut.i_d_rdata.value = words[0]
            dut.i_d_rdata_x.value = (
                words[1] | (words[2] << 32) | (words[3] << 64)
            )
            dut.i_d_ready.value = 1
            await RisingEdge(dut.i_clk)
            if self.strict:
                check_equal(int(dut.o_d_advance.value), 1)
            dut.i_d_ready.value = 0


async def fetch_each(dut: Dut, addrs: tuple[int, ...]) -> None:
    """Busca cada endereço, na ordem, e confere a palavra."""
    for addr in addrs:
        data, _ = await fetch(dut, addr)
        check_equal(data, word(addr))


async def fetch_run(dut: Dut, base: int, count: int) -> None:
    """Busca count palavras seguidas de base e confere cada uma."""
    for i in range(count):
        addr = base + 4 * i
        data, _ = await fetch(dut, addr)
        check_equal(data, word(addr), f"{addr:#x}")
