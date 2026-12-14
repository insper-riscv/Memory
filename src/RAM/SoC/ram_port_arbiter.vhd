-- =============================================================================
-- Árbitro da porta de dados e da porta de instruções para um chip de RAM de uma porta
--
-- O SoC tem, na memória de dados, uma porta para os dados (mestre A, que lê e escreve) e outra para a busca de
-- instruções (mestre B, que só lê). Um chip que tem uma porta só (a SRAM e a RAM emulada) recebe os dois por este
-- bloco. Cada lado tem o contrato de dados do ram_chip: o pedido fica no barramento até o_ready, o_ready é um nível
-- até o advance e o dado lido só muda na borda desse advance. A SDRAM e o modelo de chip já têm as duas portas e não
-- passam por aqui.
-- Concessão. Com o chip livre, o pedido é registrado como dono na borda e chega ao chip no ciclo seguinte, então cada
-- acesso leva um ciclo a mais. Com os dois pedindo, ganha o mestre que não foi atendido por último (A na primeira
-- vez). O dono fica com o chip até a borda em que o pronto do chip e o advance dele valem juntos, então um acesso
-- nunca é interrompido, e nenhum mestre espera mais que um acesso do outro. O mestre mantém o pedido até o_ready, como
-- no contrato.
--
-- Dado lido. O chip tem um só registrador de leitura, que o acesso do outro mestre troca. Por isso cada mestre tem o
-- próprio registrador: no ciclo seguinte ao fim da leitura o mestre vê o dado do chip, que o registrador dele guarda
-- para os ciclos que vêm depois. Uma escrita não muda o dado que o mestre vê. Nenhum acesso começa no chip nesse
-- ciclo, porque a concessão seguinte só chega a ele um ciclo depois.
--
-- O chip precisa deixar o pronto em '0' no ciclo seguinte ao advance, como todos os chips de RAM do repositório.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use work.config_pkg.all;

entity ram_port_arbiter is
    port (
        -- Clock do módulo.
        i_clk : in    std_logic;
        -- Reset, ativo em '1'.
        i_rst : in    std_logic;

        -- Mestre A (dados): endereço de byte do pedido.
        i_a_addr    : in    addr_st;
        -- Mestre A: pedido de leitura ('1').
        i_a_rden    : in    std_logic;
        -- Mestre A: pedido de escrita ('1'), que prevalece sobre a leitura.
        i_a_wren    : in    std_logic;
        -- Mestre A: dado de escrita (a palavra 0 da linha).
        i_a_wdata   : in    word_st;
        -- Mestre A: habilita de bytes da escrita, um bit por byte.
        i_a_byteena : in    std_logic_vector(XLEN / 8 - 1 downto 0);
        -- Mestre A: pedido de linha de quatro palavras ('1').
        i_a_line    : in    std_logic;
        -- Mestre A: palavras 1 a 3 do dado de escrita da linha.
        i_a_wdata_x : in    std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');
        -- Mestre A: o pedido foi consumido neste ciclo.
        i_a_advance : in    std_logic;
        -- Mestre A: pedido concluído.
        o_a_ready   : out   std_logic;
        -- Mestre A: palavra lida.
        o_a_rdata   : out   word_st;
        -- Mestre A: palavras 1 a 3 da linha lida.
        o_a_rdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0);

        -- Mestre B (instruções): endereço de byte do pedido.
        i_b_addr    : in    addr_st;
        -- Mestre B: pedido de leitura ('1').
        i_b_rden    : in    std_logic;
        -- Mestre B: pedido de linha de quatro palavras ('1').
        i_b_line    : in    std_logic;
        -- Mestre B: o pedido foi consumido neste ciclo.
        i_b_advance : in    std_logic;
        -- Mestre B: pedido concluído.
        o_b_ready   : out   std_logic;
        -- Mestre B: palavra lida.
        o_b_rdata   : out   word_st;
        -- Mestre B: palavras 1 a 3 da linha lida.
        o_b_rdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0);

        -- Chip: endereço do pedido.
        o_addr    : out   addr_st;
        -- Chip: pedido de leitura.
        o_rden    : out   std_logic;
        -- Chip: pedido de escrita.
        o_wren    : out   std_logic;
        -- Chip: dado de escrita.
        o_wdata   : out   word_st;
        -- Chip: habilita de bytes.
        o_byteena : out   std_logic_vector(XLEN / 8 - 1 downto 0);
        -- Chip: pedido de linha.
        o_line    : out   std_logic;
        -- Chip: palavras 1 a 3 do dado de escrita.
        o_wdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0);
        -- Chip: o pedido foi consumido.
        o_advance : out   std_logic;
        -- Chip: pedido concluído.
        i_ready   : in    std_logic;
        -- Chip: palavra lida.
        i_rdata   : in    word_st;
        -- Chip: palavras 1 a 3 da linha lida.
        i_rdata_x : in    std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0')
    );
