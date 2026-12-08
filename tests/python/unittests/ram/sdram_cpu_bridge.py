"""O bridge entre o clock do core e o clock do controlador da SDRAM.

O testbench faz o papel do core (um acesso mantido até o pipeline
avançar) e do controlador (responde um toggle de requisição com um
toggle de acknowledge após alguns clocks de memória, com dados derivados
do endereço). As duas razões de clock da plataforma são executadas, um
core de 50 MHz e um de 100 MHz, ambos contra o clock de memória de
142,857 MHz.
"""

from dataclasses import dataclass, field

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

MEM_PS = 7000  # 142,857 MHz.
CPU_50_PS = 20000  # Um core de 50 MHz.
CPU_100_PS = 10000  # Um core de 100 MHz.
CONTROLLER_DELAY = 5  # Clocks de memória do controlador por requisição.
TIMEOUT = 200  # Ciclos de core que o ready pode levar.
SETTLE_CYCLES = 6  # Ciclos de core para um nível cruzar os clocks.


def word_of(addr: int) -> int:
    """Devolve a palavra que o controlador dá a um endereço."""
    return 0x5A000000 | addr


@dataclass(eq=False)
class Controller:
    """O lado do controlador, que responde ao toggle de requisição.

    Guarda o design e um log vazio de requisições.
    """

    dut: Dut
    seen: list[tuple[int, int, int, int, int]] = field(
        init=False, default_factory=list[tuple[int, int, int, int, int]]
    )

    async def run(self) -> None:
        """Responde a toda requisição, um clock de memória por passo."""
        dut = self.dut
        last = 0
        while True:
            await Timer(MEM_PS, unit="ps")
            req = int(dut.o_req_tog.value)
            if req == last:
                continue
            last = req
            addr = int(dut.o_c_addr.value)
            self.seen.append(
                (
                    int(dut.o_c_we.value),
                    addr,
                    int(dut.o_c_wdata.value),
                    int(dut.o_c_be.value),
                    int(dut.o_c_line.value),
                )
            )
            for _ in range(CONTROLLER_DELAY):
                await Timer(MEM_PS, unit="ps")
            dut.i_c_rdata.value = word_of(addr)
            dut.i_c_rdata_x.value = (
                word_of(addr + 1)
                | (word_of(addr + 2) << 32)
                | (word_of(addr + 3) << 64)
            )
            dut.i_ack_tog.value = req


def _set(dut: Dut, **values: int) -> None:
    """Dirige as entradas nomeadas do design."""
    for name, value in values.items():
        getattr(dut, name).value = value


async def start(dut: Dut, cpu_ps: int, init_done: bool = True) -> Controller:
    """Inicia o clock do core, reinicia e libera init_done."""
    _set(dut, i_addr=0, i_wdata=0, i_byteena=0, i_rden=0, i_wren=0)
    _set(dut, i_mem_advance=0, i_line=0, i_wdata_x=0, i_byteena_x=0)
    _set(dut, i_ack_tog=0, i_c_rdata=0, i_c_rdata_x=0, i_init_done=0)
    dut.i_rst_cpu.value = 1
    cocotb.start_soon(Clock(dut.i_clk_cpu, cpu_ps, unit="ps").start())
    for _ in range(4):
        await RisingEdge(dut.i_clk_cpu)
    dut.i_rst_cpu.value = 0
    controller = Controller(dut)
    cocotb.start_soon(controller.run())
    if init_done:
        dut.i_init_done.value = 1
        await settle(dut)
    return controller


async def settle(dut: Dut) -> None:
    """Espera um nível cruzar para o clock do core."""
    for _ in range(SETTLE_CYCLES):
        await RisingEdge(dut.i_clk_cpu)
    await Timer(1, unit="ns")


@dataclass(frozen=True)
class AccessOptions:
    """Opções de access."""

    be: int = 0xF
    line: bool = False


ACCESS_DEFAULT = AccessOptions()


async def access(
    dut: Dut,
    we: bool,
    word: int,
    wdata: int = 0,
    *,
    options: AccessOptions = ACCESS_DEFAULT,
) -> tuple[int, int]:
    """Faz um acesso e devolve (dado, ciclos de core até o ready)."""
    _set(
        dut,
        i_addr=0x40000000 | (word << 2),
        i_wdata=wdata,
        i_byteena=options.be,
    )
    _set(dut, i_line=int(options.line), i_wren=int(we), i_rden=int(not we))
    cycles = 0
    while True:
        await RisingEdge(dut.i_clk_cpu)
        await Timer(1, unit="ns")
        cycles += 1
        if int(dut.o_ready.value):
            break
        check_true(cycles < TIMEOUT, "ready never came")
    dut.i_rden.value = 0
    dut.i_wren.value = 0
    return int(dut.o_rdata.value), cycles


async def advance(dut: Dut) -> None:
    """Deixa o pipeline avançar por um ciclo de core."""
    dut.i_mem_advance.value = 1
    await RisingEdge(dut.i_clk_cpu)
    await Timer(1, unit="ns")
    dut.i_mem_advance.value = 0


