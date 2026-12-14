-- =============================================================================
-- Porta do hospedeiro na frente de um chip de RAM de uma porta
--
-- Fica entre quem usa o chip (o núcleo, com o contrato de dados do ram_chip) e o chip (a SRAM, pelo sram_ctrl), e
-- atende também o mestre de depuração (sdram_dbg_master), que fala por alternância: cada inversão de i_dbg_req_tog é
-- um pedido de uma palavra, e o_dbg_ack_tog a repete quando ele termina. Assim o hospedeiro carrega um programa e lê e
-- escreve a RAM pela JTAG com o mesmo protocolo da SDRAM. Os três lados usam o mesmo relógio.
--
-- Concessão. Com o chip livre, o pedido é registrado na borda e chega ao chip no ciclo seguinte, então cada acesso
-- do núcleo leva um ciclo a mais. Com os dois pedindo, ganha o que não foi atendido por último (o núcleo na primeira
-- vez), e um acesso nunca é interrompido.
--
-- Reset do núcleo. i_cpu_rst afasta o lado do núcleo sem parar o hospedeiro, que carrega o programa com o núcleo em
-- reset. Um acesso do núcleo que o reset pega no meio termina sozinho: os sinais do pedido são os registrados, o
-- bloco dá o avanço ao chip no lugar do núcleo e fica livre. i_rst reinicia o bloco inteiro e não pode depender do
-- reset do núcleo.
--
-- Dado lido. O chip tem um só registrador de leitura, que o acesso do hospedeiro troca. O núcleo tem o próprio: no
-- ciclo seguinte ao fim da leitura ele vê o dado do chip, que o bloco guarda para os ciclos que vêm depois. Uma
-- escrita não muda o dado que o núcleo vê. O dado lido pelo hospedeiro fica registrado desde antes de o_dbg_ack_tog
-- até o pedido seguinte.
--
-- O chip precisa deixar o pronto em '0' no ciclo seguinte ao avanço, como todos os chips de RAM do repositório.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.config_pkg.all;

entity ram_dbg_port is
    generic (
        -- Bits do endereço de palavra do mestre de depuração (o addr_bits dele).
        addr_bits : positive range 1 to XLEN - 2 := 23
    );
    port (
        -- Clock do módulo.
        i_clk     : in    std_logic;
        -- Reset do bloco, ativo em '1'.
        i_rst     : in    std_logic;
        -- Reset do núcleo, ativo em '1'; afasta só o lado do núcleo.
        i_cpu_rst : in    std_logic;

        -- Núcleo: endereço de byte do pedido, já no chip.
        i_addr    : in    addr_st;
        -- Núcleo: pedido de leitura ('1').
        i_rden    : in    std_logic;
        -- Núcleo: pedido de escrita ('1'), que prevalece sobre a leitura.
        i_wren    : in    std_logic;
        -- Núcleo: dado de escrita (a palavra 0 da linha).
        i_wdata   : in    word_st;
        -- Núcleo: habilita de bytes da escrita, um bit por byte.
        i_byteena : in    std_logic_vector(XLEN / 8 - 1 downto 0);
        -- Núcleo: pedido de linha de quatro palavras ('1').
        i_line    : in    std_logic;
        -- Núcleo: palavras 1 a 3 do dado de escrita da linha.
        i_wdata_x : in    std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');
        -- Núcleo: o pedido foi consumido neste ciclo.
        i_advance : in    std_logic;
        -- Núcleo: pedido concluído.
        o_ready   : out   std_logic;
        -- Núcleo: palavra lida.
        o_rdata   : out   word_st;
        -- Núcleo: palavras 1 a 3 da linha lida.
        o_rdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0);

        -- Hospedeiro: alternância que pede um acesso.
        i_dbg_req_tog : in    std_logic;
        -- Hospedeiro: alternância que confirma o acesso concluído.
        o_dbg_ack_tog : out   std_logic;
        -- Hospedeiro: o acesso é uma escrita.
        i_dbg_we      : in    std_logic;
        -- Hospedeiro: endereço de palavra, contado do começo do chip.
        i_dbg_addr    : in    std_logic_vector(addr_bits - 1 downto 0);
        -- Hospedeiro: dado de escrita.
        i_dbg_wdata   : in    word_st;
        -- Hospedeiro: habilita de bytes da escrita.
        i_dbg_be      : in    std_logic_vector(XLEN / 8 - 1 downto 0);
        -- Hospedeiro: palavra lida.
        o_dbg_rdata   : out   word_st;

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
end entity ram_dbg_port;

