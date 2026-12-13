"""Testes do parser compartilhado dos comandos."""

import argparse

import pytest

from agebackup import argumentos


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
