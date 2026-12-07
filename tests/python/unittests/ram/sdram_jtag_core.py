"""A porta JTAG do debug da SDRAM.

O testbench faz o papel da instância Virtual JTAG (dirige os estados de
varredura) e do master de debug (responde um toggle de comando com um
toggle de done e uma resposta após alguns clocks). O registrador DEBUG
de 64 bits é selecionado pela instrução 1. Um comando entra e saem o
status, a última palavra e o dado lido do comando anterior.
"""

import cocotb
from cocotb.triggers import Timer

from tests.python.unittests import jtag
from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

MASTER_CLK_NS = 10
MASTER_DELAY = 6  # Clocks que o master leva para terminar um comando.
SLOW_DELAY = 4000  # Clocks de um master ocupado por algumas varreduras.
REGISTER_BITS = 64
BUSY, ERROR, INIT, OVERRUN = 1, 2, 4, 8
OP_NOP, OP_READ, OP_WRITE = 0, 1, 2
OP_CONTROL = 7
CTRL_SEEK = 2  # Subcomando do op 7 (em be) que move o ponteiro do stream.
STREAM_ERROR, HOLD = 0x10, 0x20  # Bits de status acima do overrun.
IR_DEBUG, IR_STREAM_WRITE, IR_STREAM_READ = 1, 2, 3
STREAM_WORDS = 128  # Palavras que um shift de stream move, no máximo.
FRAME_BITS = 64  # Bits do frame de status que abrem um shift de stream.
RESPONSE_ADDR = 0xABCDEF
RESPONSE_DATA = 0x600DF00D
RESPONSE_STATUS = 0b110  # Erro e inicializado, como o master reporta.


class Master:
    """O lado do master de debug, que termina todo comando enviado.

    Guarda o design, o atraso, o log e uma memória opcional. Com memória
    o master lê e escreve nela como o real e responde com a última
    palavra acessada, e sem memória a resposta é fixa.
    """

    def __init__(
        self,
        dut: Dut,
        delay: int = MASTER_DELAY,
        memory: dict[int, int] | None = None,
    ) -> None:
        """Inicializa Master."""
        self.dut = dut
        self.delay = delay
        self.memory = memory
        self.commands: list[tuple[int, int, int, int]] = []

    def _respond(self) -> None:
        """Define o dado de resposta para o comando recém-recebido."""
        dut = self.dut
        op, _be, addr, data = self.commands[-1]
        if self.memory is None:
            dut.i_rsp_addr.value = RESPONSE_ADDR
            dut.i_rsp_data.value = RESPONSE_DATA
            return
        word = addr | (op >> 3 & 1) << 24
        if op & 7 == OP_WRITE:
            self.memory[word] = data
        if op & 7 in (OP_READ, OP_WRITE):
            dut.i_rsp_addr.value = word & 0xFFFFFF
            dut.i_rsp_data.value = self.memory.get(word, 0)

    async def run(self) -> None:
        """Responde a todo comando, um clock de master por passo."""
        dut = self.dut
        last = int(dut.o_cmd_tog.value)
        while True:
            await Timer(MASTER_CLK_NS, unit="ns")
            tog = int(dut.o_cmd_tog.value)
            if tog == last:
                continue
            last = tog
            self.commands.append(
                (
                    int(dut.o_op.value),
                    int(dut.o_be.value),
                    int(dut.o_addr.value),
                    int(dut.o_data.value),
                )
            )
            for _ in range(self.delay):
                await Timer(MASTER_CLK_NS, unit="ns")
            self._respond()
            dut.i_rsp_status.value = RESPONSE_STATUS
            dut.i_done_tog.value = tog


async def tck(dut: Dut) -> None:
    """Dá um pulso de TCK ocioso."""
    await jtag.tck(dut, "")


async def load_ir(dut: Dut, value: int) -> None:
    """Carrega um valor no registrador de instrução."""
    await jtag.load_ir(dut, value, "")


async def scan(dut: Dut, length: int, value: int) -> int:
    """Captura, desloca `length` bits e atualiza; devolve os bits."""
    return await jtag.shift_dr(dut, length, value, "")


def command_word(op: int, addr: int = 0, data: int = 0, be: int = 0xF) -> int:
    """Empacota um comando no registrador DEBUG."""
    return (op << 60) | (be << 56) | (addr << 32) | data


async def debug(dut: Dut, word: int) -> tuple[int, int, int]:
    """Desloca um comando e devolve (status, palavra, dado).

    Os valores devolvidos são os do último comando.
    """
    out = await scan(dut, REGISTER_BITS, word)
    return out >> 56, (out >> 32) & 0xFFFFFF, out & 0xFFFFFFFF