architecture rtl of ram_dbg_port is

    -- Estados: livre, acesso do núcleo, acesso do hospedeiro, acesso abandonado pelo reset do núcleo, e os dois ciclos
    -- seguintes ao fim de uma leitura, em que o chip mostra o dado dela.
    type state_t is (S_IDLE, S_CPU, S_DBG, S_DRAIN, S_CPU_DATA, S_DBG_DATA);

    -- Estado atual.
    signal state      : state_t                                       := S_IDLE;
    -- O último atendido foi o núcleo ('1') ou o hospedeiro ('0').
    signal last_cpu   : std_logic                                     := '0';
    -- Há um acesso em curso no chip.
    signal access_on  : std_logic;
    -- Endereço registrado do acesso.
    signal addr_q     : addr_st                                        := (others => '0');
    -- O acesso registrado é uma escrita.
    signal we_q       : std_logic                                     := '0';
    -- Dado de escrita registrado.
    signal wdata_q    : word_st                                        := (others => '0');
    -- Habilita de bytes registrado.
    signal be_q       : std_logic_vector(XLEN / 8 - 1 downto 0)       := (others => '0');
    -- O acesso registrado é de linha.
    signal line_q     : std_logic                                     := '0';
    -- Palavras 1 a 3 do dado de escrita registrado.
    signal wdata_x_q  : std_logic_vector(3 * XLEN - 1 downto 0)       := (others => '0');
    -- Alternância de resposta ao hospedeiro.
    signal ack_q      : std_logic                                     := '0';
    -- Pedido do hospedeiro à espera.
    signal dbg_pend   : std_logic;
    -- Pedido do núcleo à espera.
    signal cpu_pend   : std_logic;
    -- Última palavra lida pelo núcleo.
    signal cpu_data_q : word_st                                        := (others => '0');
    -- Palavras 1 a 3 da última linha lida pelo núcleo.
    signal cpu_line_q : std_logic_vector(3 * XLEN - 1 downto 0)       := (others => '0');
    -- Última palavra lida pelo hospedeiro.
    signal dbg_data_q : word_st                                        := (others => '0');

begin

    cpu_pend  <= (i_rden or i_wren) and not i_cpu_rst;
    dbg_pend  <= i_dbg_req_tog xor ack_q;
    access_on <= '1' when state = S_CPU or state = S_DBG or state = S_DRAIN else '0';

    o_addr    <= addr_q;
    o_rden    <= access_on and not we_q;
    o_wren    <= access_on and we_q;
    o_wdata   <= wdata_q;
    o_byteena <= be_q;
    o_line    <= line_q;
    o_wdata_x <= wdata_x_q;
    o_advance <= i_advance and not i_cpu_rst when state = S_CPU else
                 i_ready when state = S_DBG or state = S_DRAIN else
                 '0';

    o_ready       <= i_ready when state = S_CPU else '0';
    o_rdata       <= i_rdata when state = S_CPU_DATA else cpu_data_q;
    o_rdata_x     <= i_rdata_x when state = S_CPU_DATA else cpu_line_q;
    o_dbg_ack_tog <= ack_q;
    o_dbg_rdata   <= dbg_data_q;

    proc_state : process (i_clk) is
    begin

        if rising_edge(i_clk) then
            if i_rst = '1' then
                state    <= S_IDLE;
                last_cpu <= '0';
                ack_q    <= '0';
                we_q     <= '0';
            else

                case state is

                    when S_IDLE =>

                        if cpu_pend = '1' and (dbg_pend = '0' or last_cpu = '0') then
                            state     <= S_CPU;
                            addr_q    <= i_addr;
                            we_q      <= i_wren;
                            wdata_q   <= i_wdata;
                            be_q      <= i_byteena;
                            line_q    <= i_line;
                            wdata_x_q <= i_wdata_x;
                        elsif dbg_pend = '1' then
                            state     <= S_DBG;
                            addr_q    <= std_logic_vector(resize(unsigned(i_dbg_addr) & "00", addr_q'length));
                            we_q      <= i_dbg_we;
                            wdata_q   <= i_dbg_wdata;
                            be_q      <= i_dbg_be;
                            line_q    <= '0';
                            wdata_x_q <= (others => '0');
                        end if;

                    when S_CPU =>

                        last_cpu <= '1';
                        if i_cpu_rst = '1' then
                            state <= S_DRAIN;
                        elsif i_ready = '1' and i_advance = '1' then
                            if we_q = '1' then
                                state <= S_IDLE;
                            else
                                state <= S_CPU_DATA;
                            end if;
                        end if;

                    when S_DBG =>

                        last_cpu <= '0';
                        if i_ready = '1' then
                            if we_q = '1' then
                                state <= S_IDLE;
                                ack_q <= i_dbg_req_tog;
                            else
                                state <= S_DBG_DATA;
                            end if;
                        end if;

                    when S_DRAIN =>

                        if i_ready = '1' then
                            state <= S_IDLE;
                        end if;

                    when S_CPU_DATA =>

                        state <= S_IDLE;

                    when S_DBG_DATA =>

                        state <= S_IDLE;
                        ack_q <= i_dbg_req_tog;

                end case;

            end if;
        end if;

    end process proc_state;

    proc_read_data : process (i_clk) is
    begin

        if rising_edge(i_clk) then
            if i_rst = '1' or i_cpu_rst = '1' then
                cpu_data_q <= (others => '0');
                cpu_line_q <= (others => '0');
            elsif state = S_CPU_DATA then
                cpu_data_q <= i_rdata;
                cpu_line_q <= i_rdata_x;
            end if;
            if i_rst = '1' then
                dbg_data_q <= (others => '0');
            elsif state = S_DBG_DATA then
                dbg_data_q <= i_rdata;
            end if;
        end if;

    end process proc_read_data;

end architecture rtl;
