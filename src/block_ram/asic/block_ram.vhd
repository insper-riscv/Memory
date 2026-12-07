-- =============================================================================
-- Memória em bloco do alvo ASIC: macros de ROM de máscara e de SRAM como caixas-pretas
--
-- Mesma entidade da block_ram da Intel, para boot_memory, flash e ram não mudarem. Em vez do
-- altsyncram, a arquitetura instancia por component as macros que o fluxo de ASIC fornece, sem
-- arquitetura neste repositório, de modo que a síntese as deixa como caixas-pretas na netlist:
--
--   | operation_mode    | init_file           | Macros                                   |
--   | SINGLE_PORT       | arquivo             | uma rom_1r                               |
--   | SINGLE_PORT       | "UNUSED"            | uma sram_1rw                             |
--   | BIDIR_DUAL_PORT   | arquivo             | duas rom_1r com o mesmo conteúdo         |
--   | BIDIR_DUAL_PORT   | "UNUSED"            | uma sram_2rw                             |
--
-- Uma memória com conteúdo inicial é uma ROM de máscara: a escrita não existe e as entradas de
-- dado e de habilitação de escrita são ignoradas. Os generics block_depth, instance_name e
-- device_family só interessam à FPGA e também são ignorados. Os modelos de simulação das macros,
-- que definem o comportamento que cada uma precisa ter, estão em sim/ e não entram na síntese.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;

entity block_ram is
    generic (
        -- Modo da memória: "SINGLE_PORT" ou "BIDIR_DUAL_PORT".
        operation_mode : string   := "SINGLE_PORT";
        -- Quantidade de palavras de data_width bits.
        word_count     : positive := 1024;
        -- Largura do endereço de palavra, em bits.
        address_width  : positive := 10;
        -- Largura da palavra, em bits.
        data_width     : positive := 32;
        -- Bytes habilitáveis por palavra na escrita da porta A (1 = a palavra inteira; maior que 1 só no modo de uma
        -- porta).
        byte_lanes     : positive := 1;
        -- Nome do conteúdo da ROM de máscara, ou "UNUSED" para uma SRAM.
        init_file      : string   := "UNUSED";
        -- Sem efeito no ASIC (nome do In-System Memory Content Editor da FPGA).
        instance_name  : string   := "";
        -- Sem efeito no ASIC (profundidade de bloco da FPGA).
        block_depth    : natural  := 0;
        -- Sem efeito no ASIC (família da FPGA).
        device_family  : string   := "Cyclone V"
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
        -- Habilita a escrita da porta A quando em '1'.
        i_wren_a    : in    std_logic                                    := '0';
        -- Palavra lida pela porta A.
        o_q_a       : out   std_logic_vector(data_width - 1 downto 0);
        -- Clock da porta B (só no modo de duas portas).
        i_clk_b     : in    std_logic                                    := '1';
        -- Índice da palavra acessada pela porta B (só no modo de duas portas).
        i_address_b : in    std_logic_vector(address_width - 1 downto 0) := (others => '0');
        -- Dado de escrita da porta B (só no modo de duas portas).
        i_data_b    : in    std_logic_vector(data_width - 1 downto 0)    := (others => '0');
        -- Habilita a leitura da porta B quando em '1' (só no modo de duas portas).
        i_rden_b    : in    std_logic                                    := '1';
        -- Habilita a escrita da porta B quando em '1' (só no modo de duas portas).
        i_wren_b    : in    std_logic                                    := '0';
        -- Palavra lida pela porta B; zero no modo de uma porta.
        o_q_b       : out   std_logic_vector(data_width - 1 downto 0)
    );
end entity block_ram;

