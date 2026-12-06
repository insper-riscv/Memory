"""nor_flash_ctrl.

O controlador da NOR FLASH paralela contra o modelo do chip: o contrato
do chip de flash (leituras de palavra e de linha), os comandos K4
(apagar um setor, programar uma página, proteger) e as contagens de
ciclos dos generics de tempo. O modelo do chip falha a simulação quando
o controlador quebra um tempo do chip, então um teste que termina
também provou o tempo.

"""

import math

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import Prng, check_equal
from tests.python.unittests.dut import Dut

WREN, ERASE, PROGRAM, PROTECT, UNPROTECT = 1, 2, 3, 4, 5
SIZE = 65536
SECTOR = 4096
PAGE = 64
BASE = 0x20000000
MASK32 = 0xFFFFFFFF


def pattern(addr: int) -> int:
    """Retorna o byte inicial do modelo do chip em um endereço."""
    return ((((addr * 0x9E3779B1) & MASK32) ^ 0x5A5A1234) >> 24) & 0xFF


class Chip:
    """Conteúdo de referência do chip, com o padrão do modelo."""

    def __init__(self) -> None:
        """Inicializa Chip."""
        self.mem = bytearray(pattern(a) for a in range(SIZE))

    def erase(self, addr: int) -> None:
        """Põe em um o setor do endereço."""
        first = addr & (SIZE - 1) & ~(SECTOR - 1)
        end = first + SECTOR
        self.mem[first:end] = b"\xff" * SECTOR

    def program(self, addr: int, words: list[int]) -> None:
        """Faz AND das palavras do buffer na página do endereço."""
        first = addr & (SIZE - 1) & ~(PAGE - 1)
        for i, word in enumerate(words):
            for b in range(4):
                self.mem[first + 4 * i + b] &= (word >> (8 * b)) & 0xFF

    def word(self, addr: int) -> int:
        """Retorna a palavra em um endereço de byte."""
        end = addr + 4
        return int.from_bytes(self.mem[addr:end], "little")

    def line(self, addr: int) -> list[int]:
        """Retorna as quatro palavras da linha que contém o endereço."""
        base = addr & ~15
        return [self.word(base + 4 * i) for i in range(4)]


# O chip mantém o conteúdo de um teste para o outro, e a referência
# também.
CHIP = Chip()


def cycles(t_ns: int, period: int, margin: int = 0) -> int:
    """Retorna o número de clocks que cobrem um tempo."""
    return max(1, math.ceil((t_ns + margin) / period))


def generic(dut: Dut, name: str) -> int:
    """Retorna um generic inteiro do projeto."""
    return int(getattr(dut, name).value)


async def start(dut: Dut):
    """Inicia o clock e reinicia o DUT."""
    period = generic(dut, "clk_period_ns")
    cocotb.start_soon(Clock(dut.i_clk, period, unit="ns").start())
    dut.i_rst.value = 1
    for name in ("i_rden", "i_line", "i_advance", "i_cmd_valid", "i_buf_we"):
        getattr(dut, name).value = 0
    dut.i_addr.value = 0
    dut.i_cmd_op.value = 0
    dut.i_cmd_addr.value = 0
    dut.i_buf_widx.value = 0
    dut.i_buf_wdata.value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await RisingEdge(dut.i_clk)
    await wait_idle(dut)


async def wait_idle(dut: Dut, limit: int = 40000):
    """Espera o controlador aceitar comandos."""
    for _ in range(limit):
        await Timer(1, unit="ns")
        if int(dut.o_cmd_busy.value) == 0:
            return
        await RisingEdge(dut.i_clk)
    raise AssertionError("o_cmd_busy never fell")


async def read(dut: Dut, addr: int, line: int, timeout: int = 400):
    """Mantém um pedido até o ready e então avança.

    Retorna as palavras lidas e os clocks de ocupado.
    """
    dut.i_addr.value = addr
    dut.i_line.value = line
    dut.i_rden.value = 1
    busy = 0
    for _ in range(timeout):
        await RisingEdge(dut.i_clk)
        await Timer(1, unit="ns")
        busy += int(dut.o_busy.value)
        if int(dut.o_ready.value) == 1:
            check_equal(int(dut.o_busy.value), 0, "busy and ready together")
            words = [int(dut.o_rdata.value)]
            if line:
                x = int(dut.o_rdata_x.value)
                words += [(x >> (32 * i)) & MASK32 for i in range(3)]
            # O dado e o ready se mantêm até o pedido avançar.
            await RisingEdge(dut.i_clk)
            await Timer(1, unit="ns")
            check_equal(int(dut.o_ready.value), 1, "ready has to hold")
            check_equal(int(dut.o_rdata.value), words[0], "data has to hold")
            dut.i_rden.value = 0
            dut.i_advance.value = 1
            await RisingEdge(dut.i_clk)
            await Timer(1, unit="ns")
            dut.i_advance.value = 0
            check_equal(int(dut.o_ready.value), 0, "ready drops on advance")
            return words, busy
    raise AssertionError(f"no ready for {addr:#x}")


