"""flash_jtag_core.

A porta JTAG do carregador das instruções, isolada: o testbench faz o
papel da instância Virtual JTAG (o clock, o dado de entrada e os estados
de varredura) e do carregador atrás da porta, que responde a cada
comando ecoando o toggle e uma resposta configurável.

"""

import cocotb
from cocotb.triggers import Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut
from tests.python.unittests.jtag import load_ir, shift_dr

IR_CMD, IR_STREAM = 1, 2
OP_NOP, OP_HALT, OP_WRITE, OP_READ, OP_SUMMARY, OP_CURSOR = 0, 1, 3, 4, 5, 6
BUSY, STOPPED, REFUSED, OVERRUN = 1, 2, 4, 8
WORD_MASK = 0xFFFFFFFF
PORT = ""  # Os sinais são i_tck, i_tdi e assim por diante, sem prefixo.
SETTLE_NS = 1


class Loader:
    """Carregador atrás da porta: registra e responde aos comandos.

    O parâmetro `answers` falso deixa a porta ocupada.
    """

    def __init__(self, dut: Dut, answers: bool = True) -> None:
        """Inicializa Loader."""
        self.dut = dut
        self.answers = answers
        self.commands: list[tuple[int, int, int]] = []
        self.rsp: tuple[int, int, int] = (0, 0, 0)

    async def run(self) -> None:
        """Registra cada comando e, se pedido, o confirma."""
        while True:
            await self.dut.o_cmd_tog.value_change
            await Timer(SETTLE_NS, unit="ns")
            self.commands.append(
                (
                    int(self.dut.o_op.value),
                    int(self.dut.o_addr.value),
                    int(self.dut.o_data.value),
                )
            )
            if self.answers:
                self.respond()

    def respond(self) -> None:
        """Responde ao último comando com a resposta configurada."""
        addr, data, status = self.rsp
        self.dut.i_rsp_addr.value = addr
        self.dut.i_rsp_data.value = data
        self.dut.i_rsp_status.value = status
        self.dut.i_done_tog.value = int(self.dut.o_cmd_tog.value)


async def start(dut: Dut, answers: bool = True) -> Loader:
    """Estaciona as entradas, inicia o carregador e seleciona CMD."""
    started = dut.o_cmd_tog.value.is_resolvable
    dut.i_tck.value = 0
    dut.i_tdi.value = 0
    dut.i_ir_in.value = 0
    for name in ("cdr", "sdr", "udr", "uir"):
        getattr(dut, f"i_state_{name}").value = 0
    # O core mantém o estado do teste anterior, então toma o toggle que
    # o carregador teria respondido, para a porta não ficar ocupada.
    dut.i_done_tog.value = int(dut.o_cmd_tog.value) if started else 0
    dut.i_rsp_addr.value = 0
    dut.i_rsp_data.value = 0
    dut.i_rsp_status.value = 0
    await Timer(SETTLE_NS, unit="ns")
    loader = Loader(dut, answers)
    cocotb.start_soon(loader.run())
    for _ in range(3):
        await load_ir(dut, IR_CMD, PORT)
    return loader


async def command(dut: Dut, op: int, addr: int = 0, data: int = 0):
    """Desloca um comando para CMD e devolve (status, end., dado)."""
    value = (op << 60) | ((addr & 0xFFFFFF) << 32) | (data & WORD_MASK)
    out = await shift_dr(dut, 64, value, PORT)
    return out >> 56, (out >> 32) & 0xFFFFFF, out & WORD_MASK


async def settle(dut: Dut):
    """Lê o status até a porta deixar de estar ocupada."""
    for _ in range(10):
        status, addr, data = await command(dut, OP_NOP)
        if not status & BUSY:
            return status, addr, data
    raise AssertionError("the port stayed busy")


async def stream(dut: Dut, words: list[int], lead: int = 0):
    """Desloca palavras após `lead` zeros e um bit de início."""
    await load_ir(dut, IR_STREAM, PORT)
    bits = 1 | sum(w << (1 + 32 * i) for i, w in enumerate(words))
    await shift_dr(dut, lead + 1 + 32 * len(words), bits << lead, PORT)
    await load_ir(dut, IR_CMD, PORT)


@cocotb.test()
async def test_a_command_reaches_the_loader(dut: Dut):
    """Verifica que os campos de um comando deslocado são entregues."""
    loader = await start(dut)
    await command(dut, OP_WRITE, 0x123456, 0xCAFEBABE)
    check_equal(loader.commands, [(OP_WRITE, 0x123456, 0xCAFEBABE)])
    await settle(dut)
    await command(dut, OP_HALT)
    check_equal(loader.commands[-1][0], OP_HALT)


