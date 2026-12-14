"""Espelho incremental de uma pasta local em um servidor FTP/FTPS.

Uma pasta local é sincronizada com uma pasta remota: arquivos novos ou com
tamanho diferente sobem; os que não existem mais na fonte são removidos e as
pastas vazias são podadas. A comparação é por tamanho (mtime remoto não é
confiável). Cada arquivo sobe com um sufixo temporário e só substitui o
anterior depois do ``STOR`` integral.
"""

from __future__ import annotations

import ftplib
import time

from agebackup.ftp import CredenciaisFtp, conectar

NOME_TEMPORARIO = ".agebackup.tmp"
TENTATIVAS = 3
RETRY_DELAY = 2.0


def validar_caminho(caminho: str) -> str:
    """Normaliza a pasta remota relativa; recusa absoluta e ``..``."""
    texto = caminho.strip()
    if not texto or texto.startswith("/"):
        raise ValueError(f"pasta remota invalida: {caminho!r}")
    partes = [parte for parte in texto.split("/") if parte]
    if not partes or any(parte in {".", ".."} for parte in partes):
        raise ValueError(f"pasta remota invalida: {caminho!r}")
    return "/".join(partes)


class _Sessao:
    """Conexão FTP que reconecta e repete operações transitórias."""

    def __init__(self, credenciais: CredenciaisFtp) -> None:
        self.credenciais = credenciais
        self.atual: ftplib.FTP | None = None

    def conectar(self) -> ftplib.FTP:
        if self.atual is None:
            self.atual = conectar(self.credenciais)
        return self.atual

    def executar(self, acao):
        """Executa ``acao(conexao)``, reconectando em falhas transitórias."""
        ultimo: Exception | None = None
        for tentativa in range(TENTATIVAS):
            if tentativa:
                time.sleep(RETRY_DELAY)
                self.fechar()
            try:
                return acao(self.conectar())
            except ftplib.all_errors as erro:
                ultimo = erro
        assert ultimo is not None
        raise ultimo

    def fechar(self) -> None:
        if self.atual is None:
            return
        conexao, self.atual = self.atual, None
        try:
            conexao.quit()
        except ftplib.all_errors:
            try:
                conexao.close()
            except OSError:
                pass


def _tem_mlst(ftp: ftplib.FTP) -> bool:
    try:
        return "MLST" in ftp.feat().upper()
    except (*ftplib.all_errors, AttributeError):
        return False


def listar_remoto(ftp: ftplib.FTP, raiz_abs: str) -> tuple[dict[str, int], set[str]]:
    """Lista arquivos (tamanho) e pastas relativos à raiz informada."""
    try:
        if _tem_mlst(ftp):
            return _listar_mlsd(ftp, raiz_abs)
        return _listar_nlst(ftp, raiz_abs)
    except ftplib.all_errors:
        return {}, set()


def _listar_mlsd(ftp: ftplib.FTP, raiz_abs: str) -> tuple[dict[str, int], set[str]]:
    arquivos: dict[str, int] = {}
    pastas: set[str] = set()

    def percorrer(diretorio: str, prefixo: str) -> None:
        for nome, dados in ftp.mlsd(diretorio):
            if nome in {".", ".."}:
                continue
            rel = f"{prefixo}{nome}"
            tipo = dados.get("type", "").lower()
            if tipo == "dir":
                pastas.add(rel)
                percorrer(f"{diretorio.rstrip('/')}/{nome}", f"{rel}/")
            elif tipo == "file":
                try:
                    arquivos[rel] = int(dados.get("size", 0))
                except TypeError, ValueError:
                    arquivos[rel] = 0

    percorrer(raiz_abs, "")
    return arquivos, pastas


def _listar_nlst(ftp: ftplib.FTP, raiz_abs: str) -> tuple[dict[str, int], set[str]]:
    arquivos: dict[str, int] = {}
    pastas: set[str] = set()
    original = ftp.pwd() if hasattr(ftp, "pwd") else "/"
    ftp.cwd(raiz_abs)

    def percorrer(rel: str) -> None:
        for nome in ftp.nlst():
            if nome in {".", ".."} or "/" in nome:
                continue
            filho = f"{rel}/{nome}" if rel else nome
            try:
                ftp.cwd(nome)
            except ftplib.all_errors:
                arquivos[filho] = int(ftp.size(nome) or 0)
                continue
            pastas.add(filho)
            try:
                percorrer(filho)
            finally:
                ftp.cwd("..")

    try:
        percorrer("")
    finally:
        ftp.cwd(original)
    return arquivos, pastas
