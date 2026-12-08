"""O master de debug da SDRAM.

O testbench faz o papel do host (um toggle de comando com o barramento
de comando mantido até o toggle de done virar) e do árbitro (responde o
toggle de requisição do master B a partir de um dicionário que
representa a memória). O timeout do master é um generic, reduzido pelo
tests.json.
"""

import zlib
from dataclasses import dataclass, field

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import Prng, check_equal, check_true
from tests.python.unittests.dut import Dut

CLK_NS = 10
TIMEOUT = 300  # Ciclos de clock que um comando pode levar.
ARBITER_DELAY = 3  # Ciclos de clock que o árbitro leva por requisição.
OP_NOP, OP_READ, OP_WRITE, OP_FILL, OP_COUNT, OP_READ_NEXT, OP_WRITE_NEXT = (
    range(7)
)
OP_CONTROL = 7
CTRL_HOLD, CTRL_CRC = 0, 1  # Subcomandos do op 7, em be.
CRC_WORDS = 20  # Palavras que o teste de CRC lê.
FILL_BASE, FILL_END = 0x100, 0x200  # Palavras que o fill do teste alcança.
ERROR = 0b010
INIT = 0b100
HOLD = 0b10000
ALL = 0xF
FILL_VALUE = 0xFEEDF00D
FILL_COUNT = 5


def merge(old: int, new: int, be: int) -> int:
    """Mescla bytes novos em uma palavra antiga por byte enable."""
    out = old
    for i in range(4):
        if (be >> i) & 1:
            out = (out & ~(0xFF << (8 * i))) | (new & (0xFF << (8 * i)))
    return out


@dataclass(eq=False)
class Arbiter:
    """Lado do árbitro, que serve o master B por um dicionário.

    Guarda o design, uma memória vazia e o log de requisições.
    """

    dut: Dut
    answer: bool = True
    memory: dict[int, int] = field(init=False, default_factory=dict[int, int])
    log: list[tuple[int, int, int, int]] = field(
        init=False, default_factory=list[tuple[int, int, int, int]]
    )

    async def run(self) -> None:
        """Responde a toda requisição do master B, para sempre."""
        dut = self.dut
        last = 0
        while True:
            await RisingEdge(dut.i_clk)
            req = int(dut.o_b_req_tog.value)
            if req == last or not self.answer:
                continue
            last = req
            we = int(dut.o_b_we.value)
            addr = int(dut.o_b_addr.value)
            wdata = int(dut.o_b_wdata.value)
            be = int(dut.o_b_be.value)
            self.log.append((we, addr, wdata, be))
            for _ in range(ARBITER_DELAY):
                await RisingEdge(dut.i_clk)
            if we:
                self.memory[addr] = merge(self.memory.get(addr, 0), wdata, be)
            dut.i_b_rdata.value = self.memory.get(addr, 0)
            dut.i_b_ack_tog.value = req


@dataclass(eq=False)
class Host:
    """O lado do host, que envia comandos e lê a resposta.

    Guarda o design e o toggle de comando.
    """

    dut: Dut
    tog: int = field(init=False, default=0)

    async def command(
        self, op: int, addr: int = 0, data: int = 0, be: int = ALL
    ) -> tuple[int, int, int]:
        """Envia um comando e devolve (status, palavra, dado lido)."""
        dut = self.dut
        dut.i_op.value = op
        dut.i_be.value = be
        dut.i_addr.value = addr
        dut.i_data.value = data
        self.tog ^= 1
        dut.i_cmd_tog.value = self.tog
        for _ in range(TIMEOUT * 4):
            await RisingEdge(dut.i_clk)
            await Timer(1, unit="ns")
            if int(dut.o_done_tog.value) == self.tog:
                return (
                    int(dut.o_rsp_status.value),
                    int(dut.o_rsp_addr.value),
                    int(dut.o_rsp_data.value),
                )
        raise AssertionError(f"command {op} never finished")


async def start(
    dut: Dut, init_done: bool = True, answer: bool = True
) -> tuple[Host, Arbiter]:
    """Inicia o clock, reinicia e inicia o lado do árbitro."""
    for signal in (
        dut.i_cmd_tog,
        dut.i_op,
        dut.i_be,
        dut.i_addr,
        dut.i_data,
        dut.i_b_ack_tog,
        dut.i_b_rdata,
    ):
        signal.value = 0
    dut.i_init_done.value = int(init_done)
    dut.i_rst.value = 1
    cocotb.start_soon(Clock(dut.i_clk, CLK_NS, unit="ns").start())
    for _ in range(4):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    arbiter = Arbiter(dut, answer)
    cocotb.start_soon(arbiter.run())
    for _ in range(4):
        await RisingEdge(dut.i_clk)
    return Host(dut), arbiter


