-- =============================================================================
-- Modelo de simulação da macro rom_1r (ROM de máscara de uma porta)
--
-- Define o comportamento que a macro do fluxo de ASIC precisa ter. Leitura síncrona com um
-- ciclo de latência: na borda de subida de i_clk com i_rden em '1', o_q recebe a palavra de
-- i_address; com i_rden em '0', o_q conserva o valor. Um endereço fora das word_count palavras
-- devolve um valor indefinido. O conteúdo vem do arquivo .mif init_file, aberto no diretório da
-- simulação. Só para simulação.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.mif_pkg.all;

entity rom_1r is
    generic (
        -- Quantidade de palavras.
        word_count    : positive := 1024;
        -- Largura do endereço de palavra, em bits.
        address_width : positive := 10;
        -- Largura da palavra, em bits (até 64).
        data_width    : positive := 32;
        -- Arquivo .mif com o conteúdo.
        init_file     : string   := "rom.mif"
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
end entity rom_1r;

architecture model of rom_1r is

begin

    proc_read : process (i_clk) is

        -- Conteúdo da ROM, lido na primeira execução.
        variable words : mif_words_ptr_t;
        -- Índice da palavra pedida.
        variable index : natural;

    begin

        if words = null then
            read_mif(init_file, word_count, words);
        end if;

        if rising_edge(i_clk) then
            if i_rden = '1' then
                if is_x(i_address) then
                    o_q <= (others => 'X');
                else
                    index := to_integer(unsigned(i_address));

                    if index < word_count then
                        o_q <= words(index)(data_width - 1 downto 0);
                    else
                        o_q <= (others => 'X');
                    end if;
                end if;
            end if;
        end if;

    end process proc_read;

end architecture model;
