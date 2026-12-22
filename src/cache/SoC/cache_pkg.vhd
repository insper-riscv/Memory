-- =============================================================================
-- Funções comuns às caches e à ponte de busca
--
-- Reúne o que as caches de instruções e de dados, a ponte de busca e o
-- roteador de região repetiam: o teste de pertinência de um endereço a uma
-- região de memória, dada por base e fim em KiB, e o número de bits do índice
-- de linha de uma cache a partir do seu tamanho em bits. Nenhuma das duas
-- funções guarda estado, e as duas valem em elaboração e em síntese. Reúne também o endereço que as caches montam
-- para o barramento na largura ADDR_BITS e a conferência das bases delas contra o espaço físico.
--
-- A janela efetiva de uma cache é o menor valor entre window_bits e ADDR_BITS: num endereço físico mais estreito que
-- a janela pedida, a tag guarda todos os bits do endereço e a base da região não entra nele.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.config_pkg.all;
use work.utils_pkg.all;

package cache_pkg is

    -- Largura que guarda qualquer endereço dado em KiB por um natural (31 bits de KiB mais 10 de byte) e qualquer
    -- endereço físico, para a comparação não cortar nem o limite nem o endereço.
    constant KIB_ADDR_BITS : natural := maximum(42, ADDR_BITS + 1);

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

    -- Janela efetiva de uma cache, o menor valor entre window e ADDR_BITS. Falha quando ela não deixa um bit de tag
    -- acima dos index_bits do índice e dos 4 bits do deslocamento na linha, ou seja, quando a cache é maior que o
    -- espaço
    -- físico.

    pure function cache_window (
        window : positive;
        index_bits : natural
    ) return positive;

    -- Endereço de ADDR_BITS bits no barramento: a base de 6 bits da região nos bits 31:26, com os bits baixos do
    -- tamanho de offset (os da janela efetiva) trocados por offset.

    pure function bus_addr (
        base : std_logic_vector(5 downto 0);
        offset : std_logic_vector
    ) return addr_st;

    -- Verdadeiro quando a base de 6 bits de uma região, nos bits 31:26, cabe nos ADDR_BITS bits do endereço físico, ou
    -- quando a janela efetiva de window bits já cobre o endereço inteiro e a base não é usada.

    pure function base_fits (
        base : std_logic_vector(5 downto 0);
        window : positive
    ) return boolean;

end package cache_pkg;

package body cache_pkg is

    pure function bus_addr (
        base : std_logic_vector(5 downto 0);
        offset : std_logic_vector
    ) return addr_st is

        -- Endereço de 32 bits com a base no lugar.
        variable full : unsigned(31 downto 0) := shift_left(resize(unsigned(base), 32), 26);

    begin

        full(offset'length - 1 downto 0) := unsigned(offset);
        return std_logic_vector(resize(full, ADDR_BITS));

    end function bus_addr;

    pure function base_fits (
        base : std_logic_vector(5 downto 0);
        window : positive
    ) return boolean is

        -- Primeiro endereço de byte da região, a base nos bits 31:26.
        constant START : unsigned(31 downto 0) := shift_left(resize(unsigned(base), 32), 26);

    begin

        return window >= ADDR_BITS or shift_right(START, ADDR_BITS) = 0;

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

    pure function cache_window (
        window : positive;
        index_bits : natural
    ) return positive is
    begin

        assert minimum(window, ADDR_BITS) > index_bits + 4
            report "a cache e maior que o espaco fisico de ADDR_BITS bits: falta bit de tag"
            severity failure;
        return minimum(window, ADDR_BITS);

    end function cache_window;

end package body cache_pkg;