async def settle(dut: Dut) -> tuple[int, int, int]:
    """Desloca NOPs até o comando anterior não estar mais ocupado."""
    for _ in range(50):
        status, addr, data = await debug(dut, command_word(OP_NOP))
        if not status & BUSY:
            return status, addr, data
    raise AssertionError("the command never finished")


async def start(
    dut: Dut,
    delay: int = MASTER_DELAY,
    memory: dict[int, int] | None = None,
) -> Master:
    """Inicia o lado do master e seleciona o registrador.

    O design não tem reset, então o master primeiro reporta done pelos
    comandos que um teste anterior deixou pendentes.
    """
    for name in ("cdr", "sdr", "udr", "uir"):
        getattr(dut, f"i_state_{name}").value = 0
    dut.i_tck.value = 0
    dut.i_tdi.value = 0
    await Timer(1, unit="ns")
    dut.i_ir_in.value = 0
    dut.i_done_tog.value = int(dut.o_cmd_tog.value)
    dut.i_rsp_addr.value = 0
    dut.i_rsp_data.value = 0
    dut.i_rsp_status.value = 0
    master = Master(dut, delay, memory)
    cocotb.start_soon(master.run())
    for _ in range(4):
        await tck(dut)
    await load_ir(dut, 1)
    return master


@cocotb.test()
async def test_a_command_reaches_the_master(dut: Dut):
    """Verifica que os campos do DEBUG saem no barramento de comando."""
    master = await start(dut)
    await debug(dut, command_word(OP_WRITE, 0x123456, 0xCAFEBABE, 0x9))
    await settle(dut)
    check_equal(master.commands, [(OP_WRITE, 0x9, 0x123456, 0xCAFEBABE)])


@cocotb.test()
async def test_the_response_comes_out_of_the_next_scan(dut: Dut):
    """Verifica que a varredura seguinte mostra o resultado.

    O resultado é o status, a palavra e o dado.
    """
    await start(dut)
    await debug(dut, command_word(OP_READ, 0x42))
    status, addr, data = await settle(dut)
    check_equal((addr, data), (RESPONSE_ADDR, RESPONSE_DATA))
    check_equal(status & (ERROR | INIT), RESPONSE_STATUS)
    check_equal(status & BUSY, 0)


@cocotb.test()
async def test_a_nop_only_reads_the_status(dut: Dut):
    """Verifica que uma varredura com op 0 não envia nada ao master."""
    master = await start(dut)
    for _ in range(3):
        await debug(dut, command_word(OP_NOP, 0x77, 0x88))
    check_equal(len(master.commands), 0)


@cocotb.test()
async def test_a_command_during_a_busy_master_is_dropped(dut: Dut):
    """Verifica que o comando com master ocupado liga o overrun.

    O comando se perde.
    """
    master = await start(dut, SLOW_DELAY)
    await debug(dut, command_word(OP_WRITE, 0x1, 0x11))
    status, _, _ = await debug(dut, command_word(OP_WRITE, 0x2, 0x22))
    check_equal(status & BUSY, BUSY, "busy right after a command")
    await settle(dut)
    check_equal(len(master.commands), 1, "second command dropped")
    status, _, _ = await debug(dut, command_word(OP_NOP))
    check_equal(status & OVERRUN, OVERRUN, "overrun reported")


@cocotb.test()
async def test_the_overrun_clears_with_an_accepted_command(dut: Dut):
    """Verifica que o próximo comando aceito tira a flag de overrun."""
    master = await start(dut, SLOW_DELAY)
    await debug(dut, command_word(OP_WRITE, 0x1, 0x11))
    await debug(dut, command_word(OP_WRITE, 0x2, 0x22))
    await settle(dut)
    await debug(dut, command_word(OP_WRITE, 0x3, 0x33))
    await settle(dut)
    status, _, _ = await debug(dut, command_word(OP_NOP))
    check_equal(status & OVERRUN, 0, "overrun cleared")
    check_equal([c[2] for c in master.commands], [0x1, 0x3])


@cocotb.test()
async def test_other_instructions_select_the_bypass(dut: Dut):
    """Verifica que com outra instrução o registrador é de 1 bit."""
    master = await start(dut)
    await load_ir(dut, 0)
    out = await scan(dut, 8, 0b10110010)
    check_equal(out & 0xFE, 0b01100100 & 0xFE, "bypass delays by one bit")
    check_equal(len(master.commands), 0, "nothing sent")
    await load_ir(dut, 1)
    await debug(dut, command_word(OP_READ, 0x9))
    await settle(dut)
    check_true(len(master.commands) == 1, "the register is back")


