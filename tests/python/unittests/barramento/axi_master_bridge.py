"""Testes do axi_master_bridge contra um escravo AXI4 em Python.

O testbench faz o papel do núcleo (o contrato de palavra: o acesso fica
nas portas, o ready sobe quando ele termina e fica alto até o advance)
e do escravo AXI4 atrás da porta. Uma palavra é um beat e uma linha é
um burst de quatro beats, INCR, 4 bytes. A ponte mantém uma transação
por vez, segura o endereço e o dado estáveis enquanto um valid está
alto e só aceita a resposta depois que seu pedido foi aceito.
"""

from dataclasses import dataclass, field
from typing import Any

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, Timer

from tests.python.unittests.checks import check_equal
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.onchip_ram_port import drive

SETTLE_NS = 1
BASE = 0x40000000
OKAY, SLVERR = 0, 2
# Índice do último beat de uma linha.
LAST_BEAT = 3
# Clocks que um acesso pode levar.
CLOCKS = 80
WORD_MASK = 0xFFFFFFFF


def word_at(addr: int) -> int:
    """Devolve a palavra que o escravo guarda em um endereço de byte."""
    return (0xD0000000 + (addr >> 2) * 0x10001) & WORD_MASK


@dataclass
class Replies:
    """O que o escravo responde: os códigos e o beat com rlast.

    O ``rlast_at`` é o índice do beat com rlast, ou None para o último
    beat. Com ``early_b`` a resposta de escrita sai junto do AW.
    """

    bresp: int = OKAY
    rresp: int = OKAY
    rlast_at: int | None = None
    early_b: bool = False


@dataclass
class Seen:
    """O que o escravo viu: as transferências e os problemas."""

    aw: list[tuple[int, ...]] = field(default_factory=list[tuple[int, ...]])
    w: list[tuple[int, int, int]] = field(
        default_factory=list[tuple[int, int, int]]
    )
    ar: list[tuple[int, ...]] = field(default_factory=list[tuple[int, ...]])
    problems: list[str] = field(default_factory=list[str])
    early_taken: list[str] = field(default_factory=list[str])


@dataclass
class Progress:
    """Onde o escravo está no burst de leitura e na escrita."""

    beats_wanted: int = 0
    beat: int = 0
    r_addr: int = 0
    b_pending: bool = False


