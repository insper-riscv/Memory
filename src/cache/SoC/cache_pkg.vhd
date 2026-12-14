-- =============================================================================
-- Funções comuns às caches e à ponte de busca
--
-- Reúne o que as caches de instruções e de dados, a ponte de busca e o
-- roteador de região repetiam: o teste de pertinência de um endereço a uma
-- região de memória, dada por base e fim em KiB, e o número de bits do índice
-- de linha de uma cache a partir do seu tamanho em bits. Nenhuma das duas
-- funções guarda estado, e as duas valem em elaboração e em síntese. Reúne também o ajuste do endereço que as caches
-- montam para o barramento à largura ADDR_BITS e a conferência das bases deles contra o espaço físico.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.config_pkg.all;
use work.utils_pkg.all;

package cache_pkg is

    -- Largura que guarda qualquer endereço dado em KiB por um natural, para a comparação não cortar um limite que
    -- chega a 2**ADDR_BITS.
    constant KIB_ADDR_BITS : natural := 42;

    -- Devolve '1' quando o endereço de byte está em [base_kib, end_kib) KiB, ou seja, base_kib * 1024
    -- <= addr < end_kib * 1024; com base igual ao fim a região é vazia e o resultado é sempre '0'.

    pure function in_window (
        addr : addr_st;
        base_kib : natural;
        end_kib : natural
    ) return std_logic;

    -- Bits do índice da linha: o tamanho em bits dividido pelos 128 bits de uma linha, em logaritmo
    -- exato (falha se o tamanho não for uma potência de dois ou se não couberem duas linhas de 128
    -- bits).

    pure function index_bits_of (bits : positive) return natural;

    -- Endereço de ADDR_BITS bits a partir do endereço que a cache monta com os 6 bits da base da região e os bits da
    -- janela; a identidade com ADDR_BITS de 32 bits.

    pure function bus_addr (value : std_logic_vector) return addr_st;

    -- Verdadeiro quando a base de 6 bits de uma região, nos bits 31:26, cabe nos ADDR_BITS bits do endereço físico.

    pure function base_fits (base : std_logic_vector(5 downto 0)) return boolean;

end package cache_pkg;

package body cache_pkg is

    pure function bus_addr (value : std_logic_vector) return addr_st is
    begin

        return std_logic_vector(resize(unsigned(value), ADDR_BITS));

    end function bus_addr;

    pure function base_fits (base : std_logic_vector(5 downto 0)) return boolean is

        -- Primeiro endereço de byte da região, a base nos bits 31:26.
        constant START : unsigned(31 downto 0) := shift_left(resize(unsigned(base), 32), 26);

    begin

        return shift_right(START, ADDR_BITS) = 0;

    end function base_fits;

    pure function in_window (
        addr : addr_st;
        base_kib : natural;
        end_kib : natural
    ) return std_logic is
    begin

        if resize(unsigned(addr), KIB_ADDR_BITS) >= shift_left(to_unsigned(base_kib, KIB_ADDR_BITS), 10) and
           resize(unsigned(addr), KIB_ADDR_BITS) < shift_left(to_unsigned(end_kib, KIB_ADDR_BITS), 10) then
            return '1';
        end if;

        return '0';

    end function in_window;

    pure function index_bits_of (bits : positive) return natural is
    begin

        assert bits >= 256
            report "size_bits must hold at least two lines of 128 bits"
            severity failure;
        return log2_exact(bits) - 7;

    end function index_bits_of;

end package body cache_pkg;