async def stream_write(dut: Dut, words: list[int]) -> int:
    """Desloca as palavras ao stream e devolve o frame."""
    await load_ir(dut, IR_STREAM_WRITE)
    value = sum(w << (32 * i) for i, w in enumerate(words))
    out = await scan(dut, 32 * len(words), value)
    await load_ir(dut, IR_DEBUG)
    return out & ((1 << FRAME_BITS) - 1)


async def stream_read(dut: Dut, count: int) -> tuple[int, list[int]]:
    """Tira `count` palavras do registrador de stream.

    Devolve o frame de status e as palavras.
    """
    await load_ir(dut, IR_STREAM_READ)
    out = await scan(dut, FRAME_BITS + 32 * count, 0)
    await load_ir(dut, IR_DEBUG)
    frame = out & ((1 << FRAME_BITS) - 1)
    words = [(out >> (FRAME_BITS + 32 * i)) & 0xFFFFFFFF for i in range(count)]
    return frame, words


async def seek(dut: Dut, addr: int) -> None:
    """Aponta o stream para uma palavra, com 25 bits de endereço."""
    await debug(
        dut,
        command_word(
            OP_CONTROL | (addr >> 24 & 1) << 3, addr & 0xFFFFFF, 0, CTRL_SEEK
        ),
    )


async def read_status(dut: Dut) -> int:
    """Devolve o byte de status do registrador DEBUG."""
    return (await debug(dut, command_word(OP_NOP)))[0]


@cocotb.test()
async def test_seek_only_moves_the_pointer(dut: Dut):
    """Verifica que o seek não é repassado e inicia o stream.

    O stream começa no endereço do seek.
    """
    master = await start(dut, memory={})
    await seek(dut, 0x123456)
    check_equal(len(master.commands), 0, "the master saw the seek")
    await stream_write(dut, [0xA0A0A0A0, 0x0B0B0B0B, 0xC0C0C0C0])
    await settle(dut)
    check_equal(
        [(c[0], c[1], c[2], c[3]) for c in master.commands],
        [
            (OP_WRITE, 0xF, 0x123456 + i, w)
            for i, w in enumerate([0xA0A0A0A0, 0x0B0B0B0B, 0xC0C0C0C0])
        ],
    )


@cocotb.test()
async def test_a_stream_write_moves_the_pointer_between_shifts(dut: Dut):
    """Verifica que dois shifts seguidos escrevem palavras seguidas."""
    memory: dict[int, int] = {}
    await start(dut, memory=memory)
    await seek(dut, 0x40)
    first = [0x1000 + i for i in range(32)]
    second = [0x2000 + i for i in range(32)]
    await stream_write(dut, first)
    await settle(dut)
    await stream_write(dut, second)
    await settle(dut)
    check_equal(
        [memory[0x40 + i] for i in range(64)],
        first + second,
        "the words are consecutive",
    )
    check_equal(await read_status(dut) & STREAM_ERROR, 0, "no stream error")


@cocotb.test()
async def test_a_stream_write_of_the_largest_burst(dut: Dut):
    """Verifica que 4096 bits são 128 palavras e o resto é ignorado."""
    memory: dict[int, int] = {}
    master = await start(dut, memory=memory)
    await seek(dut, 0)
    words = [0xFACE0000 + i for i in range(STREAM_WORDS + 3)]
    await stream_write(dut, words)
    await settle(dut)
    check_equal(len(master.commands), STREAM_WORDS, "only 128 words")
    check_equal([memory[i] for i in range(STREAM_WORDS)], words[:STREAM_WORDS])
    check_true(STREAM_WORDS not in memory, "a 129th word was written")


@cocotb.test()
async def test_a_partial_word_is_not_written(dut: Dut):
    """Verifica que bits que não fecham uma palavra não enviam nada."""
    master = await start(dut, memory={})
    await seek(dut, 8)
    await load_ir(dut, IR_STREAM_WRITE)
    await scan(dut, 31, 0x7FFFFFFF)
    await load_ir(dut, IR_DEBUG)
    await settle(dut)
    check_equal(len(master.commands), 0)


