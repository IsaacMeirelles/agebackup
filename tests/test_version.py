"""A versao exposta pelo pacote bate com o pyproject.toml."""

import tomllib
from pathlib import Path

from agebackup import __version__


def test_versao_bate_com_pyproject():
    raiz = Path(__file__).resolve().parents[1]
    dados = tomllib.loads((raiz / "pyproject.toml").read_text(encoding="utf-8"))
    assert __version__ == dados["project"]["version"]
