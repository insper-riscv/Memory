-- =============================================================================
-- ROM em tabelas de consulta
--
-- Folha do modo "ROM" da lut_ram: o conteúdo do arquivo vira lógica combinacional
-- (ALUT ou LE), seguida do registrador da saída. O Quartus levaria uma ROM de
-- leitura registrada para um bloco de RAM, e o atributo romstyle impede isso.
--
-- Leitura síncrona: com i_rden em '1' o endereço é capturado na borda de subida e
-- a palavra aparece em o_q logo depois dela; com i_rden em '0' a saída conserva o
-- valor.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
-- synthesis translate_off
use work.mif_pkg.all;
-- synthesis translate_on

entity lut_rom is
    generic (
        -- Largura do endereço, em bits; a ROM tem 2 ** address_width palavras.
        address_width : positive := 10;
        -- Largura da palavra, em bits.
        data_width    : positive := 32;
        -- Arquivo .mif com o conteúdo, ou "UNUSED" para uma ROM zerada.
        init_file     : string   := "UNUSED"
    );
    port (
        -- Clock; a borda de subida captura o endereço e a habilitação.
        i_clk     : in    std_logic;
        -- Índice da palavra.
        i_address : in    std_logic_vector(address_width - 1 downto 0);
        -- Habilita a leitura quando em '1'.
        i_rden    : in    std_logic;
        -- Palavra lida.
        o_q       : out   std_logic_vector(data_width - 1 downto 0)
    );
end entity lut_rom;

architecture rtl of lut_rom is

    -- Conteúdo da ROM, uma entrada por palavra.
    type words_t is array (0 to 2 ** address_width - 1) of std_logic_vector(data_width - 1 downto 0);

    -- synthesis translate_off

    -- Conteúdo na simulação: o arquivo, ou zeros. Na síntese o arquivo entra pelo atributo ram_init_file.

    impure function initial_content return words_t is

        -- Conteúdo devolvido.
        variable result : words_t := (others => (others => '0'));
        -- Palavras lidas do arquivo.
        variable words  : mif_words_ptr_t;

    begin

        if init_file /= "UNUSED" then
            read_mif(init_file, result'length, words);

            for index in result'range loop

                result(index) := words(index)(data_width - 1 downto 0);

            end loop;

            deallocate(words);
        end if;

        return result;

    end function initial_content;

    -- synthesis translate_on

    -- Conteúdo da ROM.
    signal mem : words_t
    -- synthesis translate_off
        := initial_content
    -- synthesis translate_on
    ;
    -- Mantém o conteúdo em tabelas de consulta.
    attribute romstyle : string;
    attribute romstyle of mem : signal is "logic";
    -- Arquivo que o Quartus grava como conteúdo.
    attribute ram_init_file : string;
    attribute ram_init_file of mem : signal is init_file;

begin

    proc_read : process (i_clk) is
    begin

        if rising_edge(i_clk) then
            if i_rden = '1' then
                o_q <= mem(to_integer(unsigned(i_address)));
            end if;
        end if;

    end process proc_read;

end architecture rtl;