@dataclass(eq=False)
class Slave:
    """Escravo AXI4 que registra os pedidos e os responde.

    O `stall` é o número de clocks com ready baixo a cada aceite.
    """

    stall: int = 0
    reply: Replies = field(default_factory=Replies)
    seen: Seen = field(default_factory=Seen)
    progress: Progress = field(default_factory=Progress)
    waits: dict[str, int] = field(init=False)
    held: dict[str, int] = field(init=False, default_factory=dict[str, int])

    def __post_init__(self) -> None:
        """Começa com todos os canais esperando o stall."""
        self.waits = {"aw": self.stall, "w": self.stall, "ar": self.stall}

    @staticmethod
    def get(dut: Dut, name: str) -> int:
        """Devolve o valor de uma porta."""
        return int(getattr(dut, name).value)

    def request(self, dut: Dut, channel: str) -> tuple[int, ...]:
        """Devolve os campos de um canal de endereço: addr, len, ..."""
        names = ("addr", "len", "size", "burst", "prot")
        return tuple(self.get(dut, f"o_m_{channel}{n}") for n in names)

    def taken(self, dut: Dut, channel: str) -> bool:
        """Diz se um canal completa uma transferência nesta borda."""
        return bool(
            self.get(dut, f"o_m_{channel}valid")
            and self.get(dut, f"i_m_{channel}ready")
        )

    async def run(self, dut: Dut) -> None:
        """Amostra as portas a cada borda e aciona as respostas."""
        while True:
            await RisingEdge(dut.i_clk)
            self.check_stable(dut)
            self.sample_write(dut)
            self.sample_read(dut)
            for channel, wait in self.waits.items():
                getattr(dut, f"i_m_{channel}ready").value = int(wait == 0)
                self.waits[channel] = max(0, wait - 1)
            self.drive_b(dut)
            self.drive_read(dut)

    def check_stable(self, dut: Dut) -> None:
        """Registra um payload que mudou com o valid pendente."""
        payloads = {
            "aw": ("awaddr", "awlen"),
            "w": ("wdata", "wstrb"),
            "ar": ("araddr", "arlen"),
        }
        for channel, fields in payloads.items():
            snap = sum(
                self.get(dut, f"o_m_{f}") << (40 * i)
                for i, f in enumerate(fields)
            )
            valid = self.get(dut, f"o_m_{channel}valid")
            if valid and self.held.get(channel, snap) != snap:
                self.seen.problems.append(
                    f"{channel} payload moved under valid"
                )
            self.held.pop(channel, None)
            if valid and not self.get(dut, f"i_m_{channel}ready"):
                self.held[channel] = snap

    def sample_write(self, dut: Dut) -> None:
        """Registra as transferências AW e W e agenda a resposta."""
        if self.taken(dut, "aw"):
            self.seen.aw.append(self.request(dut, "aw"))
            self.waits["aw"] = self.stall
            if self.reply.early_b:
                dut.i_m_bvalid.value = 1
                dut.i_m_bresp.value = self.reply.bresp
        if self.taken(dut, "w"):
            last = self.get(dut, "o_m_wlast")
            self.seen.w.append(
                (
                    self.get(dut, "o_m_wdata"),
                    self.get(dut, "o_m_wstrb"),
                    last,
                )
            )
            self.waits["w"] = self.stall
            self.progress.b_pending = bool(last) and not self.reply.early_b

    def sample_read(self, dut: Dut) -> None:
        """Registra a transferência AR e inicia o burst de leitura."""
        if self.taken(dut, "ar"):
            self.seen.ar.append(self.request(dut, "ar"))
            self.progress.beats_wanted = self.get(dut, "o_m_arlen") + 1
            self.progress.beat = 0
            self.progress.r_addr = self.get(dut, "o_m_araddr")
            self.waits["ar"] = self.stall

    def drive_b(self, dut: Dut) -> None:
        """Oferece a resposta de escrita e observa quando é aceita."""
        busy = self.get(dut, "o_m_awvalid") or self.get(dut, "o_m_wvalid")
        bvalid = self.get(dut, "i_m_bvalid")
        bready = self.get(dut, "o_m_bready")
        if self.reply.early_b and bvalid and bready and busy:
            self.seen.early_taken.append("B taken with a request pending")
        if bvalid and bready:
            dut.i_m_bvalid.value = 0
        if self.progress.b_pending:
            dut.i_m_bvalid.value = 1
            dut.i_m_bresp.value = self.reply.bresp
            self.progress.b_pending = False

    def drive_read(self, dut: Dut) -> None:
        """Oferece os beats do burst de leitura em andamento."""
        if self.get(dut, "i_m_rvalid") and self.get(dut, "o_m_rready"):
            self.progress.beat += 1
        if self.progress.beat < self.progress.beats_wanted:
            last_beat = (
                self.progress.beats_wanted - 1
                if self.reply.rlast_at is None
                else self.reply.rlast_at
            )
            dut.i_m_rvalid.value = 1
            dut.i_m_rdata.value = word_at(
                self.progress.r_addr + 4 * self.progress.beat
            )
            dut.i_m_rresp.value = self.reply.rresp
            dut.i_m_rlast.value = int(self.progress.beat == last_beat)
        else:
            dut.i_m_rvalid.value = 0
            dut.i_m_rlast.value = 0


async def setup(dut: Dut, stall: int = 0) -> Slave:
    """Reseta a ponte e inicia o clock e o escravo."""
    slave = Slave(stall)
    idle = {
        "i_rst": 1,
        "i_rden": 0,
        "i_wren": 0,
        "i_mem_advance": 0,
        "i_line": 0,
        "i_addr": 0,
        "i_wdata": 0,
        "i_byteena": 0xF,
        "i_wdata_x": 0,
        "i_byteena_x": 0,
    }
    for name in ("awready", "wready", "arready", "bvalid", "rvalid", "rlast"):
        idle[f"i_m_{name}"] = 0
    for name in ("bresp", "rresp", "rdata"):
        idle[f"i_m_{name}"] = 0
    for name, value in idle.items():
        getattr(dut, name).value = value
    await Timer(SETTLE_NS, unit="ns")
    cocotb.start_soon(slave.run(dut))
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    await ClockCycles(dut.i_clk, 4)
    dut.i_rst.value = 0
    await RisingEdge(dut.i_clk)
    await Timer(SETTLE_NS, unit="ns")
    return slave


