"""Testa o mem_region_router.

Um mestre é direcionado a um escravo SDRAM ou a um escravo de instruções
pelo bit 29 do endereço.

"""

from dataclasses import dataclass, field

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.clocking import settle, wait_clocks
from tests.python.unittests.dut import Dut, Signal
from tests.python.unittests.ram.onchip_ram_port import drive

FAST_CLOCKS = 2  # Ciclos que um store absorvido espera, no máximo

SDRAM = 0x40000000
FLASH = 0x20000000
LAT = 3


def word(tag: int, addr: int) -> int:
    """Devolve a palavra que os modelos guardam em um endereço."""
    return ((addr * 2654435761) ^ tag) & 0xFFFFFFFF


@dataclass(frozen=True)
class RequestPins:
    """Os sinais do pedido que a porta escrava recebe.

    A porta de instruções não tem habilitação de escrita.
    """

    addr: Signal
    rden: Signal
    wren: Signal | None
    line: Signal
    advance: Signal


@dataclass(frozen=True)
class ReplyPins:
    """Os sinais da resposta que a porta escrava dá."""

    ready: Signal
    rdata: Signal
    rdata_x: Signal


@dataclass(eq=False)
class Slave:
    """Responde a um pedido após LAT bordas e segura o ready.

    Registra os pedidos e se liga ao DUT.

    """

    dut: Dut
    request: RequestPins
    reply: ReplyPins
    tag: int
    requests: list[tuple[int, str, int]] = field(
        init=False, default_factory=list[tuple[int, str, int]]
    )
    count: int = field(init=False, default=0)

    def _accept(self) -> str:
        """Registra um pedido que chega com o modelo ocioso."""
        rd = int(self.request.rden.value) == 1
        wr = (
            self.request.wren is not None and int(self.request.wren.value) == 1
        )
        if not (rd or wr):
            return "idle"
        addr = int(self.request.addr.value)
        self.requests.append(
            (addr, "w" if wr else "r", int(self.request.line.value))
        )
        self.count = LAT
        return "wait"

    def _answer(self) -> str:
        """Conta a latência e apresenta a linha quando ela termina."""
        self.count -= 1
        if self.count != 0:
            return "wait"
        addr = self.requests[-1][0] & ~0xF
        w = [word(self.tag, addr + 4 * i) for i in range(4)]
        self.reply.rdata.value = w[0]
        self.reply.rdata_x.value = w[1] | (w[2] << 32) | (w[3] << 64)
        self.reply.ready.value = 1
        return "done"

    def _release(self) -> str:
        """Derruba o ready quando o solicitante avançou."""
        if int(self.request.advance.value) != 1:
            return "done"
        self.reply.ready.value = 0
        return "idle"

    async def run(self):
        """Dirige o lado escravo da porta, ciclo a ciclo."""
        state = "idle"
        self.count = 0
        self.reply.ready.value = 0
        steps = {
            "idle": self._accept,
            "wait": self._answer,
            "done": self._release,
        }
        while True:
            await RisingEdge(self.dut.i_clk)
            state = steps[state]()


async def start(dut: Dut):
    """Inicia o clock e reinicia o DUT."""
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    dut.i_rst.value = 1
    for n in ("i_rden", "i_wren", "i_line", "i_advance"):
        getattr(dut, n).value = 0
    dut.i_addr.value = SDRAM
    dut.i_wdata.value = 0
    dut.i_byteena.value = 0xF
    dut.i_wdata_x.value = 0
    s = Slave(
        dut,
        RequestPins(
            dut.o_s_addr,
            dut.o_s_rden,
            dut.o_s_wren,
            dut.o_s_line,
            dut.o_s_advance,
        ),
        ReplyPins(
            dut.i_s_ready,
            dut.i_s_rdata,
            dut.i_s_rdata_x,
        ),
        0x11110000,
    )
    f = Slave(
        dut,
        RequestPins(
            dut.o_imem_addr,
            dut.o_imem_rden,
            None,
            dut.o_imem_line,
            dut.o_imem_advance,
        ),
        ReplyPins(
            dut.i_imem_ready,
            dut.i_imem_rdata,
            dut.i_imem_rdata_x,
        ),
        0x22220000,
    )
    await wait_clocks(dut, 3)
    dut.i_rst.value = 0
    cocotb.start_soon(s.run())
    cocotb.start_soon(f.run())
    return s, f


@dataclass(frozen=True)
class RequestOptions:
    """Opções de request."""

    rd: int = 0
    wr: int = 0
    line: int = 0
    timeout: int = 100


REQUEST_DEFAULT = RequestOptions()


