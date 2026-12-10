"""Auxiliares compartilhados pelos testes de sistema da SDRAM.

Clocks e reset, um acesso do core e a palavra guardada do modelo do
chip.
"""

from dataclasses import dataclass

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

TIMEOUT = 400  # Ciclos de CPU que o ready pode levar.

MEM_NS = 7  # 142,857 MHz.
CPU_NS = 56  # O clock do core, o clock de memória dividido por 8.
ADDR_BITS = 24  # 64 MB de palavras de 32 bits, no chip de 16 bits da DE0-CV.
PS_PER_NS = 1000


def mem_ns(dut: Dut) -> float:
    """Devolve o período do clock de memória, em ns.

    O design o toma do generic `tck_ps` (7000 para o controlador de
    142,857 MHz, 10000 para o controlador com clock de core de 100 MHz).
    Um design que não expõe o generic roda em `MEM_NS`. O período pode
    ter fração de ns (7500 ps).
    """
    try:
        return int(dut.tck_ps.value) / PS_PER_NS
    except AttributeError, ValueError:
        return MEM_NS


def addr_bits(dut: Dut) -> int:
    """Devolve os bits do endereço de palavra do chip sob teste.

    O design os toma do generic `dq_width` (24 para o chip de 16 bits,
    25 para o chip de 32 bits com as mesmas linhas, bancos e colunas).
    Um design que não expõe o generic usa o chip de 16 bits.
    """
    try:
        return ADDR_BITS + int(dut.dq_width.value) // 32
    except AttributeError, ValueError:
        return ADDR_BITS


def last_word(dut: Dut) -> int:
    """Devolve o último endereço de palavra do chip sob teste."""
    return (1 << addr_bits(dut)) - 1


async def post_edge(dut: Dut):
    """Espera uma borda do clock da CPU e deixa os sinais assentarem."""
    await RisingEdge(dut.i_clk_cpu)
    await Timer(1, unit="ns")


async def start(dut: Dut, cpu_ns: int = CPU_NS, cpu_offset_ns: int = 0):
    """Inicia os clocks, reinicia e espera a energização."""
    for sig in (dut.i_rden, dut.i_wren, dut.i_mem_advance, dut.i_dbg_flip):
        sig.value = 0
    if hasattr(dut, "i_line"):
        dut.i_line.value = 0
        dut.i_wdata_x.value = 0
        dut.i_byteena_x.value = 0
    dut.i_addr.value = 0
    dut.i_wdata.value = 0
    dut.i_byteena.value = 0
    dut.i_dbg_word_addr.value = 0
    dut.i_dbg_flip_addr.value = 0
    dut.i_dbg_flip_bit.value = 0
    dut.i_rst_mem.value = 1
    dut.i_rst_cpu.value = 1
    cocotb.start_soon(Clock(dut.i_clk_mem, mem_ns(dut), unit="ns").start())
    if cpu_offset_ns:
        await Timer(cpu_offset_ns, unit="ns")
    cocotb.start_soon(Clock(dut.i_clk_cpu, cpu_ns, unit="ns").start())
    for _ in range(6):
        await RisingEdge(dut.i_clk_cpu)
    dut.i_rst_mem.value = 0
    dut.i_rst_cpu.value = 0
    # 200 us de espera da energização, com margem.
    for _ in range(int(2 * 200_000 / cpu_ns)):
        await post_edge(dut)
        if int(dut.o_init_done.value) and int(dut.o_dbg_init_ok.value):
            return
    raise AssertionError("the controller never finished its power-up sequence")


@dataclass(frozen=True)
class AccessOptions:
    """Opções de access."""

    be: int = 0xF
    hold: int = 0


ACCESS_DEFAULT = AccessOptions()


def early_address(dut: Dut) -> bool:
    """Diz se o projeto lê a cache um ciclo antes (hit_latency = 1).

    Com a leitura adiantada o núcleo entrega o endereço no ciclo
    anterior ao do acesso, em i_addr_nx. Um projeto sem a porta ou com
    hit_latency = 2
    não a usa.
    """
    try:
        return int(dut.hit_latency.value) == 1 and hasattr(dut, "i_addr_nx")
    except AttributeError, ValueError:
        return False