def request(dut: Dut, write: bool | None) -> None:
    """Pede à ponte uma escrita, uma leitura ou nada (None)."""
    levels = {"i_wren": write is True, "i_rden": write is False}
    for name, level in levels.items():
        getattr(dut, name).value = int(level)


@dataclass(frozen=True)
class AccessOptions:
    """Opções de access."""

    line: bool = False
    data: int = 0
    be: int = 0xF
    data_x: int = 0
    be_x: int = 0
    advance_after: int = 0


ACCESS_DEFAULT = AccessOptions()


async def access(
    dut: Dut,
    addr: int,
    *,
    write: bool,
    options: AccessOptions = ACCESS_DEFAULT,
):
    """Roda um acesso e devolve (rdata, rdata_x, err, clocks)."""
    drive(
        dut,
        i_addr=addr,
        i_wdata=options.data,
        i_byteena=options.be,
        i_wdata_x=options.data_x,
        i_byteena_x=options.be_x,
        i_line=int(options.line),
    )
    request(dut, write)
    clocks = 1
    while True:
        await RisingEdge(dut.i_clk)
        await Timer(SETTLE_NS, unit="ns")
        if int(dut.o_ready.value):
            break
        clocks += 1
        if clocks >= CLOCKS:
            raise AssertionError("the access never finished")
    err = int(dut.o_err.value)
    for _ in range(options.advance_after):
        await RisingEdge(dut.i_clk)
        await Timer(SETTLE_NS, unit="ns")
        check_equal(int(dut.o_ready.value), 1, "ready waits for advance")
    request(dut, None)
    dut.i_mem_advance.value = 1
    await RisingEdge(dut.i_clk)
    await Timer(SETTLE_NS, unit="ns")
    dut.i_mem_advance.value = 0
    return int(dut.o_rdata.value), int(dut.o_rdata_x.value), err, clocks


@cocotb.test()
async def test_a_word_write_is_one_beat(dut: Dut):
    """Verifica os campos AW e W de uma escrita de palavra e seu fim."""
    slave = await setup(dut)
    _, _, err, _ = await access(
        dut,
        BASE + 0x1236,
        write=True,
        options=AccessOptions(data=0xCAFEF00D, be=0x6),
    )
    check_equal(
        slave.seen.aw, [(BASE + 0x1234, 0, 2, 1, 0)], "word aligned INCR"
    )
    check_equal(slave.seen.w, [(0xCAFEF00D, 0x6, 1)])
    check_equal(err, 0)
    check_equal(slave.seen.problems, [])


@cocotb.test()
async def test_a_word_read_returns_the_word_on_the_advance(dut: Dut):
    """Verifica os campos AR e o dado que aparece com o advance."""
    slave = await setup(dut)
    dut.i_addr.value = BASE + 0x40
    first = await access(dut, BASE + 0x40, write=False)
    check_equal(first[0], word_at(BASE + 0x40))
    check_equal(slave.seen.ar, [(BASE + 0x40, 0, 2, 1, 0)])
    dut.i_rden.value = 1
    dut.i_addr.value = BASE + 0x44
    for _ in range(CLOCKS):
        await RisingEdge(dut.i_clk)
        await Timer(SETTLE_NS, unit="ns")
        if int(dut.o_ready.value):
            break
    check_equal(int(dut.o_rdata.value), word_at(BASE + 0x40), "old word")
    dut.i_mem_advance.value = 1
    await RisingEdge(dut.i_clk)
    await Timer(SETTLE_NS, unit="ns")
    dut.i_mem_advance.value = 0
    dut.i_rden.value = 0
    check_equal(int(dut.o_rdata.value), word_at(BASE + 0x44))
    check_equal(slave.seen.problems, [])


