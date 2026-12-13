#!/usr/bin/env bash
#
# Compila os executaveis do AgeBackup em um ambiente separado de homologacao.
#
# O codigo vem de um commit exato (git archive), nunca do working tree, para que
# o build seja reproduzivel. Nada e instalado: usa o .venv e o PyInstaller ja
# presentes no projeto. Nao toca em dist/, no cron nem na configuracao de
# producao.
#
# Uso:
#     ./packaging/build-homolog.sh [ref] [destino]
#
# Padroes: ref HEAD (o commit atual; alteracoes nao commitadas ficam de fora),
# destino ~/agebackup-teste

set -euo pipefail

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ref="${1:-HEAD}"
destino="${2:-$HOME/agebackup-teste}"

commit="$(git -C "$raiz" rev-parse --verify "${ref}^{commit}")"
describe="$(git -C "$raiz" describe --tags --always "$commit" 2>/dev/null || git -C "$raiz" rev-parse --short "$commit")"

binarios=(
    agebackup-gui
    agebackup-backup
    agebackup-setup
    agebackup-compactar
    agebackup-enviar
    agebackup-rotina
)

echo ">> Homologacao: ref=$ref commit=$commit destino=$destino"

rm -rf "$destino/src" "$destino/bin" "$destino/build"
rm -f "$destino/SHA256SUMS"
for nome in "${binarios[@]}"; do
    rm -f "$destino/$nome"
done
mkdir -p "$destino/src" "$destino/build"

echo ">> Extraindo $commit com git archive"
git -C "$raiz" archive --format=tar "$commit" | tar -x -C "$destino/src"

for nome in "${binarios[@]}"; do
    echo ">> $nome"
    (
        cd "$raiz"
        uv run --no-sync pyinstaller \
            --noconfirm \
            --clean \
            --distpath "$destino" \
            --workpath "$destino/build" \
            "$destino/src/packaging/$nome.spec"
    )
done

(
    cd "$destino"
    sha256sum "${binarios[@]}" > SHA256SUMS
)

{
    echo "# Build de homologacao"
    echo
    echo "- Ref: \`$ref\`"
    echo "- Commit: \`$commit\`"
    echo "- Describe: \`$describe\`"
    echo "- Data (UTC): $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    echo "- Origem: \`git archive\` (sem .git)"
    echo
    echo "## Comando"
    echo
    echo '```bash'
    echo "./packaging/build-homolog.sh $ref \"$destino\""
    echo '```'
    echo
    echo "## Hashes"
    echo
    echo '```'
    cat "$destino/SHA256SUMS"
    echo '```'
} > "$destino/BUILD.md"

echo
echo ">> Pronto:"
ls -lh "$destino"/agebackup-*
