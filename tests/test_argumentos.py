"""Testes do parser compartilhado dos comandos."""

import argparse
import re

import pytest

from agebackup import argumentos, cli, compactacao, ftp, setup


def test_flag_desconhecida_sai_dois_com_mensagem_em_portugues(capsys):
    parser = argumentos.criar("teste")

    with pytest.raises(SystemExit) as erro:
        parser.parse_args(["--nada"])

    assert erro.value.code == 2
    saida = capsys.readouterr().err
    assert "erro de uso" in saida
    assert "--nada" in saida


def test_abreviacao_desligada():
    parser = argumentos.criar("teste")
    parser.add_argument("--status", action="store_true")

    with pytest.raises(SystemExit) as erro:
        parser.parse_args(["--stat"])

    assert erro.value.code == 2


def test_version_imprime_prog_e_versao(capsys):
    parser = argumentos.criar("teste")
    argumentos.adicionar_versao(parser)

    with pytest.raises(SystemExit) as erro:
        parser.parse_args(["--version"])

    assert erro.value.code == 0
    assert capsys.readouterr().out.strip() == "teste 0.1.0"


def test_inteiro_aceita_numero():
    assert argumentos.inteiro("7") == 7


def test_inteiro_invalido_vira_erro_de_tipo():
    with pytest.raises(argparse.ArgumentTypeError):
        argumentos.inteiro("muitos")


def test_backup_cli_workers_padrao():
    args = cli._parser().parse_args([])
    assert args.workers == 4


def test_backup_cli_aceita_workers():
    args = cli._parser().parse_args(["--workers", "2"])
    assert args.workers == 2


def test_backup_cli_workers_invalido():
    with pytest.raises(SystemExit) as erro:
        cli._parser().parse_args(["--workers", "0"])
    assert erro.value.code == 2


CURADOS = [cli, setup, compactacao, ftp]


@pytest.mark.parametrize("modulo", CURADOS)
def test_flags_da_ajuda_e_do_parser_sao_as_mesmas(modulo, capsys):
    modulo._ajuda()
    texto = capsys.readouterr().out
    citadas = set(re.findall(r"--[a-z][a-z0-9-]*", texto)) - {"--help"}
    opcoes = {
        opcao
        for acao in modulo._parser()._actions
        for opcao in acao.option_strings
        if opcao.startswith("--")
    } - {"--help"}

    assert citadas <= opcoes, f"ajuda cita e parser nao aceita: {citadas - opcoes}"
    assert (
        opcoes - {"--version"} <= citadas
    ), f"parser aceita e ajuda nao cita: {opcoes - citadas - {'--version'}}"