@cocotb.test()
async def test_a_line_write_is_a_burst_of_four(dut: Dut):
    """Verifica os campos do burst, a ordem dos beats e o wlast."""
    slave = await setup(dut)
    words = [0x11110000, 0x22220001, 0x33330002, 0x44440003]
    strobes = [0xF, 0x3, 0xC, 0x9]
    await access(
        dut,
        BASE + 0x2000,
        write=True,
        options=AccessOptions(
            line=True,
            data=words[0],
            be=strobes[0],
            data_x=words[1] | (words[2] << 32) | (words[3] << 64),
            be_x=strobes[1] | (strobes[2] << 4) | (strobes[3] << 8),
        ),
    )
    check_equal(slave.seen.aw, [(BASE + 0x2000, 3, 2, 1, 0)])
    check_equal(
        slave.seen.w,
        [(words[i], strobes[i], int(i == LAST_BEAT)) for i in range(4)],
    )


@cocotb.test()
async def test_a_line_read_is_a_burst_of_four(dut: Dut):
    """Verifica o pedido de burst e as quatro palavras entregues."""
    slave = await setup(dut)
    base = BASE + 0x3000
    value, extra, err, _ = await access(
        dut, base, write=False, options=AccessOptions(line=True)
    )
    check_equal(slave.seen.ar, [(base, 3, 2, 1, 0)])
    check_equal(value, word_at(base))
    check_equal(
        extra,
        word_at(base + 4)
        | (word_at(base + 8) << 32)
        | (word_at(base + 12) << 64),
    )
    check_equal(err, 0)


@cocotb.test()
async def test_a_slow_slave_sees_stable_requests(dut: Dut):
    """Verifica as pausas do ready e a estabilidade do valid."""
    slave = await setup(dut, stall=3)
    base = BASE + 0x4000
    await access(
        dut,
        base,
        write=True,
        options=AccessOptions(
            line=True,
            data=0xA,
            be=0xF,
            data_x=0xB | (0xC << 32) | (0xD << 64),
            be_x=0xFFF,
        ),
    )
    value, _, err, _ = await access(
        dut, base, write=False, options=AccessOptions(line=True)
    )
    check_equal(len(slave.seen.w), 4)
    check_equal(value, word_at(base))
    check_equal(err, 0)
    check_equal(slave.seen.problems, [], "payload moved while valid was up")


@cocotb.test()
async def test_the_ready_waits_for_the_advance(dut: Dut):
    """Verifica se o ready fica alto até o advance."""
    slave = await setup(dut)
    await access(
        dut, BASE + 0x80, write=False, options=AccessOptions(advance_after=6)
    )
    check_equal(len(slave.seen.ar), 1, "one request for one access")


@cocotb.test()
async def test_an_error_response_is_reported(dut: Dut):
    """Verifica o err com SLVERR em B, em R e com rlast errado."""
    slave = await setup(dut)
    cases: list[tuple[str, dict[str, Any], bool, AccessOptions, int]] = [
        ("SLVERR in B", {"bresp": SLVERR}, True, AccessOptions(data=1), 1),
        ("SLVERR in R", {"rresp": SLVERR}, False, AccessOptions(), 1),
        ("early rlast", {"rlast_at": 1}, False, AccessOptions(line=True), 1),
        ("no rlast", {"rlast_at": 5}, False, AccessOptions(line=True), 1),
        ("a good access", {}, False, AccessOptions(line=True), 0),
    ]
    for name, fields, write, options, want in cases:
        slave.reply = Replies()
        for name_, value in fields.items():
            setattr(slave.reply, name_, value)
        err = (await access(dut, BASE + 0x20, write=write, options=options))[2]
        check_equal(err, want, name)


@cocotb.test()
async def test_a_response_before_the_request_is_not_taken(dut: Dut):
    """Verifica se o bready espera AW e W serem aceitos."""
    slave = await setup(dut, stall=4)
    slave.reply.early_b = True
    await access(
        dut, BASE + 0x90, write=True, options=AccessOptions(data=0x1234)
    )
    check_equal(len(slave.seen.w), 1)
    check_equal(slave.seen.early_taken, [])
    check_equal(slave.seen.problems, [])
