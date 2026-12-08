"""Testa o mem_range_decoder, com um mestre e até três memórias.

Os escravos são modelos com latências próprias. Um escravo tardio muda
o dado de leitura só na borda do advance, como a ponte da SDRAM, e os
outros mostram o dado novo enquanto o ready está alto, como o chip da
flash. As faixas vêm dos genéricos do testbench, então o mesmo módulo
roda com um e com três escravos.

Uma escrita passa pela mesma seleção e nunca muda o dado de leitura que
o mestre vê.

"""

from dataclasses import dataclass, field
from typing import NamedTuple

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import (
    Prng,
    check_equal,
    check_true,
)
from tests.python.unittests.dut import Dut

MASK32 = 0xFFFFFFFF
# Latência, em ciclos, de cada modelo de escravo.
LATENCY = (3, 11, 1)
# As caches chegam aos mesmos bytes por este alias da janela.
ALIAS = 0x20000000


class Config(NamedTuple):
    """Guarda as faixas do projeto sob teste.

    Attributes
    ----------
    starts : list of int
        Primeiro byte de cada faixa.
    ends : list of int
        Primeiro byte após cada faixa.
    late : list of bool
        Se cada escravo só muda o seu dado no advance.
    late_outside : bool
        Se uma leitura fora de toda faixa só mostra o seu zero após o
        advance.
    """

    starts: list[int]
    ends: list[int]
    late: list[bool]
    late_outside: bool

    def owner(self, addr: int) -> int | None:
        """Devolve o escravo de um endereço, ou None fora de todos."""
        offset = addr & 0x3FFFFFF
        for i in range(len(self.late)):
            if self.starts[i] <= offset < self.ends[i]:
                return i
        return None

    def edges(self) -> list[int]:
        """Devolve todo endereço onde uma faixa começa ou termina."""
        return sorted(set(self.starts + self.ends))


def read_config(dut: Dut) -> Config:
    """Lê as faixas dos genéricos do testbench."""
    count = int(dut.slaves.value)
    starts: list[int] = []
    ends: list[int] = []
    late: list[bool] = []
    next_kib = int(dut.base_kib.value)
    for i in range(count):
        size = int(getattr(dut, f"size{i}_kib").value)
        loose = getattr(dut, f"loose{i}").value.to_signed()
        first = next_kib if loose < 0 else loose
        next_kib = first + size
        starts.append(1024 * first)
        ends.append(1024 * (first + size))
        late.append(bool(getattr(dut, f"late{i}").value))
    return Config(starts, ends, late, bool(dut.late_outside.value))


def words_of(slave: int, addr: int, line: int) -> list[int]:
    """Devolve as palavras que um modelo de escravo responde."""
    if line:
        base = addr & ~15
        return [words_of(slave, base + 4 * i, 0)[0] for i in range(4)]
    return [((slave + 1) << 28) | (addr & 0x03FFFFFC)]


@dataclass
class Channel:
    """O estado de um escravo: o pedido em curso e o dado mostrado."""

    writing: bool = False
    left: int = 0
    state: str = "idle"
    pending: list[int] = field(default_factory=lambda: [0, 0, 0, 0])
    data: list[int] = field(default_factory=lambda: [0, 0, 0, 0])


