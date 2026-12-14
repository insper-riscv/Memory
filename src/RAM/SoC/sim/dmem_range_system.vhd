-- =============================================================================
-- Sistema de teste de várias memórias de dados atrás das duas portas da memória de dados do SoC
--
-- Três memórias contíguas de 4 KiB a partir do início da janela, ligadas como um topo de placa as liga:
--
--   faixa 0, 0 a 4 KiB      SRAM assíncrona (controlador e modelo do chip), uma porta, atrás do árbitro
--   faixa 1, 4 a 8 KiB      RAM emulada em bloco, uma porta, atrás do árbitro, endereço menos o início da faixa
--   faixa 2, 8 a 12 KiB     duas pontes da SDRAM e o árbitro dela, com um controlador de resposta fixa, endereço
--                           menos o início da faixa
--
-- Um decodificador de faixas fica na porta de dados e outro na porta de instruções, e as portas deste topo são as da
-- memória de dados do SoC (o_dmemd_* e o_dmemi_*, vistas do lado de quem responde). As linhas são escritas com todos
-- os bytes.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.config_pkg.all;

entity dmem_range_system is
    generic (
        -- Latência emulada da RAM em bloco, em bordas (0 usa só a do bloco).
        emulated_latency : natural := 0;
        -- Ciclos que o controlador de resposta fixa da SDRAM leva em cada pedido.
        sdram_delay      : natural := 6
    );
    port (
        -- Clock do sistema, de 20 ns (o período que os tempos da SRAM supõem).
        i_clk : in    std_logic;
        -- Reset, ativo em '1'.
        i_rst : in    std_logic;

        -- Porta de dados: endereço de byte.
        i_dmemd_addr    : in    addr_st;
        -- Porta de dados: dado de escrita.
        i_dmemd_wdata   : in    word_st;
        -- Porta de dados: habilita de bytes.
        i_dmemd_byteena : in    std_logic_vector(XLEN / 8 - 1 downto 0);
        -- Porta de dados: pedido de leitura.
        i_dmemd_rden    : in    std_logic;
        -- Porta de dados: pedido de escrita.
        i_dmemd_wren    : in    std_logic;
        -- Porta de dados: pedido de linha.
        i_dmemd_line    : in    std_logic;
        -- Porta de dados: o pedido foi consumido.
        i_dmemd_advance : in    std_logic;
        -- Porta de dados: palavras 1 a 3 do dado de escrita.
        i_dmemd_wdata_x : in    std_logic_vector(3 * XLEN - 1 downto 0);
        -- Porta de dados: pedido concluído.
        o_dmemd_ready   : out   std_logic;
        -- Porta de dados: palavra lida.
        o_dmemd_rdata   : out   word_st;
        -- Porta de dados: palavras 1 a 3 da linha lida.
        o_dmemd_rdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0);

        -- Porta de instruções: endereço de byte.
        i_dmemi_addr    : in    addr_st;
        -- Porta de instruções: pedido de leitura.
        i_dmemi_rden    : in    std_logic;
        -- Porta de instruções: pedido de linha.
        i_dmemi_line    : in    std_logic;
        -- Porta de instruções: o pedido foi consumido.
        i_dmemi_advance : in    std_logic;
        -- Porta de instruções: pedido concluído.
        o_dmemi_ready   : out   std_logic;
        -- Porta de instruções: palavra lida.
        o_dmemi_rdata   : out   word_st;
        -- Porta de instruções: palavras 1 a 3 da linha lida.
        o_dmemi_rdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0)
    );
end entity dmem_range_system;

