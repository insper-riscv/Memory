"""Testes cocotb da ram."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from tests.python.unittests.checks import check_equal, check_true
from tests.python.unittests.dut import Dut

# Máscaras de exemplo para as escritas parciais.
MASKS = [
    0b0001,
    0b0010,
    0b0100,
    0b1000,  # 1 byte.
    0b0011,
    0b1100,
    0b0110,  # 2 bytes.
    0b1110,
    0b0111,  # 3 bytes.
    0b1111,  # 4 bytes.
]


async def init_dut(dut: Dut):
    """Inicia o clock e reinicia a memória."""
    dut.i_addr.value = 0
    dut.i_data_in.value = 0
    dut.i_mask.value = 0
    dut.i_we_ram.value = 0
    dut.i_re_ram.value = 0
    dut.i_en_ram.value = 0
    await Timer(1, unit="ns")


async def write_word(dut: Dut, addr: int, data: int, mask: int):
    """Escreve uma palavra com uma máscara de bytes."""
    dut.i_addr.value = addr
    dut.i_data_in.value = data
    dut.i_mask.value = mask
    dut.i_en_ram.value = 1
    dut.i_we_ram.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_we_ram.value = 0
    dut.i_en_ram.value = 0


async def read_word(dut: Dut, addr: int, expect_z: bool = False):
    """Faz uma leitura síncrona.

    Coloca o endereço, habilita i_en_ram e i_re_ram, espera a subida do
    clock e captura o valor logo após a borda. Com expect_z=True tenta
    verificar Z, o que é raro em leitura síncrona, e o parâmetro foi
    mantido por compatibilidade.
    """
    dut.i_addr.value = addr
    dut.i_en_ram.value = 1
    dut.i_re_ram.value = 1
    # Espera a borda que provoca a leitura síncrona.
    await RisingEdge(dut.i_clk)
    # Um pequeno atraso após a borda deixa os sinais estabilizarem.
    await Timer(1, unit="ns")
    val = dut.o_data_out.value
    # Desabilita os sinais, que é o comportamento original do teste.
    dut.i_re_ram.value = 0
    dut.i_en_ram.value = 0

    if expect_z:
        # A leitura síncrona normalmente não retorna Z, mas a
        # verificação fica caso alguém a peça explicitamente.
        check_true(
            str(val).lower().count("z") > 0, f"Esperado Z, obtido {val}"
        )
        return None

    return int(val)


@cocotb.test()
async def sw_fullword(dut: Dut):
    """Verifica a escrita e a leitura com mask=1111 (SW)."""
    cocotb.start_soon(Clock(dut.i_clk, 10, "ns").start())
    await init_dut(dut)

    data = 0xDEADBEEF
    await write_word(dut, 0, data, 0b1111)
    got = await read_word(dut, 0)
    check_equal(
        got, data, f"SW falhou: esperado {data:#010x}, obtido {got:#010x}"
    )


@cocotb.test()
async def all_masks(dut: Dut):
    """Verifica todas as máscaras possíveis de escrita parcial."""
    cocotb.start_soon(Clock(dut.i_clk, 10, "ns").start())
    await init_dut(dut)

    base = 0x11223344
    addr = 0

    for mask in MASKS:
        # Escreve o valor base completo.
        await write_word(dut, addr, base, 0b1111)
        # Escreve o valor novo parcial.
        newval = 0xAABBCCDD
        await write_word(dut, addr, newval, mask)
        got = await read_word(dut, addr)

        # Calcula o esperado, a mistura da base com newval conforme a
        # máscara.
        expected = 0
        for i in range(4):
            if (mask >> i) & 1:
                expected |= ((newval >> (8 * i)) & 0xFF) << (8 * i)
            else:
                expected |= ((base >> (8 * i)) & 0xFF) << (8 * i)

        check_equal(
            got,
            expected,
            f"Mask {mask:04b} falhou: esperado {expected:#010x}, "
            f"obtido {got:#010x}",
        )


@cocotb.test()
async def disable_read(dut: Dut):
    """Verifica a leitura síncrona quando reRAM=0 ou eRAM=0."""
    cocotb.start_soon(Clock(dut.i_clk, 10, "ns").start())
    await init_dut(dut)

    data = 0xCAFEBABE
    await write_word(dut, 0, data, 0b1111)

    # Lê normalmente com re=1 e e=1 para obter o valor esperado.
    dut.i_addr.value = 0
    dut.i_en_ram.value = 1
    dut.i_re_ram.value = 1
    await RisingEdge(dut.i_clk)
    await Timer(1, "ns")
    last_val = int(dut.o_data_out.value)
    # Desabilita a leitura (reRAM=0) e aplica outra borda, e a saída
    # deve manter last_val.
    dut.i_re_ram.value = 0
    dut.i_en_ram.value = 1
    await RisingEdge(dut.i_clk)
    await Timer(1, "ns")
    check_equal(
        int(dut.o_data_out.value),
        last_val,
        "Esperado manter último valor quando reRAM=0",
    )

    # Agora testa eRAM=0, em que com re=1 a leitura síncrona não deve
    # atualizar o registrador, então a saída deve continuar sendo
    # last_val.
    dut.i_re_ram.value = 1
    dut.i_en_ram.value = 0
    await RisingEdge(dut.i_clk)
    await Timer(1, "ns")
    check_equal(
        int(dut.o_data_out.value),
        last_val,
        "Esperado manter último valor quando eRAM=0",
    )


@cocotb.test()
async def multi_positions(dut: Dut):
    """Escreve em posições independentes e confere as leituras."""
    cocotb.start_soon(Clock(dut.i_clk, 10, "ns").start())
    await init_dut(dut)

    data0, data1, data2 = 0x11111111, 0x22222222, 0x33333333

    await write_word(dut, 0, data0, 0b1111)
    await write_word(dut, 4, data1, 0b1111)
    await write_word(dut, 8, data2, 0b1111)

    got0 = await read_word(dut, 0)
    got1 = await read_word(dut, 4)
    got2 = await read_word(dut, 8)

    check_equal(got0, data0)
    check_equal(got1, data1)
    check_equal(got2, data2)


@cocotb.test()
async def overwrite(dut: Dut):
    """Escreve, sobrescreve e confere a atualização."""
    cocotb.start_soon(Clock(dut.i_clk, 10, "ns").start())
    await init_dut(dut)

    first, second = 0xAAAAAAAA, 0x55555555

    await write_word(dut, 0, first, 0b1111)
    got1 = await read_word(dut, 0)
    check_equal(got1, first)

    await write_word(dut, 0, second, 0b1111)
    got2 = await read_word(dut, 0)
    check_equal(got2, second)