@dataclass(eq=False)
class Slaves:
    """Reúne os modelos dos escravos, dirigidos juntos ciclo a ciclo.

    Os modelos se ligam ao DUT.
    """

    dut: Dut
    config: Config
    count: int = field(init=False)
    log: list[tuple[int, int, int]] = field(
        init=False, default_factory=list[tuple[int, int, int]]
    )
    writes: list[tuple[int, int, int, int, int, int]] = field(
        init=False, default_factory=list[tuple[int, int, int, int, int, int]]
    )
    chans: list[Channel] = field(init=False)

    def __post_init__(self) -> None:
        """Cria um estado ocioso para cada escravo."""
        self.count = len(self.config.late)
        self.chans = [Channel() for _ in range(self.count)]

    def _drive(self) -> None:
        ready = busy = rdata = rdata_x = 0
        for i in range(self.count):
            ready |= int(self.chans[i].state == "done") << i
            busy |= int(self.chans[i].state == "wait") << i
            rdata |= self.chans[i].data[0] << (32 * i)
            for k in range(3):
                rdata_x |= self.chans[i].data[k + 1] << (96 * i + 32 * k)
        self.dut.i_s_ready.value = ready
        self.dut.i_s_busy.value = busy
        self.dut.i_s_rdata.value = rdata
        self.dut.i_s_rdata_x.value = rdata_x

    def _accept(self, i: int, wren: int, addr: int, line: int) -> None:
        self.chans[i].writing = bool(wren)
        if wren:
            self.writes.append(
                (
                    i,
                    addr,
                    line,
                    int(self.dut.o_s_wdata.value),
                    int(self.dut.o_s_byteena.value),
                    int(self.dut.o_s_wdata_x.value),
                )
            )
        else:
            words = words_of(i, addr, line)
            self.chans[i].pending = words + [0] * (4 - len(words))
            self.log.append((i, addr, line))
        self.chans[i].state, self.chans[i].left = "wait", LATENCY[i]

    def _step(self, i: int, request: tuple[int, int, int, int, int]) -> None:
        rden, wren, advance, addr, line = request
        if self.chans[i].state == "idle" and (rden or wren):
            self._accept(i, wren, addr, line)
        elif self.chans[i].state == "wait":
            self.chans[i].left -= 1
            if self.chans[i].left == 0:
                self.chans[i].state = "done"
                self._show(i, early=True)
        elif self.chans[i].state == "done" and advance:
            self.chans[i].state = "idle"
            self._show(i, early=False)

    def _show(self, i: int, early: bool) -> None:
        if not self.chans[i].writing and not (early and self.config.late[i]):
            self.chans[i].data = self.chans[i].pending

    async def run(self) -> None:
        """Amostra o DUT a cada borda e dirige as respostas."""
        self._drive()
        while True:
            await RisingEdge(self.dut.i_clk)
            rden = int(self.dut.o_s_rden.value)
            wren = int(self.dut.o_s_wren.value)
            advance = int(self.dut.o_s_advance.value)
            addr = int(self.dut.o_s_addr.value)
            line = int(self.dut.o_s_line.value)
            for i in range(self.count):
                request = (
                    (rden >> i) & 1,
                    (wren >> i) & 1,
                    (advance >> i) & 1,
                    addr,
                    line,
                )
                self._step(i, request)
            self._drive()


async def tick(dut: Dut) -> None:
    """Avança um ciclo e deixa a lógica combinacional assentar."""
    await RisingEdge(dut.i_clk)
    await Timer(1, unit="ns")


async def start(dut: Dut) -> tuple[Config, Slaves]:
    """Inicia o clock e os escravos e reinicia o DUT."""
    config = read_config(dut)
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    dut.i_rst.value = 1
    inputs = ("i_rden", "i_line", "i_advance", "i_addr")
    writes = ("i_wren", "i_wdata", "i_byteena", "i_wdata_x")
    for name in (*inputs, *writes):
        getattr(dut, name).value = 0
    slaves = Slaves(dut, config)
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    cocotb.start_soon(slaves.run())
    await tick(dut)
    return config, slaves


def read_words(dut: Dut, line: int) -> list[int]:
    """Devolve o dado no lado do mestre do DUT."""
    words = [int(dut.o_rdata.value)]
    if line:
        x = int(dut.o_rdata_x.value)
        words += [(x >> (32 * i)) & MASK32 for i in range(3)]
    return words


