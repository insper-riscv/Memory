-- =============================================================================
-- Memória em lógica (LUT ou MLAB) no lugar da block_ram
--
-- Mesmos nomes de generics e de portas da block_ram, para guardar o conteúdo
-- fora dos blocos de RAM. É VHDL inferido, sem biblioteca de fabricante.
--
-- Modos (operation_mode):
--   - "ROM": só a porta A lê. O conteúdo vira tabelas de consulta (ALUT ou LE).
--   - "SINGLE_PORT": a porta A lê e escreve, com um habilita por byte.
--   - "DUAL_PORT": a porta A só lê e a porta B lê e escreve. A memória em lógica
--     tem uma só porta de escrita, então não há o modo de duas portas verdadeiras
--     da block_ram, e uma escrita pela porta A é recusada.
--
-- Estilo (ram_style, nos modos com escrita): "MLAB, no_rw_check" usa os blocos
-- de lógica configuráveis como RAM (Cyclone V); "logic" usa um registrador por
-- bit, em qualquer FPGA. Os registradores não recebem o conteúdo de um arquivo,
-- então uma memória com escrita e com init_file exige MLAB. A ROM é sempre em
-- tabelas de consulta e recebe o arquivo nas duas famílias.
--
-- Leitura síncrona sem registrador de saída: o endereço é capturado na borda de
-- subida do clock da porta e a palavra aparece na saída logo depois dela. Com a
-- leitura desabilitada a saída conserva o valor. A palavra lida no mesmo ciclo de
-- uma escrita no mesmo endereço é indefinida.
--
-- Não há regravação pelo In-System Memory Content Editor, que só alcança blocos
-- de RAM.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;

entity lut_ram is
    generic (
        -- Modo da memória: "ROM", "SINGLE_PORT" ou "DUAL_PORT".
        operation_mode : string   := "SINGLE_PORT";
        -- Quantidade de palavras de data_width bits, igual a 2 ** address_width.
        word_count     : positive := 1024;
        -- Largura do endereço de palavra, em bits.
        address_width  : positive := 10;
        -- Largura da palavra, em bits.
        data_width     : positive := 32;
        -- Bytes habilitáveis por palavra na escrita da porta A (1 = a palavra inteira; maior que 1 só no modo de uma
        -- porta).
        byte_lanes     : positive := 1;
        -- Arquivo .mif de inicialização, ou "UNUSED" para memória que nasce zerada.
        init_file      : string   := "UNUSED";
        -- Estilo da RAM no Quartus nos modos com escrita: "MLAB, no_rw_check" ou "logic".
        ram_style      : string   := "MLAB, no_rw_check"
    );
    port (
        -- Clock da porta A; a borda de subida captura endereço, dado e habilitações.
        i_clk_a     : in    std_logic                                    := '1';
        -- Índice da palavra acessada pela porta A.
        i_address_a : in    std_logic_vector(address_width - 1 downto 0);
        -- Habilita de bytes da escrita da porta A, um bit por byte ('1' escreve o byte).
        i_byteena_a : in    std_logic_vector(byte_lanes - 1 downto 0)    := (others => '1');
        -- Dado de escrita da porta A.
        i_data_a    : in    std_logic_vector(data_width - 1 downto 0)    := (others => '0');
        -- Habilita a leitura da porta A quando em '1'.
        i_rden_a    : in    std_logic                                    := '1';
        -- Habilita a escrita da porta A quando em '1' (só no modo "SINGLE_PORT").
        i_wren_a    : in    std_logic                                    := '0';
        -- Palavra lida pela porta A.
        o_q_a       : out   std_logic_vector(data_width - 1 downto 0);
        -- Clock da porta B (só no modo "DUAL_PORT").
        i_clk_b     : in    std_logic                                    := '1';
        -- Índice da palavra acessada pela porta B (só no modo "DUAL_PORT").
        i_address_b : in    std_logic_vector(address_width - 1 downto 0) := (others => '0');
        -- Dado de escrita da porta B (só no modo "DUAL_PORT").
        i_data_b    : in    std_logic_vector(data_width - 1 downto 0)    := (others => '0');
        -- Habilita a leitura da porta B quando em '1' (só no modo "DUAL_PORT").
        i_rden_b    : in    std_logic                                    := '1';
        -- Habilita a escrita da porta B quando em '1' (só no modo "DUAL_PORT").
        i_wren_b    : in    std_logic                                    := '0';
        -- Palavra lida pela porta B; zero fora do modo "DUAL_PORT".
        o_q_b       : out   std_logic_vector(data_width - 1 downto 0)
    );