@cocotb.test()
async def test_a_nop_only_reads_the_status(dut: Dut):
    """Verifica que o op 0 não envia nada e mostra a última resposta."""
    loader = await start(dut)
    loader.rsp = (0xABCDEF, 0x0BADF00D, 0x03)
    await command(dut, OP_SUMMARY)
    status, addr, data = await settle(dut)
    check_equal(loader.commands, [(OP_SUMMARY, 0, 0)])
    check_equal((addr, data), (0xABCDEF, 0x0BADF00D))
    check_equal(status & (STOPPED | REFUSED), STOPPED | REFUSED)


@cocotb.test()
async def test_the_port_is_busy_until_the_loader_answers(dut: Dut):
    """Verifica que busy sobe com o comando e cai com a resposta."""
    loader = await start(dut, answers=False)
    await command(dut, OP_HALT)
    status, _, _ = await command(dut, OP_NOP)
    check_equal(status & BUSY, BUSY, "no answer yet")
    loader.respond()
    status, _, _ = await settle(dut)
    check_equal(status & BUSY, 0)


@cocotb.test()
async def test_a_command_while_busy_is_dropped_and_flagged(dut: Dut):
    """Verifica o overrun: o segundo comando é perdido e sinalizado."""
    loader = await start(dut, answers=False)
    await command(dut, OP_WRITE, 1, 0x11)
    await command(dut, OP_WRITE, 2, 0x22)
    status, _, _ = await command(dut, OP_NOP)
    check_equal(status & OVERRUN, OVERRUN)
    check_equal(loader.commands, [(OP_WRITE, 1, 0x11)])
    loader.respond()
    loader.answers = True
    await settle(dut)
    await command(dut, OP_WRITE, 3, 0x33)
    status, _, _ = await settle(dut)
    check_equal(status & OVERRUN, 0, "the next command clears the flag")
    check_equal(loader.commands[-1], (OP_WRITE, 3, 0x33))


@cocotb.test()
async def test_the_stream_writes_from_the_cursor(dut: Dut):
    """Verifica que o comando de cursor posiciona as palavras."""
    loader = await start(dut)
    await command(dut, OP_CURSOR, 0x000040)
    check_equal(loader.commands, [], "the cursor is resolved here")
    await stream(dut, [0xA0A0A0A0, 0x0000FFFF, 0x80000001])
    check_equal(
        loader.commands,
        [
            (OP_WRITE, 0x40, 0xA0A0A0A0),
            (OP_WRITE, 0x41, 0x0000FFFF),
            (OP_WRITE, 0x42, 0x80000001),
        ],
    )


@cocotb.test()
async def test_bits_before_the_start_and_a_short_word_are_dropped(dut: Dut):
    """Verifica o enquadramento: zeros iniciais e cauda incompleta."""
    loader = await start(dut)
    await command(dut, OP_CURSOR, 7)
    await stream(dut, [0x600DF00D], lead=5)
    await load_ir(dut, IR_STREAM, PORT)
    await shift_dr(dut, 20, 0xFFFFF, PORT)
    check_equal(loader.commands, [(OP_WRITE, 7, 0x600DF00D)])


@cocotb.test()
async def test_a_write_or_read_command_moves_the_cursor(dut: Dut):
    """Verifica que escritas e leituras de CMD movem o cursor."""
    loader = await start(dut)
    await command(dut, OP_WRITE, 0x10, 0x1)
    await settle(dut)
    await stream(dut, [0x2])
    await command(dut, OP_READ, 0x30)
    await settle(dut)
    await stream(dut, [0x3])
    check_equal(
        loader.commands,
        [
            (OP_WRITE, 0x10, 0x1),
            (OP_WRITE, 0x11, 0x2),
            (OP_READ, 0x30, 0),
            (OP_WRITE, 0x31, 0x3),
        ],
    )


@cocotb.test()
async def test_other_instructions_are_a_one_bit_bypass(dut: Dut):
    """Verifica que uma instrução não usada atrasa o dado em um bit."""
    await start(dut)
    await load_ir(dut, 3, PORT)
    pattern = 0b1011001110001
    out = await shift_dr(dut, 13, pattern, PORT)
    check_true(out & 1 == 0, "the bypass register starts at zero")
    check_equal(out >> 1, pattern & ((1 << 12) - 1))
