# shellcheck shell=bash
# Carregado (source) pelos scripts formal/*/run.sh, nunca executado. Roda
# as provas lado a lado, no máximo FORMAL_JOBS por vez (padrão: os núcleos,
# até 8), com o engine de FORMAL_ENGINE. Quem o carrega define BLOCK, SRC,
# PROPS, OUT, fail e a função netlist <vhdl> <nome>.

COMMON_PY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.py"
JOBS="${FORMAL_JOBS:-$(nproc)}"
if [[ "${JOBS}" -gt 8 ]]; then JOBS=8; fi
ENGINE="${FORMAL_ENGINE:-bitwuzla}"
readonly COMMON_PY JOBS ENGINE
case "${ENGINE}" in
  yices | bitwuzla | abc-bmc3) ;;
  *)
    echo "FORMAL_ENGINE must be yices, bitwuzla or abc-bmc3," \
      "not '${ENGINE}'" >&2
    exit 2
    ;;
esac

# O all.sh exporta FORMAL_SLOTS; um script rodado sozinho cria os seus.
if [[ -z "${FORMAL_SLOTS:-}" ]]; then
  FORMAL_SLOTS="$(mktemp -d)"
  export FORMAL_SLOTS
  trap 'rm -rf "${FORMAL_SLOTS}"' EXIT
fi

# Chama um subcomando do common.py com o contexto do script.
common() {
  FORMAL_ENGINE="${ENGINE}" FORMAL_OUT="${OUT:-.}" \
    FORMAL_BLOCK="${BLOCK:-}" FORMAL_PROPS="${PROPS:-}" \
    FORMAL_BITWUZLA_SLOW="${BITWUZLA_SLOW:-}" \
    FORMAL_LONG_TAGS="${LONG_TAGS:-}" \
    uv run --script --quiet "${COMMON_PY}" "$@"
}

# Espera um slot livre (um diretório; o mkdir é atômico) e o põe em slot.
acquire() {
  local i
  while :; do
    for i in $(seq 1 "${JOBS}"); do
      if mkdir "${FORMAL_SLOTS}/${i}" 2>/dev/null; then
        slot="${i}"
        return
      fi
    done
    sleep 0.5
  done
}

release() { rmdir "${FORMAL_SLOTS}/${slot}" 2>/dev/null || true; }

# start <comando...>: roda o comando em segundo plano quando houver slot.
start() {
  (
    acquire
    trap release EXIT
    "$@"
  ) &
}

# prove <netlist> <prove|bmc|cover> <profundidade> <defines> <tag>
prove() { common prove "$@"; }

# expect <rótulo> <PASS|FAIL> <tag>: marca fail=1 se o veredito difere.
expect() { common expect "$@" || fail=1; }

# expose <netlist> <sinal[:bit alto]>...: expõe fios como saídas dbg_.
expose() { common expose "$@"; }

# formal_vhdl <vhdl> <nome>: cópia sem altera_attribute; imprime o caminho.
formal_vhdl() { common formal-vhdl "$@"; }

# ghdl_run <argumentos do ghdl>: falha se o ghdl avisar.
ghdl_run() { common ghdl-run "$@"; }

# mutant_run <nome> <sed>: prova de segurança do VHDL com um defeito.
mutant_run() {
  sed "$2" "${SRC}" >"${OUT}/mut_$1.vhd"
  if cmp -s "${SRC}" "${OUT}/mut_$1.vhd"; then
    echo "ERROR the edit of the mutant did not change the file" \
      >"${OUT}/mut_$1.res"
    return
  fi
  netlist "${OUT}/mut_$1.vhd" "mut_$1"
  prove "mut_$1_dbg.v" bmc "${MUT_DEPTH:-30}" "${MUT_DEFS:-}" "mut_$1"
}

# start_mutant <nome> <sed>: cada defeito tem de fazer a prova falhar.
start_mutant() { start mutant_run "$@"; }

# finish <rótulo> <pasta dos logs>: imprime o resumo e sai com 1 se fail=1.
finish() {
  if [[ "${fail}" -eq 0 ]]; then
    echo "$1: all expectations met"
  else
    echo "$1: FAILED (logs in $2)"
    exit 1
  fi
}
