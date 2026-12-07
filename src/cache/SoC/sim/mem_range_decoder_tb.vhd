-- =============================================================================
-- Banco de teste do decodificador de faixas
--
-- O simulador não passa um vetor por generic, então este topo recebe o tamanho e a marca de dado atrasado de até três
-- escravos em generics separados e monta os vetores do mem_range_decoder. Os escravos são o teste que dirige as
-- portas.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use work.config_pkg.all;

entity mem_range_decoder_tb is
    generic (
        -- Número de escravos.
        slaves    : positive range 1 to 3 := 3;
        -- Início da faixa do escravo 0, em KiB.
        base_kib  : natural               := 4;
        -- Início da faixa do escravo 0, em KiB, nas faixas soltas; negativo deixa as faixas contíguas.
        loose0    : integer               := -1;
        -- Início da faixa do escravo 1, em KiB, nas faixas soltas.
        loose1    : integer               := -1;
        -- Início da faixa do escravo 2, em KiB, nas faixas soltas.
        loose2    : integer               := -1;
        -- Ciclos a mais antes da resposta fora de todas as faixas.
        hole_wait : natural range 0 to 15 := 0;
        -- Tamanho da faixa do escravo 0, em KiB.
        size0_kib : positive              := 64;
        -- Tamanho da faixa do escravo 1, em KiB.
        size1_kib : positive              := 128;
        -- Tamanho da faixa do escravo 2, em KiB.
        size2_kib : positive              := 4;
        -- O escravo 0 só troca o dado na borda do avanço.
        late0     : boolean               := false;
        -- O escravo 1 só troca o dado na borda do avanço.
        late1     : boolean               := false;
        -- O escravo 2 só troca o dado na borda do avanço.
        late2     : boolean               := true;
        -- O pedido fora de todas as faixas segue o dado atrasado.
        late_outside : boolean            := false
    );
    port (
        -- Clock do módulo.
        i_clk : in    std_logic;
        -- Reset, ativo em '1'.
        i_rst : in    std_logic;
        -- Mestre: endereço do pedido.
        i_addr    : in    addr_st;
        -- Mestre: pedido de leitura.
        i_rden    : in    std_logic;
        -- Mestre: pedido de linha.
        i_line    : in    std_logic;
        -- Mestre: o pedido foi consumido.
        i_advance : in    std_logic;
        -- Mestre: pedido concluído.
        o_ready   : out   std_logic;
        -- Mestre: algum escravo ocupado.
        o_busy    : out   std_logic;
        -- Mestre: palavra lida.
        o_rdata   : out   word_st;
        -- Mestre: palavras 1 a 3 da linha.
        o_rdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0);
        -- Escravos: endereço do pedido.
        o_s_addr    : out   addr_st;
        -- Escravos: pedido de linha.
        o_s_line    : out   std_logic;
        -- Escravos: pedido de leitura por escravo.
        o_s_rden    : out   std_logic_vector(slaves - 1 downto 0);
        -- Escravos: avanço por escravo.
        o_s_advance : out   std_logic_vector(slaves - 1 downto 0);
        -- Escravos: pedido concluído por escravo.
        i_s_ready   : in    std_logic_vector(slaves - 1 downto 0);
        -- Escravos: ocupado por escravo.
        i_s_busy    : in    std_logic_vector(slaves - 1 downto 0);
        -- Escravos: palavra lida de cada escravo.
        i_s_rdata   : in    std_logic_vector(slaves * XLEN - 1 downto 0);
        -- Escravos: palavras 1 a 3 da linha de cada escravo.
        i_s_rdata_x : in    std_logic_vector(slaves * 3 * XLEN - 1 downto 0);
        -- Mestre: pedido de escrita.
        i_wren : in    std_logic;
        -- Mestre: dado de escrita.
        i_wdata : in    word_st;
        -- Mestre: habilita de bytes.
        i_byteena : in    std_logic_vector(XLEN / 8 - 1 downto 0);
        -- Mestre: palavras 1 a 3 do dado de escrita.
        i_wdata_x : in    std_logic_vector(3 * XLEN - 1 downto 0);
        -- Escravos: pedido de escrita por escravo.
        o_s_wren : out   std_logic_vector(slaves - 1 downto 0);
        -- Escravos: dado de escrita.
        o_s_wdata : out   word_st;
        -- Escravos: habilita de bytes.
        o_s_byteena : out   std_logic_vector(XLEN / 8 - 1 downto 0);
        -- Escravos: palavras 1 a 3 do dado de escrita.
        o_s_wdata_x : out   std_logic_vector(3 * XLEN - 1 downto 0)
    );
end entity mem_range_decoder_tb;

architecture structural of mem_range_decoder_tb is

    -- Tamanhos dos três escravos possíveis.
    constant ALL_SIZES : integer_vector(0 to 2) := (size0_kib, size1_kib, size2_kib);
    -- Marcas de atraso dos três escravos possíveis.
    constant ALL_LATE  : boolean_vector(0 to 2) := (late0, late1, late2);
    -- Inícios soltos dos três escravos possíveis.
    constant ALL_BASES : integer_vector(0 to 2) := (loose0, loose1, loose2);

    -- Os inícios que o decodificador recebe: os soltos, ou o padrão das faixas contíguas.

    function bases return integer_vector is

        -- O padrão do decodificador.
        constant CONTIGUOUS : integer_vector(0 to 0) := (0 => -1);

    begin

        if loose0 < 0 then
            return CONTIGUOUS;
        end if;

        return ALL_BASES(0 to slaves - 1);

    end function bases;

begin

    inst_decoder : entity work.mem_range_decoder
        generic map (
            slaves     => slaves,
            base_kib   => base_kib,
            bases_kib  => bases,
            hole_wait  => hole_wait,
            size_kib   => ALL_SIZES(0 to slaves - 1),
            late_rdata => ALL_LATE(0 to slaves - 1),
            late_outside => late_outside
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
            o_s_addr    => o_s_addr,
            o_s_line    => o_s_line,
            o_s_rden    => o_s_rden,
            o_s_advance => o_s_advance,
            i_s_ready   => i_s_ready,
            i_s_busy    => i_s_busy,
            i_s_rdata   => i_s_rdata,
            i_s_rdata_x => i_s_rdata_x,
            i_wren      => i_wren,
            i_wdata     => i_wdata,
            i_byteena   => i_byteena,
            i_wdata_x   => i_wdata_x,
            o_s_wren    => o_s_wren,
            o_s_wdata   => o_s_wdata,
            o_s_byteena => o_s_byteena,
            o_s_wdata_x => o_s_wdata_x
        );

end architecture structural;