async def read_word(dut: Dut, word: int) -> int:
    """Lê uma palavra pelo bridge e avança o pipeline."""
    _, _ = await access(dut, False, word)
    await advance(dut)
    return int(dut.o_rdata.value)


async def run_read_write(dut: Dut, cpu_ps: int) -> None:
    """Escreve uma palavra, a lê de volta e confere as requisições."""
    controller = await start(dut, cpu_ps)
    await access(dut, True, 0x1234, 0xCAFEBABE, options=AccessOptions(be=0x5))
    await advance(dut)
    we, addr, wdata, be, line = controller.seen[-1]
    check_equal((we, addr, wdata, be, line), (1, 0x1234, 0xCAFEBABE, 5, 0))
    got = await read_word(dut, 0x4321)
    check_equal(got, word_of(0x4321))
    we, addr, _, _, line = controller.seen[-1]
    check_equal((we, addr, line), (0, 0x4321, 0))
    check_equal(len(controller.seen), 2, "one request per access")


async def run_line(dut: Dut, cpu_ps: int) -> None:
    """Lê uma linha e confere que as quatro palavras chegam ao core."""
    controller = await start(dut, cpu_ps)
    await access(dut, False, 0x2000, options=AccessOptions(line=True))
    await advance(dut)
    words = [int(dut.o_rdata.value)]
    extra = int(dut.o_rdata_x.value)
    words += [(extra >> (32 * i)) & 0xFFFFFFFF for i in range(3)]
    check_equal(words, [word_of(0x2000 + i) for i in range(4)])
    check_equal(controller.seen[-1][4], 1, "line flag forwarded")


async def run_hold(dut: Dut, cpu_ps: int) -> None:
    """Verifica que ready e dado se mantêm até o pipeline avançar."""
    await start(dut, cpu_ps)
    await access(dut, False, 0x777)
    before = int(dut.o_rdata.value)
    for _ in range(5):
        await RisingEdge(dut.i_clk_cpu)
        await Timer(1, unit="ns")
        check_equal(int(dut.o_ready.value), 1, "ready dropped")
        check_equal(int(dut.o_rdata.value), before, "data moved early")
    await advance(dut)
    check_equal(int(dut.o_ready.value), 0, "ready after the advance")
    check_equal(int(dut.o_rdata.value), word_of(0x777))


@cocotb.test()
async def test_read_and_write_at_50_mhz(dut: Dut):
    """Verifica escrita e leitura entre clocks, core de 50 MHz."""
    await run_read_write(dut, CPU_50_PS)


@cocotb.test()
async def test_read_and_write_at_100_mhz(dut: Dut):
    """Verifica escrita e leitura entre clocks, core de 100 MHz."""
    await run_read_write(dut, CPU_100_PS)


@cocotb.test()
async def test_line_access_at_50_mhz(dut: Dut):
    """Verifica a leitura de linha com um core de 50 MHz."""
    await run_line(dut, CPU_50_PS)


@cocotb.test()
async def test_line_access_at_100_mhz(dut: Dut):
    """Verifica a leitura de linha com um core de 100 MHz."""
    await run_line(dut, CPU_100_PS)


@cocotb.test()
async def test_ready_and_data_hold_until_the_pipeline_advances(dut: Dut):
    """Verifica que o bridge mantém ready e dado nas duas razões."""
    await run_hold(dut, CPU_50_PS)


@cocotb.test()
async def test_ready_and_data_hold_at_100_mhz(dut: Dut):
    """Verifica que o mesmo vale com um core de 100 MHz."""
    await run_hold(dut, CPU_100_PS)


@cocotb.test()
async def test_a_write_leaves_the_read_data_alone(dut: Dut):
    """Verifica que só as leituras mudam o dado que o core vê."""
    await start(dut, CPU_50_PS)
    got = await read_word(dut, 0x10)
    await access(dut, True, 0x11, 0x12345678)
    check_equal(int(dut.o_rdata.value), got, "write moved the read data")
    await advance(dut)
    check_equal(int(dut.o_rdata.value), got, "advance moved the read data")


@cocotb.test()
async def test_no_request_before_the_sdram_is_initialized(dut: Dut):
    """Verifica que o bridge segura um acesso até ver o init_done."""
    controller = await start(dut, CPU_50_PS, init_done=False)
    dut.i_addr.value = 0x40000040
    dut.i_rden.value = 1
    for _ in range(20):
        await RisingEdge(dut.i_clk_cpu)
        await Timer(1, unit="ns")
        check_equal(int(dut.o_ready.value), 0, "ready before init")
    check_equal(len(controller.seen), 0, "request before init")
    dut.i_init_done.value = 1
    cycles = 0
    while not int(dut.o_ready.value):
        await RisingEdge(dut.i_clk_cpu)
        await Timer(1, unit="ns")
        cycles += 1
        check_true(cycles < TIMEOUT, "ready never came after init")
    check_equal(len(controller.seen), 1)