async def access(
    dut: Dut,
    we: bool,
    word: int,
    wdata: int = 0,
    *,
    options: AccessOptions = ACCESS_DEFAULT,
):
    """Faz um acesso do core e devolve (dado, ciclos até o ready).

    O parâmetro hold dá ciclos extras de CPU em que o pipeline fica
    parado depois do ready (por exemplo um muldiv). Nesse tempo o ready
    deve ficar alto e o dado de leitura não pode mudar.
    """
    if early_address(dut):
        # um ciclo livre com o endereço adiantado, como o EX
        dut.i_addr_nx.value = 0x40000000 | (word << 2)
        await post_edge(dut)
    dut.i_addr.value = 0x40000000 | (word << 2)
    dut.i_wdata.value = wdata
    dut.i_byteena.value = options.be
    dut.i_wren.value = 1 if we else 0
    dut.i_rden.value = 0 if we else 1
    before = int(dut.o_rdata.value)
    cycles = 0
    while True:
        await post_edge(dut)
        cycles += 1
        if int(dut.o_ready.value):
            break
        check_true(cycles < TIMEOUT, "ready never came")
    for _ in range(options.hold):
        check_equal(
            int(dut.o_ready.value),
            1,
            "ready dropped before the pipeline advanced",
        )
        check_equal(
            int(dut.o_rdata.value),
            before,
            "read data changed before the pipeline advanced",
        )
        await post_edge(dut)
    check_equal(int(dut.o_ready.value), 1)
    dut.i_mem_advance.value = 1  # O pipeline avança na próxima borda.
    await post_edge(dut)
    dut.i_mem_advance.value = 0
    dut.i_rden.value = 0
    dut.i_wren.value = 0
    return int(dut.o_rdata.value), cycles


def merge(old: int, new: int, be: int):
    """Mescla bytes novos em uma palavra antiga por byte enable."""
    out = old
    for i in range(4):
        if (be >> i) & 1:
            out = (out & ~(0xFF << (8 * i))) | (new & (0xFF << (8 * i)))
    return out


async def model_word(dut: Dut, word: int):
    """Devolve a palavra como guardada no modelo do chip."""
    dut.i_dbg_word_addr.value = word
    for _ in range(3):
        await RisingEdge(dut.i_clk_mem)
    await Timer(1, unit="ns")
    return int(dut.o_dbg_word_data.value)


@dataclass(frozen=True)
class LineAccessOptions:
    """Opções de line_access."""

    bes: list[int] | None = None
    hold: int = 0


LINEACCESS_DEFAULT = LineAccessOptions()


async def line_access(
    dut: Dut,
    we: bool,
    word: int,
    words: list[int] | None = None,
    *,
    options: LineAccessOptions = LINEACCESS_DEFAULT,
):
    """Faz um acesso de linha, de quatro palavras.

    O endereço de palavra `word` é alinhado para baixo em 4. Os
    parâmetros words e bes são as quatro palavras e seus byte enables em
    uma escrita. Devolve (as quatro palavras lidas, ciclos de CPU até o
    ready). As palavras extras viajam em wdata_x, byteena_x e rdata_x.
    """
    word &= ~3
    words = words or [0, 0, 0, 0]
    bes = options.bes or [0xF] * 4
    dut.i_addr.value = 0x40000000 | (word << 2)
    dut.i_wdata.value = words[0]
    dut.i_byteena.value = bes[0]
    dut.i_wdata_x.value = words[1] | (words[2] << 32) | (words[3] << 64)
    dut.i_byteena_x.value = bes[1] | (bes[2] << 4) | (bes[3] << 8)
    dut.i_line.value = 1
    dut.i_wren.value = 1 if we else 0
    dut.i_rden.value = 0 if we else 1
    before = (int(dut.o_rdata.value), int(dut.o_rdata_x.value))
    cycles = 0
    while True:
        await post_edge(dut)
        cycles += 1
        if int(dut.o_ready.value):
            break
        check_true(cycles < TIMEOUT, "ready never came")
    for _ in range(options.hold):
        check_equal(
            int(dut.o_ready.value),
            1,
            "ready dropped before the pipeline advanced",
        )
        check_equal(
            (int(dut.o_rdata.value), int(dut.o_rdata_x.value)),
            before,
            "read data changed before the pipeline advanced",
        )
        await post_edge(dut)
    dut.i_mem_advance.value = 1
    await post_edge(dut)
    dut.i_mem_advance.value = 0
    dut.i_rden.value = 0
    dut.i_wren.value = 0
    dut.i_line.value = 0
    x = int(dut.o_rdata_x.value)
    return [
        int(dut.o_rdata.value),
        x & 0xFFFFFFFF,
        (x >> 32) & 0xFFFFFFFF,
        x >> 64,
    ], cycles


def controller_request(dut: Dut) -> tuple[int, int, int, int, int]:
    """O pedido visto pelo controlador: (we, addr, wdata, be, line)."""
    return (
        int(dut.o_c_we.value),
        int(dut.o_c_addr.value),
        int(dut.o_c_wdata.value),
        int(dut.o_c_be.value),
        int(dut.o_c_line.value),
    )


def controller_request_x(dut: Dut) -> tuple[int, int, int, int, int, int]:
    """Como controller_request, com o wdata_x ao fim."""
    return (*controller_request(dut), int(dut.o_c_wdata_x.value))