async def advance_release(dut: Dut) -> None:
    """Avança um ciclo e solta o pedido."""
    dut.i_advance.value = 1
    await settle(dut)
    dut.i_rden.value = 0
    dut.i_wren.value = 0
    dut.i_advance.value = 0


async def request(
    dut: Dut,
    addr: int,
    *,
    options: RequestOptions = REQUEST_DEFAULT,
):
    """Segura o pedido até o ready, avança um ciclo e o solta.

    Devolve (rdata, rdata_x, ciclos esperados).

    """
    drive(
        dut,
        i_addr=addr,
        i_rden=options.rd,
        i_wren=options.wr,
        i_line=options.line,
        i_wdata=0xCAFE0000 | (addr & 0xFFFF),
    )
    for n in range(options.timeout):
        await settle(dut)
        if int(dut.o_ready.value) == 1:
            r, rx = int(dut.o_rdata.value), int(dut.o_rdata_x.value)
            await advance_release(dut)
            return r, rx, n
    raise AssertionError(f"no ready for {addr:#x}")


async def read_line(dut: Dut, addr: int) -> list[int]:
    """Lê uma linha e a devolve como quatro palavras."""
    r, rx, _ = await request(dut, addr, options=RequestOptions(rd=1, line=1))
    return [r, rx & 0xFFFFFFFF, (rx >> 32) & 0xFFFFFFFF, rx >> 64]


def line_words(tag: int, base: int) -> list[int]:
    """Devolve as quatro palavras de uma linha."""
    return [word(tag, base + 4 * i) for i in range(4)]


@cocotb.test()
async def test_line_read_goes_to_the_sdram(dut: Dut):
    """Verifica que a leitura de linha vai à sdram."""
    s, f = await start(dut)
    got = await read_line(dut, SDRAM + 0x1230)
    check_equal(got, line_words(0x11110000, SDRAM + 0x1230))
    check_true(len(s.requests) == 1 and f.requests == [])


async def check_flash_line(dut: Dut, flash: int):
    """Confere que a linha lida só vem da memória de instruções."""
    s, f = await start(dut)
    got = await read_line(dut, flash + 0x400)
    check_equal(got, line_words(0x22220000, flash + 0x400))
    check_true(len(f.requests) == 1 and s.requests == [])


@cocotb.test()
async def test_line_read_goes_to_the_flash(dut: Dut):
    """Verifica que a leitura de linha vai à memória de instruções."""
    await check_flash_line(dut, FLASH)


@cocotb.test()
async def test_store_to_the_flash_is_absorbed(dut: Dut):
    """Verifica que um store de instruções é absorvido."""
    s, f = await start(dut)
    _, _, waited = await request(
        dut, FLASH + 0x80, options=RequestOptions(wr=1)
    )
    check_true(waited <= FAST_CLOCKS, f"the absorbed store waited {waited}")
    check_true(s.requests == [] and f.requests == [])


@cocotb.test()
async def test_read_outside_the_window_is_zero(dut: Dut):
    """Verifica que uma leitura fora da janela é zero."""
    s, f = await start(dut)
    r, rx, _ = await request(
        dut, FLASH + 0x100000, options=RequestOptions(rd=1, line=1)
    )
    check_true(r == 0 and rx == 0)
    r, rx, _ = await request(
        dut, FLASH + 0x3F00000, options=RequestOptions(rd=1)
    )
    check_equal(r, 0)
    check_true(s.requests == [] and f.requests == [])
    # A última linha dentro da janela ainda chega ao chip.
    await request(dut, FLASH + 0xFFFF0, options=RequestOptions(rd=1, line=1))
    check_equal(len(f.requests), 1)


@cocotb.test()
async def test_store_to_the_sdram_passes_through(dut: Dut):
    """Verifica que um store na sdram passa."""
    s, f = await start(dut)
    await request(dut, SDRAM + 0x20, options=RequestOptions(wr=1))
    check_true(s.requests == [(SDRAM + 0x20, "w", 0)] and f.requests == [])


@cocotb.test()
async def test_mixed_sequence(dut: Dut):
    """Verifica uma sequência mista."""
    s, f = await start(dut)
    plan = [
        SDRAM + 0x10,
        FLASH + 0x10,
        FLASH + 0x20,
        SDRAM + 0x30,
        FLASH + 0x30,
    ]
    for a in plan:
        r, _, _ = await request(dut, a, options=RequestOptions(rd=1, line=1))
        tag = 0x22220000 if a & FLASH and not a & SDRAM else 0x11110000
        check_equal(r, word(tag, a & ~0xF))
    check_equal([a for a, _, _ in s.requests], [SDRAM + 0x10, SDRAM + 0x30])
    check_equal(
        [a for a, _, _ in f.requests],
        [
            FLASH + 0x10,
            FLASH + 0x20,
            FLASH + 0x30,
        ],
    )
