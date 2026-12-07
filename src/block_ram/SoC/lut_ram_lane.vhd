-- =============================================================================
-- Faixa de memória em lógica com um porto de escrita e um de leitura
--
-- É a folha que a lut_ram replica, uma por byte habilitável ou por porto de
-- leitura. Fica numa entidade própria porque o Quartus só reconhece o atributo de
-- estilo num sinal que não esteja dentro de um laço de generate.
--
-- Leitura síncrona: com i_rden em '1' o endereço de leitura é capturado na borda
-- de subida de i_rclk e a palavra aparece em o_q logo depois dela; com i_rden em
-- '0' a saída conserva o valor. A palavra lida no mesmo ciclo de uma escrita no
-- mesmo endereço é indefinida.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
-- synthesis translate_off
use work.mif_pkg.all;
-- synthesis translate_on

entity lut_ram_lane is
    generic (
        -- Largura do endereço, em bits; a faixa tem 2 ** address_width palavras.
        address_width : positive := 10;
        -- Largura da palavra, em bits.
        data_width    : positive := 8;
        -- Arquivo .mif de inicialização, ou "UNUSED" para memória que nasce zerada.
        init_file     : string   := "UNUSED";
        -- Estilo da RAM no Quartus: "MLAB, no_rw_check" ou "logic".
        ram_style     : string   := "MLAB, no_rw_check"
    );
    port (
        -- Clock de escrita.
        i_wclk  : in    std_logic;
        -- Índice da palavra escrita.
        i_waddr : in    std_logic_vector(address_width - 1 downto 0);
        -- Dado de escrita.
        i_data  : in    std_logic_vector(data_width - 1 downto 0);
        -- Habilita a escrita quando em '1'.
        i_wren  : in    std_logic;
        -- Clock de leitura.
        i_rclk  : in    std_logic;
        -- Índice da palavra lida.
        i_raddr : in    std_logic_vector(address_width - 1 downto 0);
        -- Habilita a leitura quando em '1'.
        i_rden  : in    std_logic;
        -- Palavra lida.
        o_q     : out   std_logic_vector(data_width - 1 downto 0)
    );
end entity lut_ram_lane;

architecture rtl of lut_ram_lane is

    -- Conteúdo da faixa, uma entrada por palavra.
    type words_t is array (0 to 2 ** address_width - 1) of std_logic_vector(data_width - 1 downto 0);

    -- Nome do arquivo para o Quartus, que recusa "UNUSED" no atributo e aceita o texto vazio como sem arquivo.

    function quartus_file (name : string) return string is
    begin

        if name = "UNUSED" then
            return "";
        end if;

        return name;

    end function quartus_file;

    -- synthesis translate_off

    -- Conteúdo inicial na simulação: o arquivo, ou zeros. Na síntese o arquivo entra pelo atributo ram_init_file, e a
    -- memória sem ele nasce zerada.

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

    -- Conteúdo da faixa.
    signal mem : words_t
    -- synthesis translate_off
        := initial_content
    -- synthesis translate_on
    ;
    -- Onde o Quartus guarda a faixa.
    attribute ramstyle : string;
    attribute ramstyle of mem : signal is ram_style;
    -- Arquivo que o Quartus grava como conteúdo.
    attribute ram_init_file : string;
    attribute ram_init_file of mem : signal is quartus_file(init_file);

begin

    proc_write : process (i_wclk) is
    begin

        if rising_edge(i_wclk) then
            if i_wren = '1' then
                mem(to_integer(unsigned(i_waddr))) <= i_data;
            end if;
        end if;

    end process proc_write;

    proc_read : process (i_rclk) is
    begin

        if rising_edge(i_rclk) then
            if i_rden = '1' then
                o_q <= mem(to_integer(unsigned(i_raddr)));
                -- synthesis translate_off
                if i_wren = '1' and i_waddr = i_raddr then
                    o_q <= (others => 'X');
                end if;
            -- synthesis translate_on
            end if;
        end if;

    end process proc_read;

end architecture rtl;