architecture structural of dmem_range_system is

    -- Bytes de cada faixa.
    constant RANGE_BYTES : natural := 4096;
    -- Bits do índice de palavra de uma faixa.
    constant WORD_BITS   : natural := 10;

    -- Barramento de um escravo de uma porta.
    subtype wide_st is std_logic_vector(3 * XLEN - 1 downto 0);

    -- Sinais por faixa, um bit por escravo.
    subtype slave_bits_st is std_logic_vector(2 downto 0);

    -- Palavra do controlador de resposta fixa.
    type store_t is array (0 to RANGE_BYTES / 4 - 1) of word_st;

    -- Decodificador de dados: endereço, dado e habilita comuns.
    signal d_addr  : addr_st;
    -- Decodificador de dados: dado de escrita.
    signal d_wdata : word_st;
    -- Decodificador de dados: habilita de bytes.
    signal d_be    : std_logic_vector(XLEN / 8 - 1 downto 0);
    -- Decodificador de dados: pedido de linha.
    signal d_line  : std_logic;
    -- Decodificador de dados: palavras 1 a 3 do dado de escrita.
    signal d_wdx   : wide_st;
    -- Decodificador de dados: pedido de leitura por escravo.
    signal d_rden  : slave_bits_st;
    -- Decodificador de dados: pedido de escrita por escravo.
    signal d_wren  : slave_bits_st;
    -- Decodificador de dados: avanço por escravo.
    signal d_adv   : slave_bits_st;
    -- Decodificador de dados: pedido concluído por escravo.
    signal d_ready : slave_bits_st;
    -- Decodificador de dados: palavra lida de cada escravo.
    signal d_rdata : std_logic_vector(3 * XLEN - 1 downto 0);
    -- Decodificador de dados: palavras 1 a 3 de cada escravo.
    signal d_rdx   : std_logic_vector(9 * XLEN - 1 downto 0);

    -- Decodificador de instruções: endereço comum.
    signal n_addr  : addr_st;
    -- Decodificador de instruções: pedido de linha.
    signal n_line  : std_logic;
    -- Decodificador de instruções: pedido de leitura por escravo.
    signal n_rden  : slave_bits_st;
    -- Decodificador de instruções: avanço por escravo.
    signal n_adv   : slave_bits_st;
    -- Decodificador de instruções: pedido concluído por escravo.
    signal n_ready : slave_bits_st;
    -- Decodificador de instruções: palavra lida de cada escravo.
    signal n_rdata : std_logic_vector(3 * XLEN - 1 downto 0);
    -- Decodificador de instruções: palavras 1 a 3 de cada escravo.
    signal n_rdx   : std_logic_vector(9 * XLEN - 1 downto 0);

    -- Chip da SRAM, lado do árbitro: endereço.
    signal s_addr    : addr_st;
    -- Chip da SRAM: pedido de leitura.
    signal s_rden    : std_logic;
    -- Chip da SRAM: pedido de escrita.
    signal s_wren    : std_logic;
    -- Chip da SRAM: dado de escrita.
    signal s_wdata   : word_st;
    -- Chip da SRAM: habilita de bytes.
    signal s_be      : std_logic_vector(XLEN / 8 - 1 downto 0);
    -- Chip da SRAM: pedido de linha.
    signal s_line    : std_logic;
    -- Chip da SRAM: palavras 1 a 3 do dado de escrita.
    signal s_wdx     : wide_st;
    -- Chip da SRAM: avanço.
    signal s_adv     : std_logic;
    -- Chip da SRAM: pedido concluído.
    signal s_ready   : std_logic;
    -- Chip da SRAM: palavra lida.
    signal s_rdata   : word_st;
    -- Chip da SRAM: palavras 1 a 3 lidas.
    signal s_rdx     : wide_st;

    -- RAM emulada, lado do árbitro: endereço.
    signal e_addr    : addr_st;
    -- RAM emulada: pedido de leitura.
    signal e_rden    : std_logic;
    -- RAM emulada: pedido de escrita.
    signal e_wren    : std_logic;
    -- RAM emulada: dado de escrita.
    signal e_wdata   : word_st;
    -- RAM emulada: habilita de bytes.
    signal e_be      : std_logic_vector(XLEN / 8 - 1 downto 0);
    -- RAM emulada: pedido de linha.
    signal e_line    : std_logic;
    -- RAM emulada: palavras 1 a 3 do dado de escrita.
    signal e_wdx     : wide_st;
    -- RAM emulada: avanço.
    signal e_adv     : std_logic;
    -- RAM emulada: pedido concluído.
    signal e_ready   : std_logic;
    -- RAM emulada: palavra lida.
    signal e_rdata   : word_st;
    -- RAM emulada: palavras 1 a 3 lidas.
    signal e_rdx     : wide_st;

    -- Endereços das faixas 1 e 2 sem o início de cada uma.
    signal emu_d_addr : addr_st;
    -- Endereço da porta de instruções na RAM emulada.
    signal emu_n_addr : addr_st;
    -- Endereço da ponte de dados da SDRAM.
    signal dram_d_addr : addr_st;
    -- Endereço da ponte de instruções da SDRAM.
    signal dram_n_addr : addr_st;

    -- Bloco de RAM: índice da palavra.
    signal m_addr : std_logic_vector(WORD_BITS - 1 downto 0);
    -- Bloco de RAM: dado de escrita.
    signal m_wdata : std_logic_vector(31 downto 0);
    -- Bloco de RAM: habilita de bytes.
    signal m_be    : std_logic_vector(3 downto 0);
    -- Bloco de RAM: leitura.
    signal m_rden  : std_logic;
    -- Bloco de RAM: escrita.
    signal m_wren  : std_logic;
    -- Bloco de RAM: palavra lida.
    signal m_q     : std_logic_vector(31 downto 0);

    -- SRAM: endereço do chip.
    signal pin_addr : std_logic_vector(19 downto 0);
    -- SRAM: dado que o controlador quer dirigir.
    signal ctrl_dq  : std_logic_vector(15 downto 0);
    -- SRAM: o controlador dirige o barramento.
    signal ctrl_oe  : std_logic;
    -- SRAM: dado que o controlador dirige no fio, 'Z' quando solto.
    signal ctrl_drv : std_logic_vector(15 downto 0);
    -- SRAM: dado que o chip dirige no fio.
    signal chip_dq  : std_logic_vector(15 downto 0);
    -- SRAM: o fio do barramento de dados, resolvido.
    signal dq_bus   : std_logic_vector(15 downto 0);
    -- SRAM: habilitação do chip.
    signal ce_n     : std_logic;
    -- SRAM: habilitação da saída.
    signal oe_n     : std_logic;
    -- SRAM: habilitação de escrita.
    signal we_n     : std_logic;
    -- SRAM: byte baixo.
    signal lb_n     : std_logic;
    -- SRAM: byte alto.
    signal ub_n     : std_logic;

    -- SDRAM: toggle de pedido da ponte de dados.
    signal a_req  : std_logic;
    -- SDRAM: toggle de resposta à ponte de dados.
    signal a_ack  : std_logic;
    -- SDRAM: a ponte de dados escreve.
    signal a_we   : std_logic;
    -- SDRAM: endereço de palavra da ponte de dados.
    signal a_word : std_logic_vector(WORD_BITS - 1 downto 0);
    -- SDRAM: dado de escrita da ponte de dados.
    signal a_data : word_st;
    -- SDRAM: habilita de bytes da ponte de dados.
    signal a_be   : std_logic_vector(XLEN / 8 - 1 downto 0);
    -- SDRAM: linha da ponte de dados.
    signal a_line : std_logic;
    -- SDRAM: palavras 1 a 3 escritas pela ponte de dados.
    signal a_wdx  : wide_st;
    -- SDRAM: habilita de bytes das palavras 1 a 3.
    signal a_bex  : std_logic_vector(3 * XLEN / 8 - 1 downto 0);
    -- SDRAM: palavra lida pela ponte de dados.
    signal a_q    : word_st;
    -- SDRAM: palavras 1 a 3 lidas pela ponte de dados.
    signal a_qx   : wide_st;
    -- SDRAM: toggle de pedido da ponte de instruções.
    signal b_req  : std_logic;
    -- SDRAM: toggle de resposta à ponte de instruções.
    signal b_ack  : std_logic;
    -- SDRAM: endereço de palavra da ponte de instruções.
    signal b_word : std_logic_vector(WORD_BITS - 1 downto 0);
    -- SDRAM: linha da ponte de instruções.
    signal b_line : std_logic;
    -- SDRAM: palavra lida pela ponte de instruções.
    signal b_q    : word_st;
    -- SDRAM: palavras 1 a 3 lidas pela ponte de instruções.
    signal b_qx   : wide_st;
    -- SDRAM: toggle de pedido ao controlador.
    signal c_req  : std_logic;
    -- SDRAM: toggle de resposta do controlador.
    signal c_ack  : std_logic                                := '0';
    -- SDRAM: o controlador escreve.
    signal c_we   : std_logic;
    -- SDRAM: endereço de palavra do controlador.
    signal c_word : std_logic_vector(WORD_BITS - 1 downto 0);
    -- SDRAM: dado de escrita do controlador.
    signal c_data : word_st;
    -- SDRAM: habilita de bytes do controlador.
    signal c_be   : std_logic_vector(XLEN / 8 - 1 downto 0);
    -- SDRAM: linha do controlador.
    signal c_line : std_logic;
    -- SDRAM: palavras 1 a 3 escritas pelo controlador.
    signal c_wdx  : wide_st;
    -- SDRAM: habilita de bytes das palavras 1 a 3 do controlador.
    signal c_bex  : std_logic_vector(3 * XLEN / 8 - 1 downto 0);
    -- SDRAM: palavra lida pelo controlador.
    signal c_q    : word_st                                   := (others => '0');
    -- SDRAM: palavras 1 a 3 lidas pelo controlador.
    signal c_qx   : wide_st                                   := (others => '0');
    -- SDRAM: ciclos já esperados pelo pedido em andamento.
    signal waited : natural range 0 to sdram_delay           := 0;

    -- Endereço sem o início da faixa de índice n.

    function offset_of (addr : addr_st; n : natural) return addr_st is
    begin

        return std_logic_vector(unsigned(addr) - n * RANGE_BYTES);

    end function offset_of;