@cocotb.test()
async def test_write_then_read(dut: Dut):
    """Verifica que a escrita chega ao árbitro e a leitura a devolve."""
    host, arbiter = await start(dut)
    await host.command(OP_WRITE, 0x1234, 0xCAFEBABE)
    check_equal(arbiter.log[-1], (1, 0x1234, 0xCAFEBABE, ALL))
    status, word, data = await host.command(OP_READ, 0x1234)
    check_equal((word, data), (0x1234, 0xCAFEBABE))
    check_equal(status & ERROR, 0, "no error")
    check_equal(arbiter.log[-1][0], 0, "a read is not a write")


@cocotb.test()
async def test_byte_enables_reach_the_arbiter(dut: Dut):
    """Verifica que os byte enables da escrita são repassados."""
    host, arbiter = await start(dut)
    for be in range(1, 16):
        await host.command(OP_WRITE, 0x40, 0x11223344)
        await host.command(OP_WRITE, 0x40, 0xA5B6C7D8, be)
        check_equal(arbiter.log[-1][3], be)
        check_equal(
            arbiter.memory[0x40],
            merge(0x11223344, 0xA5B6C7D8, be),
            f"{be:04b}",
        )


@cocotb.test()
async def test_nop_and_unknown_ops_finish_without_a_request(dut: Dut):
    """Verifica que o op 0 e os ops indefinidos nada fazem.

    Eles são reconhecidos.
    """
    host, arbiter = await start(dut)
    for op in (OP_NOP, 7, 12, 15):
        await host.command(op, 0x99, 0x1)
    check_equal(len(arbiter.log), 0, "no request for a nop")


@cocotb.test()
async def test_fill_writes_count_words(dut: Dut):
    """Verifica que o op 4 fixa a contagem e o op 3 preenche.

    O fill escreve essas palavras a partir de addr.
    """
    host, arbiter = await start(dut)
    await host.command(OP_COUNT, 0, FILL_COUNT)
    await host.command(OP_FILL, 0x100, FILL_VALUE)
    for i in range(FILL_COUNT):
        check_equal(arbiter.memory[0x100 + i], FILL_VALUE, f"word {i}")
    check_true(0x100 + FILL_COUNT not in arbiter.memory, "filled too much")
    _, word, _ = await host.command(OP_NOP)
    check_equal(word, 0x100 + FILL_COUNT - 1, "last word accessed")


@cocotb.test()
async def test_a_zero_count_fills_nothing(dut: Dut):
    """Verifica que um fill com contagem zero não envia requisição."""
    host, arbiter = await start(dut)
    await host.command(OP_COUNT, 0, 0)
    await host.command(OP_FILL, 0x200, FILL_VALUE)
    check_equal(len(arbiter.log), 0)


@cocotb.test()
async def test_next_word_commands_follow_the_last_access(dut: Dut):
    """Verifica que os ops 5 e 6 agem na palavra seguinte.

    É a palavra depois da última acessada.
    """
    host, arbiter = await start(dut)
    await host.command(OP_WRITE, 0x300, 0x01010101)
    await host.command(OP_WRITE_NEXT, 0, 0x02020202)
    await host.command(OP_WRITE_NEXT, 0, 0x03030303)
    check_equal(arbiter.memory[0x301], 0x02020202)
    check_equal(arbiter.memory[0x302], 0x03030303)
    await host.command(OP_READ, 0x300)
    _, word, data = await host.command(OP_READ_NEXT)
    check_equal((word, data), (0x301, 0x02020202))
    _, word, data = await host.command(OP_READ_NEXT)
    check_equal((word, data), (0x302, 0x03030303))


@cocotb.test()
async def test_status_reports_the_initialization(dut: Dut):
    """Verifica que o bit 2 do status segue a flag da SDRAM."""
    host, _ = await start(dut, init_done=False)
    status, _, _ = await host.command(OP_NOP)
    check_equal(status & INIT, 0, "not initialized")
    dut.i_init_done.value = 1
    for _ in range(4):
        await RisingEdge(dut.i_clk)
    status, _, _ = await host.command(OP_NOP)
    check_equal(status & INIT, INIT, "initialized")


@cocotb.test()
async def test_a_silent_arbiter_times_out_with_an_error(dut: Dut):
    """Verifica que sem resposta o comando é descartado e sinalizado."""
    host, _ = await start(dut, answer=False)
    status, _, _ = await host.command(OP_READ, 0x10)
    check_equal(status & ERROR, ERROR, "error flag")


@cocotb.test()
async def test_the_error_clears_with_the_next_command(dut: Dut):
    """Verifica que um bom comando após um timeout não reporta erro."""
    host, arbiter = await start(dut, answer=False)
    await host.command(OP_READ, 0x10)
    arbiter.answer = True
    await host.command(OP_WRITE, 0x20, 0x5)
    status, _, _ = await host.command(OP_NOP)
    check_equal(status & ERROR, 0, "error cleared")


