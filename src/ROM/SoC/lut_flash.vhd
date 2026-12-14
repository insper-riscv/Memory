-- =============================================================================
-- Memória de instruções interna em lógica (LUT ou MLAB), com as portas da entidade flash
--
-- Faz o papel da memória de instruções quando o conteúdo fica fora dos blocos de RAM. A porta A
-- é lida pelo estágio de busca (IF) e a porta B, pelo estágio MEM como dado e
-- pelo carregador (flash_loader) como escrita. O conteúdo inicial vem do
-- init_file, gravado no bitstream.
--
-- Com MLAB (ram_style "MLAB, no_rw_check", Cyclone V) a memória é a lut_ram de
-- duas leituras e escrita pela porta B, e o carregador da JTAG regrava o
-- conteúdo com o núcleo parado. Sem MLAB (ram_style "logic", Cyclone IV E e MAX
-- 10) os registradores não recebem o conteúdo de um arquivo, então a memória são
-- duas cópias da ROM em tabelas de consulta, uma por porta de leitura: a escrita
-- pela porta B é ignorada e o conteúdo só muda gerando o bitstream de novo.
--
-- Leitura síncrona sem registrador de saída nas duas portas, como a entidade flash: o
-- endereço é capturado na borda do clock da porta e a palavra aparece na saída
-- logo depois dela.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;

library work;
use work.utils_pkg.all;

entity lut_flash is
    generic (
        -- Tamanho da memória em bytes, uma potência de dois: é o que ela ocupa na FPGA.
        size_bytes : positive := 32768;
        -- Arquivo .mif do conteúdo inicial.
        init_file  : string   := "./init.mif";
        -- Estilo da RAM com escrita: "MLAB, no_rw_check" (escreve) ou "logic" (duas ROMs, sem escrita).
        ram_style  : string   := "MLAB, no_rw_check"
    );
    port (
        -- Clock da porta A; a borda de subida captura o endereço e a habilitação.
        i_clk_a     : in    std_logic                                                  := '1';
        -- Índice da palavra lida pela porta A (endereço de byte sem os dois bits baixos).
        i_address_a : in    std_logic_vector(log2_exact(size_bytes) - 3 downto 0);
        -- Habilita a leitura da porta A quando em '1'.
        i_rden_a    : in    std_logic                                                  := '1';
        -- Palavra lida pela porta A.
        o_q_a       : out   std_logic_vector(31 downto 0);
        -- Clock da porta B; a borda de subida captura endereço, dado e habilitações.
        i_clk_b     : in    std_logic                                                  := '1';
        -- Índice da palavra acessada pela porta B.
        i_address_b : in    std_logic_vector(log2_exact(size_bytes) - 3 downto 0);
        -- Habilita a leitura da porta B quando em '1'.
        i_rden_b    : in    std_logic                                                  := '1';
        -- Habilita a escrita da porta B quando em '1' (ignorada sem MLAB).
        i_wren_b    : in    std_logic                                                  := '0';
        -- Dado de escrita da porta B.
        i_data_b    : in    std_logic_vector(31 downto 0)                              := (others => '0');
        -- Palavra lida pela porta B.
        o_q_b       : out   std_logic_vector(31 downto 0)
    );
end entity lut_flash;

architecture rtl of lut_flash is

begin

    -- Com MLAB: uma cópia do conteúdo por porta de leitura, escritas juntas pela porta B.

    gen_writable : if ram_style /= "logic" generate

        inst_lut_ram : entity work.lut_ram
            generic map (
                operation_mode => "DUAL_PORT",
                word_count     => size_bytes / 4,
                address_width  => log2_exact(size_bytes) - 2,
                init_file      => init_file,
                ram_style      => ram_style
            )
            port map (
                i_clk_a     => i_clk_a,
                i_address_a => i_address_a,
                i_rden_a    => i_rden_a,
                o_q_a       => o_q_a,
                i_clk_b     => i_clk_b,
                i_address_b => i_address_b,
                i_data_b    => i_data_b,
                i_rden_b    => i_rden_b,
                i_wren_b    => i_wren_b,
                o_q_b       => o_q_b
            );

    end generate gen_writable;

    -- Sem MLAB: duas ROMs com o mesmo conteúdo, e a escrita da porta B não chega a nenhuma.

    gen_rom : if ram_style = "logic" generate

        inst_rom_a : entity work.lut_ram
            generic map (
                operation_mode => "ROM",
                word_count     => size_bytes / 4,
                address_width  => log2_exact(size_bytes) - 2,
                init_file      => init_file
            )
            port map (
                i_clk_a     => i_clk_a,
                i_address_a => i_address_a,
                i_rden_a    => i_rden_a,
                o_q_a       => o_q_a,
                o_q_b       => open
            );

        inst_rom_b : entity work.lut_ram
            generic map (
                operation_mode => "ROM",
                word_count     => size_bytes / 4,
                address_width  => log2_exact(size_bytes) - 2,
                init_file      => init_file
            )
            port map (
                i_clk_a     => i_clk_b,
                i_address_a => i_address_b,
                i_rden_a    => i_rden_b,
                o_q_a       => o_q_b,
                o_q_b       => open
            );

    end generate gen_rom;

end architecture rtl;