class Master:
    """Modela um mestre de leitura que confere o que vê em cada pedido.

    O mestre se liga ao DUT e aos modelos dos escravos.
    """

    def __init__(self, dut: Dut, config: Config, slaves: Slaves):
        """Inicializa Master."""
        self.dut = dut
        self.config = config
        self.slaves = slaves
        self.last = [0, 0, 0, 0]
        self.previous: int | None = None

    async def read(
        self, addr: int, line: int, hold: int = 0, wander: bool = False
    ) -> int:
        """Roda uma transação e devolve os ciclos até o ready.

        Parameters
        ----------
        addr : int
            Endereço de byte do pedido.
        line : int
            1 para uma linha de quatro palavras.
        hold : int, optional
            Ciclos para manter o ready antes do advance.
        wander : bool, optional
            Muda o endereço com o pedido em andamento, e o escravo
            selecionado não pode mudar.

        Returns
        -------
        int
            Ciclos do pedido até o ready.
        """
        dut = self.dut
        owner = self.config.owner(addr)
        seen = len(self.slaves.log)
        dut.i_addr.value = addr
        dut.i_line.value = line
        dut.i_rden.value = 1
        await Timer(1, unit="ns")
        expected_rden = 0 if owner is None else 1 << owner
        check_equal(int(dut.o_s_rden.value), expected_rden, hex(addr))
        check_equal(int(dut.o_ready.value), 0, "no ready at the request")
        clocks = await self._wait_ready(owner, wander)
        dut.i_addr.value = addr
        self._check_ready(addr, line, owner)
        for _ in range(hold):
            await tick(dut)
            self._check_ready(addr, line, owner)
        await self._consume(expected_rden)
        self._check_done(addr, line, owner, seen)
        return clocks

    async def _consume(self, mask: int) -> None:
        """Avança um pedido pronto e o solta."""
        dut = self.dut
        dut.i_advance.value = 1
        await Timer(1, unit="ns")
        check_equal(int(dut.o_s_advance.value), mask, "advance")
        await tick(dut)
        for name in ("i_advance", "i_wren", "i_rden"):
            getattr(dut, name).value = 0
        await Timer(1, unit="ns")
        check_equal(int(dut.o_ready.value), 0, "ready drops on advance")

    async def _wait_write(self) -> int:
        """Devolve os ciclos até uma escrita ficar pronta."""
        for clocks in range(1, 100):
            await tick(self.dut)
            check_equal(read_words(self.dut, 1), self.last, "write keeps")
            if int(self.dut.o_ready.value) == 1:
                return clocks
        raise AssertionError("no ready")

    async def _wait_ready(self, owner: int | None, wander: bool) -> int:
        dut = self.dut
        expected_rden = 0 if owner is None else 1 << owner
        for clocks in range(1, 100):
            await tick(dut)
            if int(dut.o_ready.value) == 1:
                return clocks
            # O dado do pedido anterior se mantém na espera, a menos que
            # o mesmo escravo já esteja trabalhando de novo.
            if owner != self.previous:
                check_equal(read_words(dut, 1), self.last, "old data")
            if wander:
                dut.i_addr.value = self.config.edges()[clocks % 2] + 16
                await Timer(1, unit="ns")
            check_equal(int(dut.o_s_rden.value), expected_rden, "held")
        raise AssertionError("no ready")

    async def write(
        self, addr: int, line: int, data: int, byteena: int, both: bool
    ) -> int:
        """Roda uma escrita e devolve os ciclos até o ready.

        Parameters
        ----------
        addr : int
            Endereço de byte do pedido.
        line : int
            1 para uma linha de quatro palavras.
        data : int
            Quatro palavras a escrever, a palavra 0 nos bits baixos.
        byteena : int
            Habilitações de byte da palavra 0.
        both : bool
            Dirige o pedido de leitura junto, e a escrita vence.

        Returns
        -------
        int
            Ciclos do pedido até o ready.
        """
        dut = self.dut
        owner = self.config.owner(addr)
        seen = (len(self.slaves.log), len(self.slaves.writes))
        dut.i_addr.value = addr
        dut.i_line.value = line
        dut.i_wren.value = 1
        dut.i_rden.value = int(both)
        dut.i_wdata.value = data & MASK32
        dut.i_wdata_x.value = data >> 32
        dut.i_byteena.value = byteena
        await Timer(1, unit="ns")
        mask = 0 if owner is None else 1 << owner
        check_equal(int(dut.o_s_wren.value), mask, hex(addr))
        clocks = await self._wait_write()
        await self._consume(mask)
        check_equal(read_words(dut, 1), self.last, "data after the write")
        self._check_write(seen, owner, (addr, line, data, byteena))
        return clocks

    def _check_write(
        self,
        seen: tuple[int, int],
        owner: int | None,
        request: tuple[int, int, int, int],
    ) -> None:
        addr, line, data, byteena = request
        check_equal(len(self.slaves.log), seen[0], "no read request")
        count = seen[1]
        new = self.slaves.writes[count:]
        expected: list[tuple[int, int, int, int, int, int]] = []
        if owner is not None:
            word = data & MASK32
            expected.append((owner, addr, line, word, byteena, data >> 32))
        check_equal(new, expected, "one write, to the right slave")

    def _expected(self, addr: int, line: int, owner: int | None) -> list[int]:
        count = 4 if line else 1
        if owner is None:
            return [0] * count
        return words_of(owner, addr, line)

    def _check_ready(self, addr: int, line: int, owner: int | None) -> None:
        got = read_words(self.dut, line)
        late = self.config.late_outside
        if owner is not None:
            late = self.config.late[owner]
        if late:
            check_equal(got, self.last[: len(got)], "late slave: old data")
        else:
            check_equal(got, self._expected(addr, line, owner), hex(addr))

    def _check_done(
        self, addr: int, line: int, owner: int | None, seen: int
    ) -> None:
        got = read_words(self.dut, line)
        check_equal(got, self._expected(addr, line, owner), "after advance")
        full = got + [0] * (4 - len(got))
        self.last = full if line else [got[0], *self._tail(owner)]
        self.previous = owner
        new = self.slaves.log[seen:]
        expected: list[tuple[int, int, int]] = []
        if owner is not None:
            expected.append((owner, addr, line))
        check_equal(new, expected, "one request, to the right slave")

    def _tail(self, owner: int | None) -> list[int]:
        if owner is None:
            return [0, 0, 0]
        return self.slaves.chans[owner].data[1:]