end entity ram_port_arbiter;

architecture rtl of ram_port_arbiter is

    -- Possíveis donos do chip: nenhum, o mestre A ou o mestre B.
    type owner_t is (O_NONE, O_A, O_B);

    -- Dono atual do chip, atualizado a cada concessão.
    signal owner     : owner_t                                 := O_NONE;
    -- O último mestre atendido foi o A ('1') ou o B ('0').
    signal last_a    : std_logic                               := '0';
    -- O acesso concedido ao mestre A é uma escrita.
    signal a_write_q : std_logic                               := '0';
    -- A leitura do mestre A terminou no ciclo anterior, o chip mostra o dado dela.
    signal a_fresh_q : std_logic                               := '0';
    -- A leitura do mestre B terminou no ciclo anterior, o chip mostra o dado dela.
    signal b_fresh_q : std_logic                               := '0';
    -- Última palavra lida pelo mestre A.
    signal a_data_q  : word_st                                  := (others => '0');
    -- Palavras 1 a 3 da última linha lida pelo mestre A.
    signal a_line_q  : std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');
    -- Última palavra lida pelo mestre B.
    signal b_data_q  : word_st                                  := (others => '0');
    -- Palavras 1 a 3 da última linha lida pelo mestre B.
    signal b_line_q  : std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');

begin

    o_addr    <= i_a_addr when owner = O_A else i_b_addr;
    o_line    <= i_a_line when owner = O_A else i_b_line;
    o_rden    <= i_a_rden when owner = O_A else
                 i_b_rden when owner = O_B else
                 '0';
    o_wren    <= i_a_wren when owner = O_A else '0';
    o_wdata   <= i_a_wdata;
    o_byteena <= i_a_byteena;
    o_wdata_x <= i_a_wdata_x;
    o_advance <= i_a_advance when owner = O_A else
                 i_b_advance when owner = O_B else
                 '0';

    o_a_ready   <= i_ready when owner = O_A else '0';
    o_b_ready   <= i_ready when owner = O_B else '0';
    o_a_rdata   <= i_rdata when a_fresh_q = '1' else a_data_q;
    o_a_rdata_x <= i_rdata_x when a_fresh_q = '1' else a_line_q;
    o_b_rdata   <= i_rdata when b_fresh_q = '1' else b_data_q;
    o_b_rdata_x <= i_rdata_x when b_fresh_q = '1' else b_line_q;

    proc_arbiter : process (i_clk) is
    begin

        if rising_edge(i_clk) then
            if i_rst = '1' then
                owner     <= O_NONE;
                last_a    <= '0';
                a_write_q <= '0';
                a_fresh_q <= '0';
                b_fresh_q <= '0';
            else
                a_fresh_q <= '0';
                b_fresh_q <= '0';

                case owner is

                    when O_NONE =>

                        if (i_a_rden = '1' or i_a_wren = '1') and (i_b_rden = '0' or last_a = '0') then
                            owner     <= O_A;
                            a_write_q <= i_a_wren;
                        elsif i_b_rden = '1' then
                            owner <= O_B;
                        end if;

                    when O_A =>

                        last_a <= '1';
                        if i_a_advance = '1' and i_ready = '1' then
                            owner     <= O_NONE;
                            a_fresh_q <= not a_write_q;
                        end if;

                    when O_B =>

                        last_a <= '0';
                        if i_b_advance = '1' and i_ready = '1' then
                            owner     <= O_NONE;
                            b_fresh_q <= '1';
                        end if;

                end case;

            end if;
        end if;

    end process proc_arbiter;

    proc_read_data : process (i_clk) is
    begin

        if rising_edge(i_clk) then
            if i_rst = '1' then
                a_data_q <= (others => '0');
                a_line_q <= (others => '0');
                b_data_q <= (others => '0');
                b_line_q <= (others => '0');
            else
                if a_fresh_q = '1' then
                    a_data_q <= i_rdata;
                    a_line_q <= i_rdata_x;
                end if;
                if b_fresh_q = '1' then
                    b_data_q <= i_rdata;
                    b_line_q <= i_rdata_x;
                end if;
            end if;
        end if;

    end process proc_read_data;

end architecture rtl;
