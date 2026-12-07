-- =============================================================================
-- Sistema de teste do decodificador de faixas com os blocos reais
--
-- Três memórias contíguas a partir de 4 KiB, ligadas como um topo de placa as liga:
--
--   faixa 0, 4 a 8 KiB      chip de FLASH lento, que recebe o endereço sem mudança
--   faixa 1, 8 a 12 KiB     chip de FLASH rápido, que recebe o endereço menos o início da faixa dele
--   faixa 2, 12 a 16 KiB    ponte da SDRAM (dado atrasado), com um controlador de resposta fixa
--
-- Cada memória devolve em cada palavra uma marca no byte alto (A1, B2 ou C3) e o endereço de byte que ela viu nos
-- 24 bits baixos, então o teste sabe qual memória respondeu e com qual endereço.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.config_pkg.all;

entity mem_range_system is
    port (
        -- Clock do sistema.
        i_clk : in    std_logic;
        -- Reset, ativo em '1'.
        i_rst : in    std_logic;
        -- Endereço do pedido.
        i_addr    : in    addr_st;
        -- Pedido de leitura.
        i_rden    : in    std_logic;
        -- Pedido de linha.
        i_line    : in    std_logic;
        -- O pedido foi consumido.
        i_advance : in    std_logic;
        -- Pedido concluído.
        o_ready   : out   std_logic;
        -- Alguma memória ocupada.
        o_busy    : out   std_logic;
        -- Palavra lida.
        o_rdata   : out   word_st;
        -- Palavras 1 a 3 da linha.
        o_rdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0)
    );
end entity mem_range_system;

architecture structural of mem_range_system is

    -- Início da faixa 1 em bytes, subtraído do endereço do chip rápido.
    constant FAST_START : natural := 8192;
    -- Bits do endereço de palavra da ponte da SDRAM.
    constant WORD_BITS  : natural := 22;
    -- Ciclos do controlador de resposta fixa.
    constant CTRL_DELAY : natural := 6;

    -- Endereço comum aos escravos.
    signal s_addr    : addr_st;
    -- Endereço do chip rápido, já deslocado.
    signal fast_addr : addr_st;
    -- Pedido de linha comum.
    signal s_line    : std_logic;
    -- Pedido de leitura por escravo.
    signal s_rden    : std_logic_vector(2 downto 0);
    -- Avanço por escravo.
    signal s_advance : std_logic_vector(2 downto 0);
    -- Pedido concluído por escravo.
    signal s_ready   : std_logic_vector(2 downto 0);
    -- Ocupado por escravo.
    signal s_busy    : std_logic_vector(2 downto 0);
    -- Palavra lida de cada escravo.
    signal s_rdata   : std_logic_vector(3 * XLEN - 1 downto 0);
    -- Palavras 1 a 3 de cada escravo.
    signal s_rdata_x : std_logic_vector(9 * XLEN - 1 downto 0);
    -- Endereço que o chip lento pede ao armazenamento.
    signal slow_mem_addr : addr_st;
    -- Endereço que o chip rápido pede ao armazenamento.
    signal fast_mem_addr : addr_st;
    -- Palavra do armazenamento do chip lento.
    signal slow_mem_data : word_st := (others => '0');
    -- Palavra do armazenamento do chip rápido.
    signal fast_mem_data : word_st := (others => '0');
    -- Toggle de pedido da ponte ao controlador.
    signal req_tog   : std_logic;
    -- Toggle de resposta do controlador.
    signal ack_tog   : std_logic                              := '0';
    -- Endereço de palavra pedido ao controlador.
    signal c_addr    : std_logic_vector(WORD_BITS - 1 downto 0);
    -- Palavra lida do controlador.
    signal c_rdata   : word_st                                 := (others => '0');
    -- Palavras 1 a 3 lidas do controlador.
    signal c_rdata_x : std_logic_vector(3 * XLEN - 1 downto 0) := (others => '0');
    -- Ciclos já esperados pelo pedido em andamento no controlador.
    signal waited    : natural range 0 to CTRL_DELAY          := 0;

    -- Palavra que o controlador devolve para o endereço de palavra dado, deslocado de n palavras.

    function ctrl_word (
        word_addr : std_logic_vector(WORD_BITS - 1 downto 0);
        n         : natural
    ) return std_logic_vector is
    begin

        return x"C3" & std_logic_vector(unsigned(word_addr) + n) & "00";

    end function ctrl_word;