async def master(dut: Dut) -> tuple[Config, Master]:
    """Prepara o DUT, seus escravos e o mestre."""
    config, slaves = await start(dut)
    return config, Master(dut, config, slaves)


@cocotb.test()
async def test_every_boundary(dut: Dut):
    """Lê a primeira e a última linha de cada faixa."""
    config, m = await master(dut)
    for i in range(len(config.late)):
        for addr in (config.starts[i], config.ends[i] - 16):
            await m.read(addr, 1)
            await m.read(addr + 12, 0)


@cocotb.test()
async def test_crossing_a_boundary(dut: Dut):
    """Percorre em sequência cada fronteira, em linhas e palavras."""
    config, m = await master(dut)
    for edge in config.edges():
        for line in (1, 0):
            step = 16 if line else 4
            for addr in range(edge - 3 * step, edge + 3 * step, step):
                await m.read(addr, line)


@cocotb.test()
async def test_outside_every_range(dut: Dut):
    """Verifica que um pedido fora responde zeros em um ciclo.

    Nenhum escravo é alcançado. Com faixas soltas, os buracos entre
    elas também ficam fora.
    """
    config, m = await master(dut)
    after = [a for a in config.ends if config.owner(a) is None]
    check_true(max(config.ends) in after, "past the last range")
    outside = (0, min(config.starts) - 4, *after, 0x3FFFFF0)
    await m.read(config.starts[0], 1)
    # O dado da leitura anterior se mantém até o ready, hole_wait ciclos
    # a mais, e um mestre que ainda copia uma linha não o vê mudar.
    clocks = 1 + int(dut.hole_wait.value)
    for addr in outside:
        await m.read(config.starts[0], 1)
        check_equal(await m.read(addr, 0), clocks, "clocks")
        check_equal(await m.read(addr, 1, hold=3), clocks, "clocks")
    check_equal(int(dut.o_busy.value), 0)


@cocotb.test()
async def test_the_upper_address_bits_are_ignored(dut: Dut):
    """Verifica que o alias das caches seleciona a mesma faixa."""
    config, m = await master(dut)
    for i in range(len(config.late)):
        await m.read(ALIAS + config.starts[i], 1)
        await m.read(0x40000000 + ALIAS + config.starts[i] + 4, 0)
    await m.read(ALIAS + max(config.ends), 1)


