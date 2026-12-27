"""Verificação offline de integridade do backup (``--check``).

Compara o que o manifesto diz que existe com o que existe no disco. Não usa a
internet nem a API do Drive: serve para conferir se o destino (HD, cópia,
restore) está completo e íntegro, por exemplo depois de um repentim.

O que é erro de verdade (sai com código 1):

- entrada do manifesto sem arquivo local (``faltando``);
- arquivo com tamanho diferente do registrado (``tamanho_divergente``);
- manifesto ausente ou ilegível (não há o que conferir).

O que é aviso (código 0):

- ``*.tmp`` residuais de uma execução interrompida;
- arquivos no destino que ninguém baixou (``fora_do_manifesto``, só
  informativo: podem ser seus, sidecars ou sobras de renomeações antigas).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from agebackup import manifest as manifest_mod
from agebackup.backup import companheiras
from agebackup.envios import ENVIOS_NAME
from agebackup.falhas import FALHAS_NAME
from agebackup.manifest import MANIFEST_NAME, REMOCIDOS_NAME

# Extensão dos parciais gravados por manifest.salvar e downloads interrompidos.
SUFIXO_TMP = ".tmp"

# Marca usada por versões antigas da rotação. Não é mais criada, mas instalações
# existentes podem tê-la; continua sendo ignorada na conferência.
MARCA_LEGADA = ".agebackup-mes"


@dataclass
class ResultadoCheck:
    """Resultado da conferência do manifesto contra o disco."""

    manifesto_inutilizavel: bool = False
    verificados: int = 0
    faltando: list[str] = field(default_factory=list)
    tamanho_divergente: list[tuple[str, int, int]] = field(default_factory=list)
    tmp_orfaos: list[str] = field(default_factory=list)
    fora_do_manifesto: list[str] = field(default_factory=list)

    @property
    def problemas(self) -> bool:
        """Diz se há erro de verdade (o ``--check`` sai com código 1)."""
        return bool(
            self.manifesto_inutilizavel or self.faltando or self.tamanho_divergente
        )


def _manifesto_inutilizavel(destino: Path) -> bool:
    """Diz se não dá para confiar no manifesto (ausente, ruim ou de outra versão)."""
    arquivo = manifest_mod.caminho_manifesto(destino)
    if not arquivo.exists():
        return True
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except OSError, json.JSONDecodeError:
        return True
    if not isinstance(dados, dict):
        return True
    return dados.get("version") != manifest_mod.MANIFEST_VERSION


def _interno(nome: str) -> bool:
    """Arquivos internos do AgeBackup: nunca são arquivo "fora do manifesto"."""
    if nome in (
        MANIFEST_NAME,
        REMOCIDOS_NAME,
        FALHAS_NAME,
        ENVIOS_NAME,
        MARCA_LEGADA,
    ):
        return True
    # Logs de execuções anteriores, comprimidos pela rotação.
    return nome.startswith((f"{REMOCIDOS_NAME}.", f"{FALHAS_NAME}.", f"{ENVIOS_NAME}."))


def verificar(destino: Path) -> ResultadoCheck:
    """Confere o manifesto contra o que existe no disco, sem rede.

    Args:
        destino: pasta local do backup.

    Returns:
        Contagens e listas do que divergiu. Ordenadas para saída estável.
    """
    resultado = ResultadoCheck()
    resultado.manifesto_inutilizavel = _manifesto_inutilizavel(destino)
    registros = manifest_mod.carregar(destino)

    for caminho, registro in registros.items():
        resultado.verificados += 1
        arquivo = destino / caminho
        if not arquivo.is_file():
            resultado.faltando.append(caminho)
            continue
        tamanho = arquivo.stat().st_size
        if tamanho != registro.tamanho:
            resultado.tamanho_divergente.append((caminho, registro.tamanho, tamanho))

    caminhos_registrados = set(registros)
    irmas = {
        irma.relative_to(destino).as_posix()
        for caminho in registros
        for irma in companheiras(destino / caminho)
    }

    for arquivo in destino.rglob("*"):
        if not arquivo.is_file():
            continue
        nome = arquivo.name
        if nome.endswith(SUFIXO_TMP):
            resultado.tmp_orfaos.append(arquivo.relative_to(destino).as_posix())
            continue
        if _interno(nome):
            continue
        caminho = arquivo.relative_to(destino).as_posix()
        if caminho in caminhos_registrados or caminho in irmas:
            continue
        resultado.fora_do_manifesto.append(caminho)

    resultado.faltando.sort()
    resultado.tmp_orfaos.sort()
    resultado.fora_do_manifesto.sort()
    resultado.tamanho_divergente.sort()
    return resultado


# Quantos itens de cada lista o relatório mostra antes de resumir o resto.
LIMITE_MOSTRADOS = 10


def exibir(resultado: ResultadoCheck, destino: Path, *, rotulo: str = "Destino") -> int:
    """Imprime o relatório da conferência; devolve 0 (ok) ou 1 (problemas)."""
    print(f"  {rotulo:<11}: {destino}")
    print(
        "  Manifesto  : "
        + ("ausente ou ilegivel" if resultado.manifesto_inutilizavel else "ok")
    )
    print(f"  Verificados: {resultado.verificados}")

    if resultado.faltando:
        print(f"\n  Faltando no disco ({len(resultado.faltando)}):")
        for caminho in resultado.faltando[:LIMITE_MOSTRADOS]:
            print(f"    - {caminho}")
        if len(resultado.faltando) > LIMITE_MOSTRADOS:
            print(f"    ... e mais {len(resultado.faltando) - LIMITE_MOSTRADOS}.")

    if resultado.tamanho_divergente:
        print(f"\n  Tamanho divergente ({len(resultado.tamanho_divergente)}):")
        for caminho, esperado, atual in resultado.tamanho_divergente[:LIMITE_MOSTRADOS]:
            print(f"    - {caminho}  (manifesto {esperado}B, disco {atual}B)")
        if len(resultado.tamanho_divergente) > LIMITE_MOSTRADOS:
            resto = len(resultado.tamanho_divergente) - LIMITE_MOSTRADOS
            print(f"    ... e mais {resto}.")

    if resultado.tmp_orfaos:
        print(f"\n  Temporarios residuais ({len(resultado.tmp_orfaos)}):")
        for caminho in resultado.tmp_orfaos[:LIMITE_MOSTRADOS]:
            print(f"    - {caminho}")
        print("  (restos de execucoes interrompidas; nao atrapalham o backup)")

    if resultado.fora_do_manifesto:
        print(f"\n  Fora do manifesto ({len(resultado.fora_do_manifesto)}):")
        for caminho in resultado.fora_do_manifesto[:LIMITE_MOSTRADOS]:
            print(f"    - {caminho}")
        if len(resultado.fora_do_manifesto) > LIMITE_MOSTRADOS:
            print(
                "    ... e mais "
                f"{len(resultado.fora_do_manifesto) - LIMITE_MOSTRADOS}."
            )
        print("  (informativo: arquivos que o agebackup nao baixou)")

    print()
    if resultado.problemas:
        print("  ERRO: backup incompleto ou conferencia impossivel.")
        return 1
    print(f"  OK: {resultado.verificados} arquivo(s) conferido(s).")
    return 0