begin

    fast_addr <= std_logic_vector(unsigned(s_addr) - FAST_START);

    inst_decoder : entity work.mem_range_decoder
        generic map (
            slaves     => 3,
            base_kib   => 4,
            size_kib   => (4, 4, 4),
            late_rdata => (false, false, true)
        )
        port map (
            i_clk       => i_clk,
            i_rst       => i_rst,
            i_addr      => i_addr,
            i_rden      => i_rden,
            i_line      => i_line,
            i_advance   => i_advance,
            o_ready     => o_ready,
            o_busy      => o_busy,
            o_rdata     => o_rdata,
            o_rdata_x   => o_rdata_x,
            o_s_addr    => s_addr,
            o_s_line    => s_line,
            o_s_rden    => s_rden,
            o_s_advance => s_advance,
            i_s_ready   => s_ready,
            i_s_busy    => s_busy,
            i_s_rdata   => s_rdata,
            i_s_rdata_x => s_rdata_x
        );

    inst_slow : entity work.flash_chip
        generic map (
            first_latency => 24,
            next_latency  => 4,
            size_bytes    => 8192
        )
        port map (
            i_clk      => i_clk,
            i_rst      => i_rst,
            i_addr     => s_addr,
            i_rden     => s_rden(0),
            i_line     => s_line,
            i_advance  => s_advance(0),
            o_ready    => s_ready(0),
            o_busy     => s_busy(0),
            o_rdata    => s_rdata(XLEN - 1 downto 0),
            o_rdata_x  => s_rdata_x(3 * XLEN - 1 downto 0),
            o_mem_addr => slow_mem_addr,
            i_mem_data => slow_mem_data
        );

    inst_fast : entity work.flash_chip
        generic map (
            first_latency => 2,
            next_latency  => 2,
            size_bytes    => 4096
        )
        port map (
            i_clk      => i_clk,
            i_rst      => i_rst,
            i_addr     => fast_addr,
            i_rden     => s_rden(1),
            i_line     => s_line,
            i_advance  => s_advance(1),
            o_ready    => s_ready(1),
            o_busy     => s_busy(1),
            o_rdata    => s_rdata(2 * XLEN - 1 downto XLEN),
            o_rdata_x  => s_rdata_x(6 * XLEN - 1 downto 3 * XLEN),
            o_mem_addr => fast_mem_addr,
            i_mem_data => fast_mem_data
        );

    inst_bridge : entity work.sdram_cpu_bridge
        generic map (
            addr_bits => WORD_BITS
        )
        port map (
            i_clk_cpu     => i_clk,
            i_rst_cpu     => i_rst,
            i_addr        => s_addr,
            i_wdata       => (others => '0'),
            i_byteena     => (others => '0'),
            i_rden        => s_rden(2),
            i_wren        => '0',
            i_mem_advance => s_advance(2),
            o_ready       => s_ready(2),
            o_rdata       => s_rdata(3 * XLEN - 1 downto 2 * XLEN),
            i_line        => s_line,
            o_rdata_x     => s_rdata_x(9 * XLEN - 1 downto 6 * XLEN),
            o_req_tog     => req_tog,
            i_ack_tog     => ack_tog,
            i_init_done   => '1',
            o_c_we        => open,
            o_c_addr      => c_addr,
            o_c_wdata     => open,
            o_c_be        => open,
            i_c_rdata     => c_rdata,
            o_c_line      => open,
            o_c_wdata_x   => open,
            o_c_be_x      => open,
            i_c_rdata_x   => c_rdata_x
        );

    s_busy(2) <= s_rden(2) and not s_ready(2);

    -- Armazenamento dos dois chips (leitura registrada) e o controlador, que inverte o ack CTRL_DELAY ciclos depois.
    proc_memories : process (i_clk) is
    begin

        if rising_edge(i_clk) then
            slow_mem_data <= x"A1" & slow_mem_addr(23 downto 0);
            fast_mem_data <= x"B2" & fast_mem_addr(23 downto 0);

            if i_rst = '1' then
                ack_tog <= '0';
                waited  <= 0;
            elsif req_tog /= ack_tog then
                if waited = CTRL_DELAY then
                    c_rdata   <= ctrl_word(c_addr, 0);
                    c_rdata_x <= ctrl_word(c_addr, 3) & ctrl_word(c_addr, 2) & ctrl_word(c_addr, 1);
                    ack_tog   <= req_tog;
                    waited    <= 0;
                else
                    waited <= waited + 1;
                end if;
            end if;
        end if;

    end process proc_memories;

end architecture structural;
