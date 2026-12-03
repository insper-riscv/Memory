-- =============================================================================
-- Leitura de arquivo .mif nos modelos de simulação das macros
--
-- Lê o conteúdo de uma ROM no formato que o riscv-tools escreve: cabeçalho, linhas
-- "ENDEREÇO : PALAVRA;" e faixas "[INÍCIO..FIM] : PALAVRA;", com endereços e dados em
-- hexadecimal, entre "CONTENT BEGIN" e "END;". Só para simulação.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

package mif_pkg is

    -- Maior número de bits de uma palavra que o leitor aceita.
    constant MIF_MAX_BITS : positive := 64;

    -- Conteúdo de uma memória, uma palavra de MIF_MAX_BITS bits por endereço.
    type mif_words_t is array (natural range <>) of std_logic_vector(MIF_MAX_BITS - 1 downto 0);

    -- Conteúdo alocado dinamicamente: uma memória grande não cabe na pilha do simulador.
    type mif_words_ptr_t is access mif_words_t;

    -- Aloca em words word_count palavras e as lê do arquivo; um endereço ausente fica indefinido ('U').
    procedure read_mif (
        file_name  : in    string;
        word_count : in    positive;
        words      : inout mif_words_ptr_t
    );

end package mif_pkg;

library std;
use std.textio.all;

package body mif_pkg is

    -- Número hexadecimal lido de text a partir de position, que fica no primeiro caractere depois dele.
    procedure read_hex (
        text     : in    string;
        position : inout positive;
        value    : out   std_logic_vector(MIF_MAX_BITS - 1 downto 0)
    ) is

        -- Número acumulado, um dígito de cada vez.
        variable result : std_logic_vector(MIF_MAX_BITS - 1 downto 0) := (others => '0');
        -- Valor do dígito lido, ou -1 quando o caractere não é um dígito.
        variable digit  : integer;

    begin

        while position <= text'high loop

            case text(position) is

                when '0' to '9' =>

                    digit := character'pos(text(position)) - character'pos('0');

                when 'A' to 'F' =>

                    digit := character'pos(text(position)) - character'pos('A') + 10;

                when 'a' to 'f' =>

                    digit := character'pos(text(position)) - character'pos('a') + 10;

                when others =>

                    digit := - 1;

            end case;

            exit when digit < 0;

            result   := result(MIF_MAX_BITS - 5 downto 0) & std_logic_vector(to_unsigned(digit, 4));
            position := position + 1;

        end loop;

        value := result;

    end procedure read_hex;

    -- Avança position até o primeiro dígito hexadecimal.
    procedure skip_to_digit (
        text     : in    string;
        position : inout positive
    ) is
    begin

        while position <= text'high loop

            case text(position) is

                when '0' to '9' | 'A' to 'F' | 'a' to 'f' =>

                    exit;

                when others =>

                    position := position + 1;

            end case;

        end loop;

    end procedure skip_to_digit;

    procedure read_mif (
        file_name  : in    string;
        word_count : in    positive;
        words      : inout mif_words_ptr_t
    ) is

        -- Arquivo a ler.
        file     source   : text;
        -- Resultado da abertura do arquivo.
        variable status   : file_open_status;
        -- Linha corrente.
        variable current  : line;
        -- A linha corrente está entre "CONTENT BEGIN" e "END;".
        variable content  : boolean;
        -- Posição de leitura na linha.
        variable position : positive;
        -- Primeiro endereço da linha.
        variable first    : std_logic_vector(MIF_MAX_BITS - 1 downto 0);
        -- Último endereço da linha (igual ao primeiro fora de uma faixa).
        variable last     : std_logic_vector(MIF_MAX_BITS - 1 downto 0);
        -- Palavra da linha.
        variable word     : std_logic_vector(MIF_MAX_BITS - 1 downto 0);
        -- Primeiro caractere que não é espaço.
        variable head     : natural;

    begin

        words   := new mif_words_t(0 to word_count - 1);
        content := false;

        file_open(status, source, file_name, read_mode);

        assert status = open_ok
            report "mif_pkg: cannot open " & file_name
            severity failure;

        while not endfile(source) loop

            readline(source, current);
            head := 0;

            for index in current'range loop

                if current(index) /= ' ' and current(index) /= HT then
                    head := index;
                    exit;
                end if;

            end loop;

            next when head = 0;

            if not content then
                content := current'high >= head + 6 and current(head to head + 6) = "CONTENT";
                next;
            end if;

            next when current'high >= head + 4 and current(head to head + 4) = "BEGIN";
            exit when current'high >= head + 2 and current(head to head + 2) = "END";

            position := head;

            if current(head) = '[' then
                position := head + 1;
                read_hex(current.all, position, first);
                skip_to_digit(current.all, position);
                read_hex(current.all, position, last);
            else
                read_hex(current.all, position, first);
                last := first;
            end if;

            -- Pula "]" e ":" até o primeiro dígito da palavra.
            while position <= current'high and current(position) /= ':' loop

                position := position + 1;

            end loop;

            skip_to_digit(current.all, position);
            read_hex(current.all, position, word);

            assert to_integer(unsigned(last(30 downto 0))) < word_count
                report "mif_pkg: " & file_name & " has an address beyond the memory"
                severity failure;

            for address in to_integer(unsigned(first(30 downto 0))) to to_integer(unsigned(last(30 downto 0))) loop

                words(address) := word;

            end loop;

        end loop;

        file_close(source);

    end procedure read_mif;

end package body mif_pkg;