@cocotb.test()
async def test_latencies_and_a_held_ready(dut: Dut):
    """Verifica que cada escravo mantém a sua latência e o seu ready."""
    config, m = await master(dut)
    for i in range(len(config.late)):
        clocks = await m.read(config.starts[i], 1, hold=4)
        check_equal(clocks, LATENCY[i] + 1, f"slave {i}")


@cocotb.test()
async def test_the_selection_holds_while_the_address_moves(dut: Dut):
    """Verifica que um endereço móvel não muda o destino do pedido."""
    config, m = await master(dut)
    for i in range(len(config.late)):
        await m.read(config.starts[i] + 32, 1, wander=True)
    await m.read(max(config.ends) + 32, 0, wander=True)


@cocotb.test()
async def test_busy_is_any_slave(dut: Dut):
    """Verifica que o busy acompanha o escravo que está trabalhando."""
    config, slaves = await start(dut)
    m = Master(dut, config, slaves)
    check_equal(int(dut.o_busy.value), 0)
    task = cocotb.start_soon(m.read(config.starts[0], 0))
    await tick(dut)
    check_equal(int(dut.o_busy.value), 1)
    await task


@cocotb.test()
async def test_random_traffic(dut: Dut):
    """Faz linhas e palavras aleatórias, dentro e fora, com esperas."""
    config, m = await master(dut)
    rng = Prng(0x5EED)
    visited: set[int | None] = set()
    for _ in range(600):
        edge = rng.choice(config.edges())
        addr = edge + 4 * (rng.randrange(64) - 32)
        line = rng.randrange(2)
        if line:
            addr &= ~15
        visited.add(config.owner(addr))
        await m.read(
            addr,
            line,
            hold=rng.randrange(3),
            wander=rng.randrange(4) == 0,
        )
        for _ in range(rng.randrange(2)):
            await tick(dut)
    check_equal(len(visited), len(config.late) + 1, "every target")
    check_true(m.slaves.log, "the slaves were used")


@cocotb.test()
async def test_writes_reach_one_slave_and_keep_the_data(dut: Dut):
    """Escreve cada faixa após lê-la e ler outra."""
    config, m = await master(dut)
    count = len(config.late)
    for i in range(count):
        await m.read(config.starts[(i + 1) % count] + 16, 1)
        data = (0x44444444 << 96) | (0x33333333 << 64) | 0x2222222211111111
        await m.write(config.starts[i] + 8, 0, data, 0b0101, both=False)
        await m.write(config.starts[i], 1, data + i, 0b1111, both=True)
        await m.read(config.starts[i], 0)


@cocotb.test()
async def test_writes_outside_every_range_are_dropped(dut: Dut):
    """Verifica que uma escrita fora responde após a espera do buraco.

    Nenhum escravo é alcançado. Com faixas soltas, os buracos entre
    elas também ficam fora.
    """
    config, m = await master(dut)
    await m.read(config.starts[0], 1)
    after = [a for a in config.ends if config.owner(a) is None]
    expected = 1 + int(dut.hole_wait.value)
    for addr in (0, *after, 0x3FFFFF0):
        clocks = await m.write(addr, 0, 0x55AA55AA, 0b1111, both=False)
        check_equal(clocks, expected, "clocks")
    check_equal(len(m.slaves.writes), 0)


@cocotb.test()
async def test_random_reads_and_writes(dut: Dut):
    """Mistura leituras e escritas em volta das fronteiras."""
    config, m = await master(dut)
    rng = Prng(0xD00D)
    for _ in range(600):
        edge = rng.choice(config.edges())
        addr = edge + 4 * (rng.randrange(64) - 32)
        line = rng.randrange(2)
        if line:
            addr &= ~15
        if rng.randrange(2):
            data = 0
            for _ in range(4):
                data = (data << 32) | rng.randrange(1 << 30)
            await m.write(addr, line, data, rng.randrange(16), both=False)
        else:
            await m.read(addr, line, hold=rng.randrange(3))
    check_true(m.slaves.writes, "the slaves were written")
