"""Portas de busca e porta B dos testes de caminho de instruções.

Reúne o que a ponte de busca, a icache e os caminhos de instruções
repetiam: segurar o endereço até o ready, fazer um pedido na porta B e
olhar para onde um endereço da SDRAM é desviado.
"""

from dataclasses import dataclass

from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal
from tests.python.unittests.clocking import settle
from tests.python.unittests.dut import Dut

STEER_CYCLES = 30  # Ciclos em que o desvio de um endereço é observado


async def fetch(dut: Dut, addr: int, timeout: int = 600):
    """Segura o addr até o ready, como faz o núcleo.

    Devolve (dado, ciclos esperados).
    """
    dut.i_addr.value = addr
    dut.i_sel.value = 1
    for n in range(timeout):
        await settle(dut)
        if int(dut.o_ready.value) == 1:
            return int(dut.o_data.value), n
    raise AssertionError(f"no ready for {addr:#x} after {timeout} clocks")


async def fetch_early(dut: Dut, addr: int, timeout: int = 400):
    """Como fetch, mas olha o ready logo após a borda, antes do clock.

    Devolve (dado, ciclos esperados).
    """
    dut.i_addr.value = addr
    dut.i_sel.value = 1
    for n in range(timeout):
        await Timer(1, unit="ns")
        if int(dut.o_ready.value) == 1:
            return int(dut.o_data.value), n
        await RisingEdge(dut.i_clk)
    raise AssertionError(f"no ready for {addr:#x} after {timeout} clocks")


@dataclass(frozen=True)
class BRequestOptions:
    """Opções de b_request."""

    rd: int = 0
    wr: int = 0
    line: int = 0
    timeout: int = 400


BREQUEST_DEFAULT = BRequestOptions()


async def b_request(
    dut: Dut,
    addr: int,
    *,
    options: BRequestOptions = BREQUEST_DEFAULT,
):
    """Faz um pedido na porta B e devolve (palavra, resto, ciclos)."""
    dut.i_b_addr.value = addr
    dut.i_b_rden.value = options.rd
    dut.i_b_wren.value = options.wr
    dut.i_b_line.value = options.line
    for n in range(options.timeout):
        await settle(dut)
        if int(dut.o_b_ready.value) == 1:
            r, rx = int(dut.o_b_rdata.value), int(dut.o_b_rdata_x.value)
            dut.i_b_advance.value = 1
            await settle(dut)
            dut.i_b_rden.value = 0
            dut.i_b_wren.value = 0
            dut.i_b_advance.value = 0
            return r, rx, n
    raise AssertionError(f"no ready for B at {addr:#x}")


async def sdram_side_seen(dut: Dut, addr: int) -> int:
    """Segura o addr e diz se a busca foi desviada ao lado da SDRAM."""
    dut.i_addr.value = addr
    dut.i_sel.value = 1
    seen = 0
    for _ in range(STEER_CYCLES):
        await settle(dut)
        seen |= int(dut.o_si_rden.value)
    return seen


def check_steered(seen: int) -> None:
    """Confere que a busca foi desviada ao lado da SDRAM."""
    check_equal(seen, 1, "the fetch has to be steered to the SDRAM side")