def word_crc(words: list[int]) -> int:
    """Devolve o CRC-32 (zlib) de palavras em little-endian."""
    data = b"".join(w.to_bytes(4, "little") for w in words)
    return zlib.crc32(data)


@cocotb.test()
async def test_hold_follows_the_control_command(dut: Dut):
    """Verifica que o op 7 com be 0 levanta e solta o hold do core."""
    host, arbiter = await start(dut)
    check_equal(int(dut.o_core_hold.value), 0, "no hold after reset")
    status, _, _ = await host.command(OP_CONTROL, 0, 1, CTRL_HOLD)
    check_equal(int(dut.o_core_hold.value), 1, "hold raised")
    check_equal(status & HOLD, HOLD, "the status reports the hold")
    status, _, _ = await host.command(OP_NOP)
    check_equal(status & HOLD, HOLD, "the hold stays between commands")
    status, _, _ = await host.command(OP_CONTROL, 0, 0, CTRL_HOLD)
    check_equal(int(dut.o_core_hold.value), 0, "hold dropped")
    check_equal(status & HOLD, 0, "the status drops the hold")
    check_equal(len(arbiter.log), 0, "a hold does not touch the memory")


@cocotb.test()
async def test_the_reset_drops_the_hold(dut: Dut):
    """Verifica que o reset do módulo libera o core."""
    host, _ = await start(dut)
    await host.command(OP_CONTROL, 0, 1, CTRL_HOLD)
    check_equal(int(dut.o_core_hold.value), 1)
    dut.i_rst.value = 1
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await Timer(1, unit="ns")
    check_equal(int(dut.o_core_hold.value), 0, "released by the reset")


@cocotb.test()
async def test_crc32_matches_zlib(dut: Dut):
    """Verifica que o CRC da faixa é o zlib dos bytes little-endian."""
    host, arbiter = await start(dut)
    rng = Prng(5)
    words = [rng.getrandbits(32) for _ in range(CRC_WORDS)]
    for i, word in enumerate(words):
        arbiter.memory[0x500 + i] = word
    status, last, crc = await host.command(
        OP_CONTROL, 0x500, CRC_WORDS, CTRL_CRC
    )
    check_equal(crc, word_crc(words), f"crc {crc:08X}")
    check_equal(last, 0x500 + CRC_WORDS - 1, "last word read")
    check_equal(status & ERROR, 0, "no error")
    check_equal(len(arbiter.log), CRC_WORDS, "one read per word")
    check_true(all(entry[0] == 0 for entry in arbiter.log), "only reads")


@cocotb.test()
async def test_crc32_of_one_word_and_of_nothing(dut: Dut):
    """Verifica que uma palavra dá seu CRC e uma contagem zero dá 0."""
    host, arbiter = await start(dut)
    arbiter.memory[0x10] = 0x04030201
    _, _, crc = await host.command(OP_CONTROL, 0x10, 1, CTRL_CRC)
    check_equal(crc, zlib.crc32(bytes([1, 2, 3, 4])), "one word")
    before = len(arbiter.log)
    _, _, crc = await host.command(OP_CONTROL, 0x10, 0, CTRL_CRC)
    check_equal(crc, 0, "the CRC of no data")
    check_equal(len(arbiter.log), before, "no request for a count of zero")


@cocotb.test()
async def test_crc32_leaves_the_fill_count_alone(dut: Dut):
    """Verifica que a contagem do CRC não toca a contagem do fill."""
    host, arbiter = await start(dut)
    await host.command(OP_COUNT, 0, FILL_COUNT)
    await host.command(OP_CONTROL, 0x20, 3, CTRL_CRC)
    await host.command(OP_FILL, 0x100, FILL_VALUE)
    check_equal(
        sum(1 for a in arbiter.memory if FILL_BASE <= a < FILL_END), FILL_COUNT
    )


@cocotb.test()
async def test_crc32_of_a_silent_arbiter_is_an_error(dut: Dut):
    """Verifica que sem resposta o CRC é descartado e sinalizado."""
    host, _ = await start(dut, answer=False)
    status, _, _ = await host.command(OP_CONTROL, 0x10, 4, CTRL_CRC)
    check_equal(status & ERROR, ERROR, "error flag")


@cocotb.test()
async def test_the_other_control_subcommands_only_answer(dut: Dut):
    """Verifica que o seek JTAG e os ops livres não fazem nada."""
    host, arbiter = await start(dut)
    for sub in range(2, 8):
        await host.command(OP_CONTROL, 0x99, 0x1, sub)
    check_equal(len(arbiter.log), 0, "no request")
    check_equal(int(dut.o_core_hold.value), 0, "no hold")
