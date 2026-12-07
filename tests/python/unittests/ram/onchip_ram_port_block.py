"""O onchip_ram_port sozinho, com um modelo Python do bloco de RAM.

O adaptador sem a block RAM atrás: o testbench faz o papel do bloco (uma
porta de palavra com leitura registrada) e confere o que o adaptador
pede a ele, a ordem das palavras de uma linha, os byte enables, a janela
e a porta de debug.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.ram_chip import BASE, load, store, word

WINDOW = 1 << 12  # 4 KB, o size_bytes da entrada.
IDLE_DEBUG = WINDOW // 4 - 1  # Índice em que a porta de debug repousa.
SETTLE_NS = 1  # Tempo para as saídas registradas assentarem após uma borda.
DEBUG_CLOCKS = 6  # Clocks que a porta de debug leva para mostrar a palavra.


class Block:
    """O bloco de RAM, com byte enables e leitura registrada.

    Começa com uma palavra por índice que depende do índice.
    """

    def __init__(self, words: int) -> None:
        """Inicializa Block."""
        self.mem = [word(4 * i) for i in range(words)]
        self.writes: list[tuple[int, int, int]] = []
        self.reads: list[int] = []
        self.all_reads: list[int] = []

    async def run(self, dut: Dut) -> None:
        """Amostra a porta em toda borda, como o bloco faz."""
        while True:
            await RisingEdge(dut.i_clk)
            addr = int(dut.o_mem_addr.value)
            if int(dut.o_mem_wren.value) == 1:
                self.write(
                    addr,
                    int(dut.o_mem_wdata.value),
                    int(dut.o_mem_byteena.value),
                )
            if int(dut.o_mem_rden.value) == 1:
                self.all_reads.append(addr)
                if addr != IDLE_DEBUG:
                    self.reads.append(addr)
                dut.i_mem_q.value = self.mem[addr]

    def write(self, addr: int, data: int, be: int) -> None:
        """Escreve os bytes habilitados e registra a escrita."""
        self.writes.append((addr, data, be))
        for b in range(4):
            if (be >> b) & 1:
                mask = 0xFF << (8 * b)
                self.mem[addr] = (self.mem[addr] & ~mask) | (data & mask)


async def start(dut: Dut, words: int = WINDOW // 4) -> Block:
    """Inicia o clock e o bloco e reinicia o adaptador."""
    block = Block(words)
    for name in ("i_rden", "i_wren", "i_mem_advance", "i_line"):
        getattr(dut, name).value = 0
    dut.i_rst.value = 1
    dut.i_addr.value = BASE
    dut.i_wdata.value = 0
    dut.i_byteena.value = 0xF
    dut.i_wdata_x.value = 0
    dut.i_byteena_x.value = 0xFFF
    dut.i_dbg_word_addr.value = IDLE_DEBUG
    dut.i_mem_q.value = 0
    await Timer(SETTLE_NS, unit="ns")
    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    cocotb.start_soon(block.run(dut))
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    await Timer(SETTLE_NS, unit="ns")
    block.writes.clear()
    block.reads.clear()
    block.all_reads.clear()
    return block


async def debug_word(dut: Dut, index: int) -> int:
    """Lê uma palavra pelo debug e estaciona o índice de novo."""
    dut.i_dbg_word_addr.value = index
    for _ in range(DEBUG_CLOCKS):
        await RisingEdge(dut.i_clk)
    await Timer(SETTLE_NS, unit="ns")
    value = int(dut.o_dbg_word_data.value)
    dut.i_dbg_word_addr.value = IDLE_DEBUG
    return value


@cocotb.test()
async def test_a_word_goes_to_the_block_and_comes_back(dut: Dut):
    """Verifica a escrita e a leitura de uma palavra, um acesso cada."""
    block = await start(dut)
    await store(dut, BASE + 0x40, 0xDEADBEEF)
    check_equal(block.writes, [(0x10, 0xDEADBEEF, 0xF)])
    check_equal(block.reads, [], "a write does not read the block")
    block.writes.clear()
    value, _, _ = await load(dut, BASE + 0x40)
    check_equal(value, 0xDEADBEEF)
    check_equal(block.reads, [0x10], "a read asks for the word once")
    check_equal(block.writes, [], "a read does not write the block")


@cocotb.test()
async def test_the_byte_enables_reach_the_block(dut: Dut):
    """Verifica que a máscara da escrita é a máscara do bloco."""
    block = await start(dut)
    for be in range(16):
        block.writes.clear()
        await store(dut, BASE + 0x80, 0x11223344, be=be)
        check_equal(block.writes, [(0x20, 0x11223344, be)], f"{be:04b}")


@cocotb.test()
async def test_a_line_is_four_words_in_order(dut: Dut):
    """Verifica os quatro acessos de uma linha, com dados e máscaras."""
    block = await start(dut)
    words_x = 0xCCCC0003_BBBB0002_AAAA0001
    dut.i_byteena_x.value = 0x9A5
    await store(dut, BASE + 0x108, 0xDDDD0000, be=0xF, words_x=words_x)
    check_equal(
        block.writes,
        [
            (0x40, 0xDDDD0000, 0xF),
            (0x41, 0xAAAA0001, 0x5),
            (0x42, 0xBBBB0002, 0xA),
            (0x43, 0xCCCC0003, 0x9),
        ],
        "the line starts at the 16-byte boundary",
    )
    value, extra, _ = await load(dut, BASE + 0x10C, line=True)
    check_equal(block.reads, [0x40, 0x41, 0x42, 0x43])
    check_equal(value, 0xDDDD0000)
    expected = 0
    for k in range(3):
        expected |= block.mem[0x41 + k] << (32 * k)
    check_equal(extra, expected, "words 1 to 3 come from the block")
    check_equal(
        block.mem[0x41],
        (0xAAAA0001 & 0x00FF00FF) | (word(0x104) & 0xFF00FF00),
        "only the enabled bytes of word 1 changed",
    )


@cocotb.test()
async def test_the_read_data_changes_only_on_advance(dut: Dut):
    """Verifica que o ready espera o advance e o dado também."""
    await start(dut)
    first, _, _ = await load(dut, BASE + 0x10)
    check_equal(first, word(0x10))
    dut.i_addr.value = BASE + 0x14
    dut.i_rden.value = 1
    for _ in range(12):
        await RisingEdge(dut.i_clk)
    await Timer(SETTLE_NS, unit="ns")
    check_equal(int(dut.o_ready.value), 1)
    check_equal(int(dut.o_rdata.value), word(0x10), "the old word")
    dut.i_mem_advance.value = 1
    await RisingEdge(dut.i_clk)
    await Timer(SETTLE_NS, unit="ns")
    dut.i_mem_advance.value = 0
    dut.i_rden.value = 0
    check_equal(int(dut.o_rdata.value), word(0x14))
    check_equal(int(dut.o_ready.value), 0)


@cocotb.test()
async def test_outside_the_window_the_block_is_not_touched(dut: Dut):
    """Verifica que um acesso distante lê zero e não toca o bloco."""
    block = await start(dut)
    value, _, _ = await load(dut, BASE + WINDOW)
    check_equal(value, 0)
    await store(dut, BASE + WINDOW + 8, 0x12345678)
    value, _, _ = await load(dut, BASE + (1 << 25))
    check_equal(value, 0)
    check_equal(block.writes, [], "the store outside is dropped")
    check_equal(block.reads, [], "the read outside does not reach it")


@cocotb.test()
async def test_the_write_prevails_over_the_read(dut: Dut):
    """Verifica que as duas requisições juntas viram uma escrita."""
    block = await start(dut)
    dut.i_rden.value = 1
    await store(dut, BASE + 0x20, 0xA1B2C3D4)
    dut.i_rden.value = 0
    check_equal(block.writes, [(0x8, 0xA1B2C3D4, 0xF)])
    check_equal(block.reads, [])


@cocotb.test()
async def test_the_debug_port_reads_through_the_free_port(dut: Dut):
    """Verifica a porta de debug com uma palavra, a última e o fim."""
    block = await start(dut)
    check_equal(await debug_word(dut, 5), word(20))
    check_equal(await debug_word(dut, WINDOW // 4 - 1), word(WINDOW - 4))
    check_equal(await debug_word(dut, WINDOW // 4), 0, "beyond the window")
    check_equal(await debug_word(dut, 1 << 20), 0)
    check_true(block.all_reads, "the debug read used the block")
    check_equal(block.writes, [])


@cocotb.test()
async def test_a_reset_abandons_the_access(dut: Dut):
    """Verifica que um reset no meio de um acesso volta ao repouso."""
    block = await start(dut)
    dut.i_addr.value = BASE + 0x30
    dut.i_wdata.value = 0x55AA55AA
    dut.i_wren.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_rst.value = 1
    dut.i_wren.value = 0
    for _ in range(3):
        await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await RisingEdge(dut.i_clk)
    await Timer(SETTLE_NS, unit="ns")
    check_equal(int(dut.o_ready.value), 0)
    block.writes.clear()
    await store(dut, BASE + 0x30, 0x01020304)
    value, _, _ = await load(dut, BASE + 0x30)
    check_equal(value, 0x01020304)