@cocotb.test()
async def test_a_stream_read_returns_the_words_in_order(dut: Dut):
    """Verifica que as palavras saem após o frame de status.

    Elas vêm a partir do ponteiro.
    """
    memory = {0x80 + i: 0xBEEF0000 + i for i in range(3 * STREAM_WORDS)}
    await start(dut, memory=memory)
    await seek(dut, 0x80)
    frame, words = await stream_read(dut, 5)
    check_equal(words, [memory[0x80 + i] for i in range(5)])
    check_equal((frame >> 56) & (BUSY | STREAM_ERROR), 0, "clean frame")
    frame, words = await stream_read(dut, STREAM_WORDS)
    check_equal(
        words,
        [memory[0x85 + i] for i in range(STREAM_WORDS)],
        "the second shift continues the first",
    )
    check_equal(await read_status(dut) & STREAM_ERROR, 0, "no stream error")


@cocotb.test()
async def test_a_seek_reaches_the_upper_half_of_a_128_mb_sdram(dut: Dut):
    """Verifica que o bit 24 do ponteiro vem com o seek.

    Ele vai para a leitura.
    """
    memory = {(1 << 24) + 7: 0x13572468, 7: 0x0}
    master = await start(dut, memory=memory)
    await seek(dut, (1 << 24) + 7)
    _, words = await stream_read(dut, 1)
    check_equal(words, [0x13572468])
    check_true(master.commands[0][0] & 8, "bit 24 of the address in op")


@cocotb.test()
async def test_a_slow_master_flags_the_stream_error(dut: Dut):
    """Verifica que a palavra com o master ocupado é perdida.

    Ela é sinalizada.
    """
    master = await start(dut, SLOW_DELAY, memory={})
    await seek(dut, 0)
    await stream_write(dut, [1, 2, 3])
    await settle(dut)
    check_equal(len(master.commands), 1, "the others were dropped")
    check_equal(
        await read_status(dut) & STREAM_ERROR, STREAM_ERROR, "error flag"
    )
    await debug(dut, command_word(OP_WRITE, 0x5, 0x5))
    await settle(dut)
    check_equal(
        await read_status(dut) & STREAM_ERROR,
        0,
        "an accepted command clears it",
    )


@cocotb.test()
async def test_a_late_read_word_is_flagged(dut: Dut):
    """Verifica que uma leitura sem a primeira palavra é sinalizada."""
    await start(dut, SLOW_DELAY, memory={0: 5})
    await seek(dut, 0)
    await stream_read(dut, 2)
    await settle(dut)
    check_equal(
        await read_status(dut) & STREAM_ERROR, STREAM_ERROR, "error flag"
    )


@cocotb.test()
async def test_a_wrong_word_in_a_stream_read_is_flagged(dut: Dut):
    """Verifica que o master responde palavra diferente da pedida."""
    await start(dut)  # A resposta fixa nunca é a palavra do ponteiro.
    await seek(dut, 0x10)
    await stream_read(dut, 2)
    await settle(dut)
    check_equal(
        await read_status(dut) & STREAM_ERROR, STREAM_ERROR, "error flag"
    )


@cocotb.test()
async def test_the_stream_error_clears_when_a_stream_starts(dut: Dut):
    """Verifica que o frame de um novo stream mostra o erro antigo.

    Depois ele o descarta.
    """
    master = await start(dut, SLOW_DELAY, memory={})
    await seek(dut, 0)
    await stream_write(dut, [1, 2])
    await settle(dut)
    master.delay = MASTER_DELAY
    frame = await stream_write(dut, [3, 4])
    check_equal(
        (frame >> 56) & STREAM_ERROR, STREAM_ERROR, "the old error shows"
    )
    await settle(dut)
    check_equal(await read_status(dut) & STREAM_ERROR, 0, "dropped after")


@cocotb.test()
async def test_the_status_reports_the_hold_of_the_master(dut: Dut):
    """Verifica que o bit 4 do status do master é o bit 5 do frame."""
    await start(dut)
    dut.i_rsp_status.value = RESPONSE_STATUS | 0x10
    got = await read_status(dut)
    check_equal(got & HOLD, HOLD, f"{got:#x}")


@cocotb.test()
async def test_the_control_commands_other_than_seek_reach_the_master(
    dut: Dut,
):
    """Verifica que hold e CRC vão ao master como qualquer comando."""
    master = await start(dut)
    await debug(dut, command_word(OP_CONTROL, 0, 1, 0))
    await settle(dut)
    await debug(dut, command_word(OP_CONTROL, 0x10, 5, 1))
    await settle(dut)
    check_equal(
        master.commands,
        [(OP_CONTROL, 0, 0, 1), (OP_CONTROL, 1, 0x10, 5)],
    )
