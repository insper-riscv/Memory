"""O bridge, o controlador e o modelo do chip da SDRAM juntos.

Funcionam como um core os usaria. O modelo do chip falha a simulação em
qualquer regra de chip quebrada (tempos, ordem de comandos, sequência de
energização, intervalo de refresh), então uma execução aprovada também
prova que o controlador obedece ao chip. Os testes comparam o que um
core lê com uma cópia da memória em Python e, de forma independente, com
o conteúdo guardado no modelo.
"""

import cocotb
from cocotb.triggers import Timer

from tests.python.unittests.checks import (
    Prng,
    check_equal,
    check_true,
    log_info,
)
from tests.python.unittests.dut import Dut
from tests.python.unittests.ram.sdram_helpers import (
    CPU_NS,
    AccessOptions,
    LineAccessOptions,
    access,
    addr_bits,
    last_word,
    line_access,
    merge,
    model_word,
    post_edge,
    start,
)

MIN_REFRESHES = 8  # Refreshes que o chip deve ter visto.
MIN_REFRESHES_60US = 7  # Refreshes em 60 us, no mínimo.
WRITE_STALL = 8  # Ciclos de core que uma escrita espera, no máximo.
READ_STALL = 10  # Ciclos de core que uma leitura espera, no máximo.
HALF = 0.5  # Probabilidade das escolhas aleatórias.
LINE_WRITE = 0.35  # Fatia de escritas de linha no teste misto.
LINE_READ = 0.7  # Fatia de escritas e leituras de linha juntas.


@cocotb.test()
async def test_power_up_and_first_access(dut: Dut):
    """Verifica que a sequência de energização termina.

    Uma escrita seguida de uma leitura devolve a palavra.
    """
    await start(dut)
    check_equal(int(dut.o_dbg_init_ok.value), 1)
    check_true(int(dut.o_dbg_refreshes.value) >= MIN_REFRESHES)
    _, _ = await access(dut, True, 0x123456, 0xCAFEBABE)
    got, _ = await access(dut, False, 0x123456)
    check_equal(got, 0xCAFEBABE, f"read 0x{got:08X}")
    check_equal(await model_word(dut, 0x123456), 0xCAFEBABE)


@cocotb.test()
async def test_byte_enables(dut: Dut):
    """Verifica que cada máscara escreve só os bytes habilitados."""
    await start(dut)
    base = 0x11223344
    for be in range(16):
        word = 0x000100 + be
        await access(dut, True, word, base)
        await access(dut, True, word, 0xA5B6C7D8, options=AccessOptions(be=be))
        got, _ = await access(dut, False, word)
        want = merge(base, 0xA5B6C7D8, be)
        check_equal(
            got, want, f"be={be:04b}: read 0x{got:08X}, expected 0x{want:08X}"
        )


@cocotb.test()
async def test_address_decode(dut: Dut):
    """Verifica que endereços distintos guardam valores distintos.

    Cobre bancos, rows, colunas, a primeira e a última palavra.
    """
    await start(dut)
    rng = Prng(1)
    words = [
        0,
        1,
        0x0FF,
        0x1FF,
        0x200,
        0x400,
        0x600,
        0x7FF,
        0x800,
        0x1000,
        0x7FFFF,
        0x800000,
        0xFFFFFE,
        last_word(dut),
    ]
    words += [rng.randrange(1 << addr_bits(dut)) for _ in range(40)]
    words = sorted(set(words))
    want = {
        w: (0x9E3779B1 * (i + 1)) & 0xFFFFFFFF for i, w in enumerate(words)
    }
    for w, v in want.items():
        await access(dut, True, w, v)
    for w, v in want.items():
        got, _ = await access(dut, False, w)
        check_equal(
            got, v, f"word 0x{w:06X}: read 0x{got:08X}, expected 0x{v:08X}"
        )
        check_equal(
            await model_word(dut, w),
            v,
            f"word 0x{w:06X}: the chip holds something else",
        )


@cocotb.test()
async def test_random_traffic(dut: Dut):
    """Verifica leituras e escritas aleatórias com máscaras.

    Os intervalos entre acessos e as paradas do pipeline também são
    aleatórios.
    """
    await start(dut)
    rng = Prng(7)
    pool = [rng.randrange(1 << addr_bits(dut)) for _ in range(48)]
    ref: dict[int, int] = {}
    for _ in range(500):
        w = rng.choice(pool)
        hold = rng.choice([0, 0, 0, 1, 3])
        if w not in ref:  # A primeira escrita de uma palavra é inteira.
            v = rng.getrandbits(32)
            await access(
                dut, True, w, v, options=AccessOptions(be=0xF, hold=hold)
            )
            ref[w] = v
        elif rng.random() < HALF:
            v, be = (
                rng.getrandbits(32),
                rng.choice([0xF, 0xF, 0x3, 0xC, 0x1, 0x8, 0x6]),
            )
            await access(
                dut, True, w, v, options=AccessOptions(be=be, hold=hold)
            )
            ref[w] = merge(ref[w], v, be)
        else:
            got, _ = await access(
                dut, False, w, options=AccessOptions(hold=hold)
            )
            check_equal(
                got,
                ref[w],
                f"word 0x{w:06X}: read 0x{got:08X}, expected 0x{ref[w]:08X}",
            )
        for _ in range(rng.choice([0, 0, 1, 5, 20])):
            await post_edge(dut)
    for w, v in ref.items():
        got, _ = await access(dut, False, w)
        check_equal(got, v)


