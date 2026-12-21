-- =============================================================================
-- Modelo de simulação da macro sram_1rw (SRAM de uma porta com habilitação de bytes)
--
-- Define o comportamento que a macro do fluxo de ASIC precisa ter, no menor denominador comum
-- das SRAMs síncronas, para que a simulação reprove um projeto que dependa de mais do que isso:
--
--   - o conteúdo nasce indefinido ('U');
--   - na borda de subida com i_wren em '1', os bytes habilitados recebem i_data, e a saída de um
--     ciclo de escrita com i_rden em '1' é indefinida (sem write-through);
--   - com i_wren em '0' e i_rden em '1', o_q recebe a palavra um ciclo depois;
--   - com i_rden em '0', o_q conserva o valor.
--
-- Só para simulação.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity sram_1rw is
    generic (
        -- Quantidade de palavras.
        word_count    : positive := 1024;
        -- Largura do endereço de palavra, em bits.
        addr_bits : positive := 10;
        -- Largura da palavra, em bits.
        data_width    : positive := 32;
        -- Bytes habilitáveis por palavra.
        byte_lanes    : positive := 4
    );
    port (
        -- Clock; a borda de subida captura endereço, dado e habilitações.
        i_clk     : in    std_logic;
        -- Índice da palavra.
        i_address : in    std_logic_vector(addr_bits - 1 downto 0);
        -- Habilita de bytes da escrita, um bit por byte.
        i_byteena : in    std_logic_vector(byte_lanes - 1 downto 0);
        -- Dado de escrita.
        i_data    : in    std_logic_vector(data_width - 1 downto 0);
        -- Habilita a leitura quando em '1'.
        i_rden    : in    std_logic;
        -- Habilita a escrita quando em '1'.
        i_wren    : in    std_logic;
        -- Palavra lida.
        o_q       : out   std_logic_vector(data_width - 1 downto 0)
    );
end entity sram_1rw;

architecture model of sram_1rw is

    -- Largura de um byte habilitável.
    constant LANE_BITS : positive := data_width / byte_lanes;

begin

    proc_access : process (i_clk) is

        -- Vetor de palavras da SRAM.
        type words_t is array (0 to word_count - 1) of std_logic_vector(data_width - 1 downto 0);

        -- Conteúdo alocado dinamicamente: uma memória grande não cabe na pilha do simulador.
        type words_ptr_t is access words_t;

        -- Conteúdo da SRAM, indefinido até a primeira escrita.
        variable words : words_ptr_t;
        -- Índice da palavra pedida.
        variable index : natural;
        -- O endereço é definido e está dentro da memória.
        variable valid : boolean;

    begin

        if words = null then
            words := new words_t;
        end if;

        if rising_edge(i_clk) then
            valid := false;

            if (i_wren = '1' or i_rden = '1') and not is_x(i_address) then
                index := to_integer(unsigned(i_address));
                valid := index < word_count;
            end if;

            if i_wren = '1' then
                if valid then

                    for lane in 0 to byte_lanes - 1 loop

                        if i_byteena(lane) = '1' then
                            words(index)((lane + 1) * LANE_BITS - 1 downto lane * LANE_BITS) :=
                                i_data((lane + 1) * LANE_BITS - 1 downto lane * LANE_BITS);
                        end if;

                    end loop;

                end if;

                if i_rden = '1' then
                    o_q <= (others => 'X');

                    -- Nenhum projeto do repositório lê e escreve no mesmo ciclo;
                    -- o aviso denuncia quem passar a fazê-lo.
                    report "sram_1rw: read and write in the same cycle, the output is undefined"
                        severity warning;
                end if;
            elsif i_rden = '1' then
                if valid then
                    o_q <= words(index);
                else
                    o_q <= (others => 'X');
                end if;
            end if;
        end if;

    end process proc_access;

end architecture model;
