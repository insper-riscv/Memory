#!/bin/bash
# Decide, entre os engines, se toda prova formal vale (veja
# docs/pt-br/formal/formal.md, seção 9). Lê os arquivos result-<engine>.jsonl
# que `make formal FORMAL_ENGINE=<engine>` escreve (formal/all.sh), na pasta
# dada e nas abaixo dela, e precisa de jq. Roda de qualquer pasta:
#   bash formal/aggregate.sh <pasta com os result-<engine>.jsonl>
#
# Para cada prova, um engine responde pass ou fail; um error (a ferramenta
# não chegou a um veredito) ou um skip (o engine não roda aquele tipo de
# prova) não é resposta. A prova vale quando tem ao menos uma resposta, as
# respostas não se contradizem e são a esperada. O código de saída é 0
# quando toda prova vale. A tabela das provas por engine vai para a saída e,
# com GITHUB_STEP_SUMMARY definida, para o resumo do job.
set -euo pipefail

# Agrupa as linhas por prova e decide o resultado de cada uma.
readonly DECIDE='
  group_by(.block + "/" + .tag)
  | map({
      key: (.[0].block + "/" + .[0].tag),
      label: .[0].label,
      expected: (map(.expected) | unique),
      cells: (map({(.engine): {verdict: .verdict, seconds: .seconds}})
        | add),
      answers: (map(select(.verdict == "pass" or .verdict == "fail")
        | .verdict) | unique)
    }
    | . + {result:
        (if (.expected | length) != 1
         then "the engines expect different results"
         elif (.answers | length) == 0 then "NO ANSWER"
         elif (.answers | length) > 1 then "DISAGREEMENT"
         elif .answers[0] != .expected[0] then "WRONG"
         else "ok" end)})
'

# write_summary <cabeçalho> <linhas> <ruins> <total>: tabela em Markdown no
# resumo do job.
write_summary() {
  local row
  {
    echo "### formal: proofs by engine"
    echo
    printf '| %s |\n' "${1//$'\t'/ | }"
    printf '|%s\n' \
      "$(awk -F'\t' '{ for (i = 1; i <= NF; i++) printf " :--- |" }' <<<"$1")"
    while IFS= read -r row; do
      printf '| %s |\n' "${row//$'\t'/ | }"
    done <<<"$2"
    echo
    if [[ "$3" -eq 0 ]]; then
      echo "Every proof holds."
    else
      echo "**$3 of $4 proofs do not hold.**"
    fi
  } >>"${GITHUB_STEP_SUMMARY}"
}

main() {
  local usage="usage: bash formal/aggregate.sh <directory with the "
  usage+="result-<engine>.jsonl files>"
  local dir="${1:?${usage}}"
  local files decided engines total bad rows header
  mapfile -t files < <(find "${dir}" -name 'result-*.jsonl' -size +0c | sort)
  if [[ "${#files[@]}" -eq 0 ]]; then
    echo "formal: no engine left results in ${dir}, so no proof was decided" >&2
    exit 1
  fi
  decided="$(jq -s "${DECIDE}" "${files[@]}")"
  engines="$(jq -r '[.[].cells | keys[]] | unique | join(" ")' <<<"${decided}")"
  total="$(jq 'length' <<<"${decided}")"
  bad="$(jq '[.[] | select(.result != "ok")] | length' <<<"${decided}")"
  if [[ "${total}" -eq 0 ]]; then
    echo "formal: the results hold no proof" >&2
    exit 1
  fi
  # Uma linha por prova: chave, esperado, uma célula por engine (veredito e
  # segundos, ou - quando o engine não a rodou) e o resultado.
  rows="$(jq -r --arg engines "${engines}" '
    ($engines | split(" ")) as $e
    | .[]
    | . as $p
    | [$p.key, $p.expected[0]]
      + [$e[] | ($p.cells[.] // null)
        | if . == null then "-"
          else (.verdict + (if .verdict == "skip" then ""
            else " " + (.seconds | tostring) + "s" end)) end]
      + [$p.result]
    | @tsv' <<<"${decided}")"
  header="$(printf 'proof\texpected\t%s\tresult' \
    "$(tr ' ' '\t' <<<"${engines}")")"

  echo "formal: ${total} proofs, engines: ${engines}"
  # Alinha as colunas da tabela.
  printf '%s\n%s\n' "${header}" "${rows}" | awk -F'\t' '
    { for (i = 1; i <= NF; i++) {
        cell[NR, i] = $i
        if (length($i) > width[i]) width[i] = length($i)
      }
      cols = NF }
    END { for (r = 1; r <= NR; r++) {
        line = ""
        for (i = 1; i <= cols; i++)
          line = line sprintf("%-" width[i] "s  ", cell[r, i])
        print line
      } }'
  if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
    write_summary "${header}" "${rows}" "${bad}" "${total}"
  fi
  if [[ "${bad}" -gt 0 ]]; then
    echo "formal: ${bad} of ${total} proofs do not hold:" >&2
    jq -r '.[] | select(.result != "ok")
      | "  \(.key) (\(.label)): \(.result)"' <<<"${decided}" >&2
    exit 1
  fi
  echo "formal: every proof holds"
}

main "$@"