end entity lut_ram;

architecture rtl of lut_ram is

    -- Largura de cada byte habilitável (a palavra inteira com um só).
    constant LANE_BITS : positive := data_width / byte_lanes;

begin

    assert operation_mode = "ROM" or operation_mode = "SINGLE_PORT" or operation_mode = "DUAL_PORT"
        report "lut_ram: unsupported operation_mode " & operation_mode & " (logic memory has a single write port)"
        severity failure;

    assert word_count = 2 ** address_width
        report "lut_ram: word_count must be 2 ** address_width"
        severity failure;

    assert data_width mod byte_lanes = 0
        report "lut_ram: data_width must be a multiple of byte_lanes"
        severity failure;

    assert operation_mode = "SINGLE_PORT" or byte_lanes = 1
        report "lut_ram: byte enables are only supported in single-port mode"
        severity failure;

    assert init_file = "UNUSED" or byte_lanes = 1
        report "lut_ram: a memory with byte enables cannot have initial content"
        severity failure;

    assert operation_mode = "ROM" or init_file = "UNUSED" or ram_style /= "logic"
        report "lut_ram: registers cannot take init_file; a writable memory with initial content needs MLAB"
        severity failure;

    -- ROM: sem porta de escrita, o conteúdo vira tabelas de consulta.

    gen_rom : if operation_mode = "ROM" generate

        inst_rom : entity work.lut_rom
            generic map (
                address_width => address_width,
                data_width    => data_width,
                init_file     => init_file
            )
            port map (
                i_clk     => i_clk_a,
                i_address => i_address_a,
                i_rden    => i_rden_a,
                o_q       => o_q_a
            );

        o_q_b <= (others => '0');
    end generate gen_rom;

    -- Uma porta: uma faixa por byte habilitável, cada uma com o seu habilita de escrita.

    gen_single : if operation_mode = "SINGLE_PORT" generate
        -- Habilita a escrita de cada faixa; sem faixas de byte a palavra inteira ignora i_byteena_a, como na block_ram.
        signal lane_we : std_logic_vector(byte_lanes - 1 downto 0);
    begin

        lane_we <= (others => i_wren_a) when byte_lanes = 1 else
                   i_byteena_a and (byte_lanes - 1 downto 0 => i_wren_a);

        gen_lanes : for lane in 0 to byte_lanes - 1 generate

            inst_lane : entity work.lut_ram_lane
                generic map (
                    address_width => address_width,
                    data_width    => LANE_BITS,
                    init_file     => init_file,
                    ram_style     => ram_style
                )
                port map (
                    i_wclk  => i_clk_a,
                    i_waddr => i_address_a,
                    i_data  => i_data_a((lane + 1) * LANE_BITS - 1 downto lane * LANE_BITS),
                    i_wren  => lane_we(lane),
                    i_rclk  => i_clk_a,
                    i_raddr => i_address_a,
                    i_rden  => i_rden_a,
                    o_q     => o_q_a((lane + 1) * LANE_BITS - 1 downto lane * LANE_BITS)
                );

        end generate gen_lanes;

        o_q_b <= (others => '0');
    end generate gen_single;

    -- Duas leituras e a escrita pela porta B: uma cópia do conteúdo por porta de leitura, escritas juntas.

    gen_dual : if operation_mode = "DUAL_PORT" generate

        assert i_wren_a /= '1'
            report "lut_ram: port A cannot write in DUAL_PORT mode"
            severity failure;

        inst_copy_a : entity work.lut_ram_lane
            generic map (
                address_width => address_width,
                data_width    => data_width,
                init_file     => init_file,
                ram_style     => ram_style
            )
            port map (
                i_wclk  => i_clk_b,
                i_waddr => i_address_b,
                i_data  => i_data_b,
                i_wren  => i_wren_b,
                i_rclk  => i_clk_a,
                i_raddr => i_address_a,
                i_rden  => i_rden_a,
                o_q     => o_q_a
            );

        inst_copy_b : entity work.lut_ram_lane
            generic map (
                address_width => address_width,
                data_width    => data_width,
                init_file     => init_file,
                ram_style     => ram_style
            )
            port map (
                i_wclk  => i_clk_b,
                i_waddr => i_address_b,
                i_data  => i_data_b,
                i_wren  => i_wren_b,
                i_rclk  => i_clk_b,
                i_raddr => i_address_b,
                i_rden  => i_rden_b,
                o_q     => o_q_b
            );

    end generate gen_dual;

end architecture rtl;