async def command(dut: Dut, op: int, addr: int = 0):
    """Envia um comando durante um clock."""
    dut.i_cmd_valid.value = 1
    dut.i_cmd_op.value = op
    dut.i_cmd_addr.value = addr
    await RisingEdge(dut.i_clk)
    dut.i_cmd_valid.value = 0
    await Timer(1, unit="ns")


async def fill_buffer(dut: Dut, words: list[int]):
    """Escreve no buffer as palavras de uma página."""
    for index in range(PAGE // 4):
        dut.i_buf_we.value = 1
        dut.i_buf_widx.value = index
        dut.i_buf_wdata.value = words[index] if index < len(words) else MASK32
        await RisingEdge(dut.i_clk)
    dut.i_buf_we.value = 0
    await Timer(1, unit="ns")


async def erase(dut: Dut, chip: Chip, addr: int) -> list[tuple[int, int, int]]:
    """Executa WREN e apaga no chip e na referência."""
    pulses = await run_op(dut, ERASE, addr)
    chip.erase(addr)
    return pulses


async def program(dut: Dut, chip: Chip, addr: int, words: list[int]):
    """Enche o buffer, executa WREN e programa nos dois modelos."""
    await fill_buffer(dut, words)
    pulses = await run_op(dut, PROGRAM, addr)
    chip.program(addr, words)
    return pulses


async def run_op(dut: Dut, op: int, addr: int) -> list[tuple[int, int, int]]:
    """Arma o latch, envia o comando e espera o fim.

    Retorna as invalidações; cada pulso é (ciclos ocupado, primeiro,
    último).
    """
    await command(dut, WREN)
    check_equal(int(dut.o_wel.value), 1, "latch armed")
    await command(dut, op, addr)
    pulses: list[tuple[int, int, int]] = []
    for busy in range(2_000_000):
        await Timer(1, unit="ns")
        if int(dut.o_inval_valid.value) == 1:
            pulses.append(
                (
                    busy,
                    int(dut.o_inval_first.value),
                    int(dut.o_inval_last.value),
                )
            )
            check_equal(
                int(dut.o_cmd_busy.value), 0, "busy drops with the pulse"
            )
            check_equal(int(dut.o_wel.value), 0, "latch drops with the pulse")
            return pulses
        await RisingEdge(dut.i_clk)
    raise AssertionError("the operation never ended")


async def check_line(dut: Dut, chip: Chip, addr: int):
    """Lê uma linha e compara com a referência."""
    words, _ = await read(dut, addr, 1)
    check_equal(
        [hex(w) for w in words],
        [hex(w) for w in chip.line(addr)],
        f"line {addr:#x}",
    )


@cocotb.test()
async def test_read_latency_follows_the_timing_generics(dut: Dut):
    """Verifica pela fórmula os clocks de ocupado de palavra e linha."""
    await start(dut)
    period = generic(dut, "clk_period_ns")
    margin = generic(dut, "margin_ns")
    n_first = cycles(generic(dut, "t_acc_ns"), period, margin)
    n_next = cycles(generic(dut, "t_pacc_ns"), period, margin)
    chip = CHIP
    words, busy = await read(dut, 0x1234, 0)
    check_equal(words, [chip.word(0x1234)], "word")
    check_equal(busy, n_first + 3 * n_next, "word latency")
    words, busy = await read(dut, 0x2230, 1)
    check_equal(words, chip.line(0x2230), "line")
    check_equal(busy, n_first + 15 * n_next, "line latency")


@cocotb.test()
async def test_random_reads_match_the_reference(dut: Dut):
    """Verifica leituras aleatórias de palavra e linha no padrão."""
    await start(dut)
    chip = CHIP
    prng = Prng(0x4E4F52)
    for n in range(60):
        addr = prng.randrange(SIZE) if n % 2 else (prng.randrange(SIZE) & ~3)
        line = n % 3 == 0
        words, _ = await read(dut, addr, int(line))
        want = chip.line(addr) if line else [chip.word(addr & ~3)]
        check_equal(words, want, f"read {addr:#x} line={line}")


@cocotb.test()
async def test_out_of_window_reads_zero(dut: Dut):
    """Verifica que ler além do chip de 64 KB devolve zero."""
    await start(dut)
    words, _ = await read(dut, 0x20010, 1)
    check_equal(words, [0] * 4, "out of window line")
    words, _ = await read(dut, 0x20104, 0)
    check_equal(words, [0], "out of window word")
    chip = CHIP
    words, _ = await read(dut, 0x100, 0)
    check_equal(words, [chip.word(0x100)], "inside again")


@cocotb.test()
async def test_erase_a_sector(dut: Dut):
    """Verifica que um apagamento põe em um só o seu setor."""
    await start(dut)
    chip = CHIP
    pulses = await erase(dut, chip, BASE + 2 * SECTOR + 0x10)
    check_equal(len(pulses), 1, "one pulse")
    _, first, last = pulses[0]
    check_equal(
        (first, last), (BASE + 2 * SECTOR, BASE + 3 * SECTOR - 1), "region"
    )
    for addr in (2 * SECTOR - 16, 2 * SECTOR, 3 * SECTOR - 16, 3 * SECTOR):
        await check_line(dut, chip, addr)


@cocotb.test()
async def test_program_a_page_and_not_to_ones_without_erase(dut: Dut):
    """Verifica o AND do buffer com o conteúdo."""
    await start(dut)
    chip = CHIP
    await erase(dut, chip, 5 * SECTOR)
    words = [0xC0DE0000 + i for i in range(PAGE // 4)]
    words[3] = MASK32
    words[4] = 0xFF00FF00
    pulses = await program(dut, chip, BASE + 5 * SECTOR + 2 * PAGE, words)
    _, first, last = pulses[0]
    check_equal(
        (first, last),
        (BASE + 5 * SECTOR + 2 * PAGE, BASE + 5 * SECTOR + 3 * PAGE - 1),
        "region",
    )
    for off in range(0, 4 * PAGE, 16):
        await check_line(dut, chip, 5 * SECTOR + off)
    # Uma segunda programação na mesma página só zera mais bits.
    await program(
        dut, chip, BASE + 5 * SECTOR + 2 * PAGE, [0x0F0F0F0F] * (PAGE // 4)
    )
    for off in range(2 * PAGE, 3 * PAGE, 16):
        await check_line(dut, chip, 5 * SECTOR + off)


@cocotb.test()
async def test_command_rules(dut: Dut):
    """Verifica o latch, as recusas e a proteção K4."""
    await start(dut)
    chip = CHIP
    # Sem o latch o apagamento é ignorado por inteiro.
    await command(dut, ERASE, 7 * SECTOR)
    await Timer(5, unit="ns")
    check_equal(
        int(dut.o_cmd_busy.value), 0, "ignored erase does not busy the chip"
    )
    check_equal(int(dut.o_refused.value), 0, "ignored erase does not refuse")
    await check_line(dut, chip, 7 * SECTOR)
    # Um setor protegido é recusado e derruba o latch.
    await command(dut, PROTECT, 7 * SECTOR)
    await command(dut, WREN)
    await command(dut, ERASE, 7 * SECTOR + 0x20)
    check_equal(
        (int(dut.o_refused.value), int(dut.o_wel.value)),
        (1, 0),
        "protected refused",
    )
    await check_line(dut, chip, 7 * SECTOR)
    # Um endereço fora da janela é recusado.
    await command(dut, WREN)
    check_equal(int(dut.o_refused.value), 0, "wren clears the refusal")
    await command(dut, ERASE, BASE + 0x40000)
    check_equal(
        (int(dut.o_refused.value), int(dut.o_wel.value)),
        (1, 0),
        "window refused",
    )
    # Desproteger libera o setor.
    await command(dut, UNPROTECT, 7 * SECTOR)
    await erase(dut, chip, 7 * SECTOR)
    await check_line(dut, chip, 7 * SECTOR)
    # Um reset limpa a proteção.
    await command(dut, PROTECT, 8 * SECTOR)
    dut.i_rst.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await RisingEdge(dut.i_clk)
    await wait_idle(dut)
    await erase(dut, chip, 8 * SECTOR)
    await check_line(dut, chip, 8 * SECTOR)


@cocotb.test()
async def test_read_waits_for_an_operation_and_commands_wait_for_a_read(
    dut: Dut,
):
    """Verifica que uma leitura durante apagamento é atendida depois."""
    await start(dut)
    chip = CHIP
    await command(dut, WREN)
    await command(dut, ERASE, 9 * SECTOR)
    chip.erase(9 * SECTOR)
    check_equal(int(dut.o_cmd_busy.value), 1, "erase is running")
    words, _ = await read(dut, 9 * SECTOR + 0x100, 1, timeout=100000)
    check_equal(words, chip.line(9 * SECTOR + 0x100), "read after the erase")
    check_equal(int(dut.o_cmd_busy.value), 0, "idle")


@cocotb.test()
async def test_random_operations_match_the_reference(dut: Dut):
    """Verifica uma mistura aleatória de operações na referência."""
    await start(dut)
    chip = CHIP
    prng = Prng(0x4B34)
    sectors = SIZE // SECTOR
    for _ in range(14):
        kind = prng.randrange(3)
        sector = prng.randrange(sectors)
        if kind == 0:
            await erase(dut, chip, sector * SECTOR)
        elif kind == 1:
            page = prng.randrange(SECTOR // PAGE) * PAGE
            words = [
                prng.getrandbits(32)
                | (0xFF000000 if prng.randrange(4) == 0 else 0)
                for _ in range(PAGE // 4)
            ]
            await program(dut, chip, sector * SECTOR + page, words)
        addr = sector * SECTOR + prng.randrange(SECTOR)
        await check_line(dut, chip, addr)
        await check_line(dut, chip, (addr + 16) % SIZE)