@cocotb.test()
async def test_refresh_keeps_running(dut: Dut):
    """Verifica o refresh com o barramento ocioso por vários períodos.

    O controlador continua a dar refresh, e o modelo do chip falha a
    simulação se dois refreshes ficarem a mais de 7,8 us um do outro.
    """
    await start(dut)
    before = int(dut.o_dbg_refreshes.value)
    for _ in range(int(60_000 / CPU_NS)):  # 60 us.
        await post_edge(dut)
    after = int(dut.o_dbg_refreshes.value)
    check_true(
        after - before >= MIN_REFRESHES_60US,
        f"only {after - before} refreshes in 60 us",
    )
    await access(dut, True, 0x42, 0x0BADF00D)
    got, _ = await access(dut, False, 0x42)
    check_equal(got, 0x0BADF00D)


@cocotb.test()
async def test_read_data_changes_only_when_the_pipeline_advances(dut: Dut):
    """Verifica que uma segunda leitura retida mantém a primeira.

    No pipeline parado, o dado da primeira leitura segue visível.
    """
    await start(dut)
    await access(dut, True, 0x10, 0x11111111)
    await access(dut, True, 0x20, 0x22222222)
    first, _ = await access(dut, False, 0x10)
    check_equal(first, 0x11111111)
    second, _ = await access(
        dut, False, 0x20, options=AccessOptions(hold=6)
    )  # Afirma que rdata == first enquanto segura.
    check_equal(second, 0x22222222)


async def _ratio(dut: Dut, cpu_ns: int, offset: int):
    await start(dut, cpu_ns, offset)
    rng = Prng(cpu_ns)
    ref: dict[int, int] = {}
    for _ in range(60):
        w = rng.randrange(1 << addr_bits(dut))
        v = rng.getrandbits(32)
        await access(dut, True, w, v)
        ref[w] = v
    for w, v in ref.items():
        got, _ = await access(dut, False, w)
        check_equal(
            got,
            v,
            f"{cpu_ns} ns: word 0x{w:06X} read 0x{got:08X}, "
            f"expected 0x{v:08X}",
        )


@cocotb.test()
async def test_core_clock_twice_the_memory_clock_period(dut: Dut):
    """Roda o core a 14 ns, em fase com o clock de memória.

    É o clock de memória dividido por 2.
    """
    await _ratio(dut, 14, 0)


@cocotb.test()
async def test_core_clock_unrelated_and_shifted(dut: Dut):
    """Roda o core a 53 ns, deslocado de 3 ns.

    Não há relação fixa com o clock de memória.
    """
    await _ratio(dut, 53, 3)


@cocotb.test()
async def test_core_clock_slow_and_shifted(dut: Dut):
    """Roda o core a 100 ns, deslocado de 13 ns."""
    await _ratio(dut, 100, 13)


@cocotb.test()
async def test_a_corrupted_chip_is_noticed(dut: Dut):
    """Verifica o controle das checagens acima.

    Inverter um bit guardado muda exatamente esse bit da leitura.
    """
    await start(dut)
    await access(dut, True, 0x777, 0x00FF00FF)
    for bit in (0, 7, 16, 31):
        dut.i_dbg_flip_addr.value = 0x777
        dut.i_dbg_flip_bit.value = bit
        dut.i_dbg_flip.value = 1
        await Timer(5, unit="ns")
        dut.i_dbg_flip.value = 0
        await Timer(5, unit="ns")
        got, _ = await access(dut, False, 0x777)
        check_equal(
            got, 0x00FF00FF ^ (1 << bit), f"bit {bit}: read 0x{got:08X}"
        )
        dut.i_dbg_flip.value = 1  # Devolve o bit ao lugar.
        await Timer(5, unit="ns")
        dut.i_dbg_flip.value = 0
        await Timer(5, unit="ns")


@cocotb.test()
async def test_latency(dut: Dut):
    """Mede a espera que um core vê, em ciclos de core.

    A espera é registrada em log e limitada para pegar regressões.
    """
    await start(dut)
    _, w = await access(dut, True, 0x5, 1)
    _, r = await access(dut, False, 0x5)
    log_info(
        f"stall: write {w} core cycles, read {r} core cycles "
        f"(core clock {CPU_NS} ns)"
    )
    check_true(w <= WRITE_STALL and r <= READ_STALL, f"write {w}, read {r}")


