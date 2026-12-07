# Carregado (source) pelos scripts formal/*/run.sh, nunca executado.
# Roda as provas lado a lado, no máximo FORMAL_JOBS por vez (por padrão o
# número de núcleos, até 8), com o engine de FORMAL_ENGINE. Os slots e os
# mutantes ficam aqui; prove, expect, expose, formal_vhdl e ghdl_run são
# do formal/common.py. O script que o carrega define block, out, props,
# src e fail, e a função netlist <vhdl> <nome>.

common_py="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.py"

formal_jobs="${FORMAL_JOBS:-$(nproc)}"
[[ "${formal_jobs}" -gt 8 ]] && formal_jobs=8

engine="${FORMAL_ENGINE:-bitwuzla}"
case "${engine}" in
  yices | bitwuzla | abc-bmc3) ;;
  *)
    echo "FORMAL_ENGINE must be yices, bitwuzla or abc-bmc3," \
      "not '${engine}'" >&2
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
  FORMAL_ENGINE="${engine}" FORMAL_OUT="${out:-.}" \
    FORMAL_BLOCK="${block:-}" FORMAL_PROPS="${props:-}" \
    FORMAL_BITWUZLA_SLOW="${bitwuzla_slow:-}" \
    FORMAL_LONG_TAGS="${long_tags:-}" \
    uv run --script --quiet "${common_py}" "$@"
}

# Espera um slot livre (um diretório; o mkdir é atômico) e o põe em slot.
acquire() {
  local i
  while :; do
    for i in $(seq 1 "${formal_jobs}"); do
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

# mutant_run <nome> <expressão do sed>: o netlist do VHDL com um defeito e
# a prova limitada de segurança sobre ele.
mutant_run() {
  sed "$2" "${src}" > "${out}/mut_$1.vhd"
  if cmp -s "${src}" "${out}/mut_$1.vhd"; then
    echo "ERROR the edit of the mutant did not change the file" \
      > "${out}/mut_$1.res"
    return
  fi
  netlist "${out}/mut_$1.vhd" "mut_$1"
  prove "mut_$1_dbg.v" bmc "${MUT_DEPTH:-30}" "${MUT_DEFS:-}" "mut_$1"
}

# start_mutant <nome> <expressão do sed>: cada defeito tem de fazer a
# prova de segurança falhar.
start_mutant() { start mutant_run "$@"; }