begin

    -- -------------------------------------------------------------------------
    -- Os dois decodificadores, um por porta do SoC
    -- -------------------------------------------------------------------------

    inst_data_decoder : entity work.mem_range_decoder
        generic map (
            slaves     => 3,
            base_kib   => 0,
            size_kib   => (4, 4, 4),
            late_rdata => (true, true, true),
            late_outside => true
        )
        port map (
            i_clk       => i_clk,
            i_rst       => i_rst,
            i_addr      => i_dmemd_addr,
            i_rden      => i_dmemd_rden,
            i_line      => i_dmemd_line,
            i_advance   => i_dmemd_advance,
            o_ready     => o_dmemd_ready,
            o_busy      => open,
            o_rdata     => o_dmemd_rdata,
            o_rdata_x   => o_dmemd_rdata_x,
            o_s_addr    => d_addr,
            o_s_line    => d_line,
            o_s_rden    => d_rden,
            o_s_advance => d_adv,
            i_s_ready   => d_ready,
            i_s_rdata   => d_rdata,
            i_s_rdata_x => d_rdx,
            i_wren      => i_dmemd_wren,
            i_wdata     => i_dmemd_wdata,
            i_byteena   => i_dmemd_byteena,
            i_wdata_x   => i_dmemd_wdata_x,
            o_s_wren    => d_wren,
            o_s_wdata   => d_wdata,
            o_s_byteena => d_be,
            o_s_wdata_x => d_wdx
        );

    inst_instruction_decoder : entity work.mem_range_decoder
        generic map (
            slaves     => 3,
            base_kib   => 0,
            size_kib   => (4, 4, 4),
            late_rdata => (true, true, true),
            late_outside => true
        )
        port map (
            i_clk       => i_clk,
            i_rst       => i_rst,
            i_addr      => i_dmemi_addr,
            i_rden      => i_dmemi_rden,
            i_line      => i_dmemi_line,
            i_advance   => i_dmemi_advance,
            o_ready     => o_dmemi_ready,
            o_busy      => open,
            o_rdata     => o_dmemi_rdata,
            o_rdata_x   => o_dmemi_rdata_x,
            o_s_addr    => n_addr,
            o_s_line    => n_line,
            o_s_rden    => n_rden,
            o_s_advance => n_adv,
            i_s_ready   => n_ready,
            i_s_rdata   => n_rdata,
            i_s_rdata_x => n_rdx,
            o_s_wren    => open,
            o_s_wdata   => open,
            o_s_byteena => open,
            o_s_wdata_x => open
        );

    emu_d_addr  <= offset_of(d_addr, 1);
    emu_n_addr  <= offset_of(n_addr, 1);
    dram_d_addr <= offset_of(d_addr, 2);
    dram_n_addr <= offset_of(n_addr, 2);

    -- -------------------------------------------------------------------------
    -- Faixa 0: SRAM atrás do árbitro
    -- -------------------------------------------------------------------------

    inst_sram_arbiter : entity work.ram_port_arbiter
        port map (
            i_clk       => i_clk,
            i_rst       => i_rst,
            i_a_addr    => d_addr,
            i_a_rden    => d_rden(0),
            i_a_wren    => d_wren(0),
            i_a_wdata   => d_wdata,
            i_a_byteena => d_be,
            i_a_line    => d_line,
            i_a_wdata_x => d_wdx,
            i_a_advance => d_adv(0),
            o_a_ready   => d_ready(0),
            o_a_rdata   => d_rdata(XLEN - 1 downto 0),
            o_a_rdata_x => d_rdx(3 * XLEN - 1 downto 0),
            i_b_addr    => n_addr,
            i_b_rden    => n_rden(0),
            i_b_line    => n_line,
            i_b_advance => n_adv(0),
            o_b_ready   => n_ready(0),
            o_b_rdata   => n_rdata(XLEN - 1 downto 0),
            o_b_rdata_x => n_rdx(3 * XLEN - 1 downto 0),
            o_addr      => s_addr,
            o_rden      => s_rden,
            o_wren      => s_wren,
            o_wdata     => s_wdata,
            o_byteena   => s_be,
            o_line      => s_line,
            o_wdata_x   => s_wdx,
            o_advance   => s_adv,
            i_ready     => s_ready,
            i_rdata     => s_rdata,
            i_rdata_x   => s_rdx
        );

    inst_sram : entity work.sram_ctrl
        generic map (
            clk_period_ns => 20, size_bytes => RANGE_BYTES
        )
        port map (
            i_clk        => i_clk,
            i_rst        => i_rst,
            i_addr       => s_addr,
            i_wdata      => s_wdata,
            i_byteena    => s_be,
            i_rden       => s_rden,
            i_wren       => s_wren,
            i_advance    => s_adv,
            o_ready      => s_ready,
            o_rdata      => s_rdata,
            i_line       => s_line,
            i_wdata_x    => s_wdx,
            i_byteena_x  => (others => '1'),
            o_rdata_x    => s_rdx,
            o_sram_addr  => pin_addr,
            o_sram_dq    => ctrl_dq,
            o_sram_dq_oe => ctrl_oe,
            i_sram_dq    => dq_bus,
            o_sram_ce_n  => ce_n,
            o_sram_oe_n  => oe_n,
            o_sram_we_n  => we_n,
            o_sram_lb_n  => lb_n,
            o_sram_ub_n  => ub_n
        );

    ctrl_drv <= ctrl_dq when ctrl_oe = '1' else (others => 'Z');
    dq_bus   <= ctrl_drv;
    dq_bus   <= chip_dq;

    inst_sram_chip : entity work.sram_model
        generic map (
            size_bytes => RANGE_BYTES
        )
        port map (
            i_sram_addr => pin_addr,
            i_sram_dq   => ctrl_drv,
            o_sram_dq   => chip_dq,
            i_sram_ce_n => ce_n,
            i_sram_oe_n => oe_n,
            i_sram_we_n => we_n,
            i_sram_lb_n => lb_n,
            i_sram_ub_n => ub_n,
            o_violation => open
        );

    -- -------------------------------------------------------------------------
    -- Faixa 1: RAM emulada atrás do árbitro
    -- -------------------------------------------------------------------------

    inst_emulated_arbiter : entity work.ram_port_arbiter
        port map (
            i_clk       => i_clk,
            i_rst       => i_rst,
            i_a_addr    => emu_d_addr,
            i_a_rden    => d_rden(1),
            i_a_wren    => d_wren(1),
            i_a_wdata   => d_wdata,
            i_a_byteena => d_be,
            i_a_line    => d_line,
            i_a_wdata_x => d_wdx,
            i_a_advance => d_adv(1),
            o_a_ready   => d_ready(1),
            o_a_rdata   => d_rdata(2 * XLEN - 1 downto XLEN),
            o_a_rdata_x => d_rdx(6 * XLEN - 1 downto 3 * XLEN),
            i_b_addr    => emu_n_addr,
            i_b_rden    => n_rden(1),
            i_b_line    => n_line,
            i_b_advance => n_adv(1),
            o_b_ready   => n_ready(1),
            o_b_rdata   => n_rdata(2 * XLEN - 1 downto XLEN),
            o_b_rdata_x => n_rdx(6 * XLEN - 1 downto 3 * XLEN),
            o_addr      => e_addr,
            o_rden      => e_rden,
            o_wren      => e_wren,
            o_wdata     => e_wdata,
            o_byteena   => e_be,
            o_line      => e_line,
            o_wdata_x   => e_wdx,
            o_advance   => e_adv,
            i_ready     => e_ready,
            i_rdata     => e_rdata,
            i_rdata_x   => e_rdx
        );

    inst_emulated : entity work.onchip_ram_port
        generic map (
            size_bytes => RANGE_BYTES, latency => emulated_latency
        )
        port map (
            i_clk         => i_clk,
            i_rst         => i_rst,
            i_addr        => e_addr,
            i_wdata       => e_wdata,
            i_byteena     => e_be,
            i_rden        => e_rden,
            i_wren        => e_wren,
            i_mem_advance => e_adv,
            o_ready       => e_ready,
            o_rdata       => e_rdata,
            i_line        => e_line,
            i_wdata_x     => e_wdx,
            i_byteena_x   => (others => '1'),
            o_rdata_x     => e_rdx,
            o_mem_addr    => m_addr,
            o_mem_wdata   => m_wdata,
            o_mem_byteena => m_be,
            o_mem_rden    => m_rden,
            o_mem_wren    => m_wren,
            i_mem_q       => m_q
        );

    inst_block : entity work.ram_simulation
        generic map (
            addr_width => WORD_BITS, size_bytes => RANGE_BYTES
        )
        port map (
            i_clk      => i_clk,
            i_addr     => m_addr,
            i_data_in  => m_wdata,
            o_data_out => m_q,
            i_we_ram   => m_wren,
            i_re_ram   => m_rden,
            i_en_ram   => '1',
            i_mask     => m_be
        );

    -- -------------------------------------------------------------------------
    -- Faixa 2: SDRAM, que já tem uma ponte por porta e o próprio árbitro
    -- -------------------------------------------------------------------------

    inst_data_bridge : entity work.sdram_cpu_bridge
        generic map (
            addr_bits => WORD_BITS
        )
        port map (
            i_clk_cpu     => i_clk,
            i_rst_cpu     => i_rst,
            i_addr        => dram_d_addr,
            i_wdata       => d_wdata,
            i_byteena     => d_be,
            i_rden        => d_rden(2),
            i_wren        => d_wren(2),
            i_mem_advance => d_adv(2),
            o_ready       => d_ready(2),
            o_rdata       => d_rdata(3 * XLEN - 1 downto 2 * XLEN),
            i_line        => d_line,
            i_wdata_x     => d_wdx,
            i_byteena_x   => (others => '1'),
            o_rdata_x     => d_rdx(9 * XLEN - 1 downto 6 * XLEN),
            o_req_tog     => a_req,
            i_ack_tog     => a_ack,
            i_init_done   => '1',
            o_c_we        => a_we,
            o_c_addr      => a_word,
            o_c_wdata     => a_data,
            o_c_be        => a_be,
            i_c_rdata     => a_q,
            o_c_line      => a_line,
            o_c_wdata_x   => a_wdx,
            o_c_be_x      => a_bex,
            i_c_rdata_x   => a_qx
        );

    inst_instruction_bridge : entity work.sdram_cpu_bridge
        generic map (
            addr_bits => WORD_BITS
        )
        port map (
            i_clk_cpu     => i_clk,
            i_rst_cpu     => i_rst,
            i_addr        => dram_n_addr,
            i_wdata       => (others => '0'),
            i_byteena     => (others => '0'),
            i_rden        => n_rden(2),
            i_wren        => '0',
            i_mem_advance => n_adv(2),
            o_ready       => n_ready(2),
            o_rdata       => n_rdata(3 * XLEN - 1 downto 2 * XLEN),
            i_line        => n_line,
            o_rdata_x     => n_rdx(9 * XLEN - 1 downto 6 * XLEN),
            o_req_tog     => b_req,
            i_ack_tog     => b_ack,
            i_init_done   => '1',
            o_c_we        => open,
            o_c_addr      => b_word,
            o_c_wdata     => open,
            o_c_be        => open,
            i_c_rdata     => b_q,
            o_c_line      => b_line,
            o_c_wdata_x   => open,
            o_c_be_x      => open,
            i_c_rdata_x   => b_qx
        );

    inst_sdram_arbiter : entity work.sdram_arbiter
        generic map (
            addr_bits => WORD_BITS
        )
        port map (
            i_clk         => i_clk,
            i_rst         => i_rst,
            i_a_req_tog   => a_req,
            o_a_ack_tog   => a_ack,
            i_a_we        => a_we,
            i_a_addr      => a_word,
            i_a_wdata     => a_data,
            i_a_be        => a_be,
            o_a_rdata     => a_q,
            i_a_line      => a_line,
            i_a_wdata_x   => a_wdx,
            i_a_be_x      => a_bex,
            o_a_rdata_x   => a_qx,
            i_ins_req_tog => b_req,
            o_ins_ack_tog => b_ack,
            i_ins_addr    => b_word,
            o_ins_rdata   => b_q,
            i_ins_line    => b_line,
            o_ins_rdata_x => b_qx,
            i_b_req_tog   => '0',
            o_b_ack_tog   => open,
            i_b_we        => '0',
            i_b_addr      => (others => '0'),
            i_b_wdata     => (others => '0'),
            i_b_be        => (others => '0'),
            o_b_rdata     => open,
            o_c_req_tog   => c_req,
            i_c_ack_tog   => c_ack,
            o_c_we        => c_we,
            o_c_addr      => c_word,
            o_c_wdata     => c_data,
            o_c_be        => c_be,
            i_c_rdata     => c_q,
            o_c_line      => c_line,
            o_c_wdata_x   => c_wdx,
            o_c_be_x      => c_bex,
            i_c_rdata_x   => c_qx
        );

    -- Controlador de resposta fixa: atende o pedido sdram_delay ciclos depois, sobre um vetor de palavras.
    proc_controller : process (i_clk) is

        -- Palavras do chip.
        variable store : store_t := (others => (others => '0'));
        -- Palavras do pedido, a palavra 0 nos bits mais baixos.
        variable data  : std_logic_vector(4 * XLEN - 1 downto 0);
        -- Habilita de bytes das quatro palavras.
        variable be    : std_logic_vector(4 * XLEN / 8 - 1 downto 0);
        -- Índice da palavra atendida.
        variable index : natural;
        -- Última palavra do pedido: 0 numa palavra, 3 numa linha.
        variable last  : natural;

    begin

        if rising_edge(i_clk) then
            if i_rst = '1' then
                c_ack  <= '0';
                waited <= 0;
            elsif c_req /= c_ack then
                if waited = sdram_delay then
                    data := c_wdx & c_data;
                    be   := c_bex & c_be;
                    last := 0;
                    if c_line = '1' then
                        last := 3;
                    end if;

                    for w in 0 to 3 loop

                        if w <= last then
                            index := (to_integer(unsigned(c_word)) + w) mod (RANGE_BYTES / 4);
                            if c_we = '1' then

                                for b in 0 to 3 loop

                                    if be(4 * w + b) = '1' then
                                        store(index)(8 * b + 7 downto 8 * b) :=
                                            data(XLEN * w + 8 * b + 7 downto XLEN * w + 8 * b);
                                    end if;

                                end loop;

                            elsif w = 0 then
                                c_q <= store(index);
                            else
                                c_qx(XLEN * w - 1 downto XLEN * (w - 1)) <= store(index);
                            end if;
                        end if;

                    end loop;

                    c_ack  <= c_req;
                    waited <= 0;
                else
                    waited <= waited + 1;
                end if;
            end if;
        end if;

    end process proc_controller;

end architecture structural;