@cocotb.test()
async def test_line_write_then_word_reads(dut: Dut):
    """Verifica que uma linha escrita de uma vez guarda quatro palavras.

    Elas são lidas de volta uma a uma e direto do chip.
    """
    await start(dut)
    base = 0x00ABC0
    words = [0x11111111, 0x22222222, 0x33333333, 0x44444444]
    await line_access(dut, True, base, words)
    for i, w in enumerate(words):
        got, _ = await access(dut, False, base + i)
        check_equal(got, w, f"word {i}: read 0x{got:08X}")
        check_equal(await model_word(dut, base + i), w)


@cocotb.test()
async def test_line_read_of_words_written_one_by_one(dut: Dut):
    """Verifica que a leitura de linha devolve as palavras escritas.

    Elas foram escritas uma por vez e vêm em ordem.
    """
    await start(dut)
    base = 0x7FFFF0
    words = [0xA0000001 + i * 0x01010101 for i in range(4)]
    for i, w in enumerate(words):
        await access(dut, True, base + i, w)
    got, _ = await line_access(dut, False, base)
    check_equal(got, words, [hex(g) for g in got])


@cocotb.test()
async def test_line_byte_enables(dut: Dut):
    """Verifica que cada palavra da linha mantém seus byte enables."""
    await start(dut)
    base = 0x000100
    old = [0xDEAD0000 + i for i in range(4)]
    await line_access(dut, True, base, old)
    new = [0xA1B2C3D4, 0x55667788, 0x99AABBCC, 0x0F1E2D3C]
    bes = [0x3, 0xC, 0x5, 0xA]
    await line_access(dut, True, base, new, options=LineAccessOptions(bes=bes))
    got, _ = await line_access(dut, False, base)
    want = [merge(o, n, b) for o, n, b in zip(old, new, bes, strict=True)]
    check_equal(got, want, [hex(g) for g in got])


@cocotb.test()
async def test_line_is_faster_than_four_words(dut: Dut):
    """Verifica que uma linha custa menos que quatro palavras.

    A linha paga um só handshake e uma só abertura de row.
    """
    await start(dut)
    base = 0x000200
    _, line_cycles = await line_access(dut, False, base)
    word_cycles = 0
    for i in range(4):
        _, c = await access(dut, False, base + i)
        word_cycles += c
    log_info(
        f"line read {line_cycles} cycles, four words {word_cycles} cycles"
    )
    check_true(
        line_cycles < word_cycles - 4, f"{line_cycles} against {word_cycles}"
    )


async def mixed_line_write(
    dut: Dut, rng: Prng, base: int, mem: dict[int, int]
):
    """Escreve uma linha aleatória e atualiza a cópia.

    Os byte enables também são aleatórios.
    """
    words = [rng.getrandbits(32) for _ in range(4)]
    bes = [rng.choice([0xF, 0xF, 0x3, 0xC, 0x1]) for _ in range(4)]
    await line_access(
        dut, True, base, words, options=LineAccessOptions(bes=bes)
    )
    for i in range(4):
        if base + i in mem:
            old = mem[base + i]
        else:
            old = await model_word(dut, base + i)
        mem[base + i] = merge(old, words[i], bes[i])


async def mixed_line_read(dut: Dut, base: int, mem: dict[int, int]):
    """Lê uma linha e compara as palavras que a cópia já conhece."""
    got, _ = await line_access(dut, False, base)
    for i in range(4):
        if base + i in mem:
            check_equal(
                got[i],
                mem[base + i],
                f"line 0x{base:06X} word {i}: 0x{got[i]:08X}",
            )


@cocotb.test()
async def test_lines_and_words_mixed(dut: Dut):
    """Verifica linhas e palavras aleatórias por toda a memória.

    Cobre rows, bancos e as pontas da memória. O resultado é comparado
    contra uma cópia em Python.
    """
    await start(dut)
    rng = Prng(5)
    lines = [
        0,
        4,
        0x1FC,
        0x200,
        0x7FC,
        0x800,
        0x1000,
        0x7FFFC,
        0x800000,
        last_word(dut) & ~3,
    ]
    lines += [rng.randrange(1 << (addr_bits(dut) - 2)) << 2 for _ in range(12)]
    mem: dict[int, int] = {}
    for _ in range(80):
        base = rng.choice(lines)
        kind = rng.random()
        if kind < LINE_WRITE:
            await mixed_line_write(dut, rng, base, mem)
        elif kind < LINE_READ:
            await mixed_line_read(dut, base, mem)
        else:
            w = base + rng.randrange(4)
            v = rng.getrandbits(32)
            await access(dut, True, w, v)
            mem[w] = v
    for w, v in mem.items():
        check_equal(await model_word(dut, w), v, f"word 0x{w:06X}")
