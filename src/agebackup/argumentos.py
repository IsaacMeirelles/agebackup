"""Parser compartilhado dos comandos de linha do AgeBackup.

Mantém a ajuda curada em português (quando ``auto_help=False``) e transforma
erro de uso do argparse em mensagem curta com código 2.
"""

from __future__ import annotations

import argparse
import sys
from typing import NoReturn

from agebackup import __version__


class Parser(argparse.ArgumentParser):
    """ArgumentParser com erro de uso curto e em português."""

    def error(self, message: str) -> NoReturn:
        if message.startswith("unrecognized arguments:"):
            message = (
                "argumento desconhecido:" + message[len("unrecognized arguments:") :]
            )
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: erro de uso: {message}\n")


def criar(prog: str, *, auto_help: bool = False) -> Parser:
    """Cria o parser estrito; ``auto_help=True`` só para a rotina."""
    return Parser(prog=prog, add_help=auto_help, allow_abbrev=False)


def adicionar_versao(parser: Parser) -> None:
    """Adiciona ``--version`` lendo a constante do pacote."""
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
        help="mostra a versao e sai",
    )


def inteiro(texto: str) -> int:
    """Tipo de ``--manter``; erro vira erro de uso do argparse."""
    try:
        return int(texto)
    except ValueError as erro:
        raise argparse.ArgumentTypeError(
            f"espera um numero inteiro: {texto!r}"
        ) from erro


def workers(texto: str) -> int:
    """Tipo de ``--workers``: inteiro >= 1."""
    valor = inteiro(texto)
    if valor < 1:
        raise argparse.ArgumentTypeError("espera um inteiro >= 1")
    return valor