architecture rtl of block_ram is

    -- ROM de máscara de uma porta de leitura síncrona.
    component rom_1r is
        generic (
            -- Quantidade de palavras.
            word_count    : positive;
            -- Largura do endereço de palavra, em bits.
            address_width : positive;
            -- Largura da palavra, em bits.
            data_width    : positive;
            -- Nome do conteúdo gravado na máscara.
            init_file     : string
        );
        port (
            -- Clock; a borda de subida captura o endereço e a habilitação.
            i_clk     : in    std_logic;
            -- Índice da palavra.
            i_address : in    std_logic_vector(address_width - 1 downto 0);
            -- Habilita a leitura quando em '1'; em '0' a saída conserva o valor.
            i_rden    : in    std_logic;
            -- Palavra lida.
            o_q       : out   std_logic_vector(data_width - 1 downto 0)
        );
    end component rom_1r;

    -- SRAM de uma porta com habilitação de bytes.
    component sram_1rw is
        generic (
            -- Quantidade de palavras.
            word_count    : positive;
            -- Largura do endereço de palavra, em bits.
            address_width : positive;
            -- Largura da palavra, em bits.
            data_width    : positive;
            -- Bytes habilitáveis por palavra.
            byte_lanes    : positive
        );
        port (
            -- Clock; a borda de subida captura endereço, dado e habilitações.
            i_clk     : in    std_logic;
            -- Índice da palavra.
            i_address : in    std_logic_vector(address_width - 1 downto 0);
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
    end component sram_1rw;

    -- SRAM de duas portas independentes de leitura e escrita, de palavra inteira.
    component sram_2rw is
        generic (
            -- Quantidade de palavras.
            word_count    : positive;
            -- Largura do endereço de palavra, em bits.
            address_width : positive;
            -- Largura da palavra, em bits.
            data_width    : positive
        );
        port (
            -- Clock da porta A.
            i_clk_a     : in    std_logic;
            -- Índice da palavra da porta A.
            i_address_a : in    std_logic_vector(address_width - 1 downto 0);
            -- Dado de escrita da porta A.
            i_data_a    : in    std_logic_vector(data_width - 1 downto 0);
            -- Habilita a leitura da porta A.
            i_rden_a    : in    std_logic;
            -- Habilita a escrita da porta A.
            i_wren_a    : in    std_logic;
            -- Palavra lida pela porta A.
            o_q_a       : out   std_logic_vector(data_width - 1 downto 0);
            -- Clock da porta B.
            i_clk_b     : in    std_logic;
            -- Índice da palavra da porta B.
            i_address_b : in    std_logic_vector(address_width - 1 downto 0);
            -- Dado de escrita da porta B.
            i_data_b    : in    std_logic_vector(data_width - 1 downto 0);
            -- Habilita a leitura da porta B.
            i_rden_b    : in    std_logic;
            -- Habilita a escrita da porta B.
            i_wren_b    : in    std_logic;
            -- Palavra lida pela porta B.
            o_q_b       : out   std_logic_vector(data_width - 1 downto 0)
        );
    end component sram_2rw;

begin

    assert operation_mode = "SINGLE_PORT" or operation_mode = "BIDIR_DUAL_PORT"
        report "block_ram: unsupported operation_mode " & operation_mode
        severity failure;

    assert data_width mod byte_lanes = 0
        report "block_ram: data_width must be a multiple of byte_lanes"
        severity failure;

    assert operation_mode = "SINGLE_PORT" or byte_lanes = 1
        report "block_ram: byte enables are only supported in single-port mode"
        severity failure;

    -- Uma ROM não tem escrita por byte: o conteúdo inicial numa memória gravável não existe no ASIC.
    assert init_file = "UNUSED" or byte_lanes = 1
        report "block_ram: a memory with byte enables cannot have initial content in an ASIC"
        severity failure;

    gen_rom : if operation_mode = "SINGLE_PORT" and init_file /= "UNUSED" generate

        inst_rom : component rom_1r
            generic map (
                word_count    => word_count,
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

    gen_sram : if operation_mode = "SINGLE_PORT" and init_file = "UNUSED" generate

        inst_sram : component sram_1rw
            generic map (
                word_count    => word_count,
                address_width => address_width,
                data_width    => data_width,
                byte_lanes    => byte_lanes
            )
            port map (
                i_clk     => i_clk_a,
                i_address => i_address_a,
                i_byteena => i_byteena_a,
                i_data    => i_data_a,
                i_rden    => i_rden_a,
                i_wren    => i_wren_a,
                o_q       => o_q_a
            );

        o_q_b <= (others => '0');

    end generate gen_sram;

    -- Dois conteúdos iguais, um por porta: compiladores de ROM de máscara oferecem uma porta de leitura.
    gen_dual_rom : if operation_mode = "BIDIR_DUAL_PORT" and init_file /= "UNUSED" generate

        inst_rom_a : component rom_1r
            generic map (
                word_count    => word_count,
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

        inst_rom_b : component rom_1r
            generic map (
                word_count    => word_count,
                address_width => address_width,
                data_width    => data_width,
                init_file     => init_file
            )
            port map (
                i_clk     => i_clk_b,
                i_address => i_address_b,
                i_rden    => i_rden_b,
                o_q       => o_q_b
            );

    end generate gen_dual_rom;

    gen_dual_sram : if operation_mode = "BIDIR_DUAL_PORT" and init_file = "UNUSED" generate

        inst_sram : component sram_2rw
            generic map (
                word_count    => word_count,
                address_width => address_width,
                data_width    => data_width
            )
            port map (
                i_clk_a     => i_clk_a,
                i_address_a => i_address_a,
                i_data_a    => i_data_a,
                i_rden_a    => i_rden_a,
                i_wren_a    => i_wren_a,
                o_q_a       => o_q_a,
                i_clk_b     => i_clk_b,
                i_address_b => i_address_b,
                i_data_b    => i_data_b,
                i_rden_b    => i_rden_b,
                i_wren_b    => i_wren_b,
                o_q_b       => o_q_b
            );

    end generate gen_dual_sram;

end architecture rtl;
