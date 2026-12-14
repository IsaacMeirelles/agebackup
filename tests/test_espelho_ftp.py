"""Testes do espelho FTP/FTPS (servidor falso, sem rede)."""

import ftplib
import posixpath

import pytest

from agebackup import espelho_ftp
from agebackup.ftp import CredenciaisFtp


class _Servidor:
    """FTP falso em memória: árvore de pastas/arquivos e FEAT opcional."""

    def __init__(
        self,
        arquivos: dict[str, bytes] | None = None,
        pastas: set[str] | None = None,
        mlst: bool = True,
    ):
        self.arquivos = dict(arquivos or {})
        self.pastas = {"/"}
        for nome in list(self.arquivos) + list(pastas or []):
            pai = posixpath.dirname(nome.rstrip("/")) or "/"
            while pai and pai != "/":
                self.pastas.add(pai)
                pai = posixpath.dirname(pai) or "/"
        self.pastas |= set(pastas or [])
        self.mlst = mlst
        self.atual = "/"
        self.comandos: list[str] = []
        self.conexoes = 0

    def _abs(self, nome: str) -> str:
        return (
            posixpath.normpath(nome)
            if nome.startswith("/")
            else posixpath.normpath(posixpath.join(self.atual, nome))
        )

    def feat(self):
        self.comandos.append("FEAT")
        return (
            "211-Features:\n MLST Type;Size;\n211 End"
            if self.mlst
            else "211 Features:\n211 End"
        )

    def mlsd(self, caminho: str = ""):
        self.comandos.append(f"MLSD {caminho}")
        alvo = self._abs(caminho) if caminho else self.atual
        if alvo not in self.pastas:
            raise ftplib.error_perm("550 pasta ausente")
        itens = []
        for nome, conteudo in self.arquivos.items():
            if posixpath.dirname(nome) == alvo:
                itens.append(
                    (
                        posixpath.basename(nome),
                        {"type": "file", "size": str(len(conteudo))},
                    )
                )
        for pasta in self.pastas:
            if pasta != alvo and posixpath.dirname(pasta) == alvo:
                itens.append((posixpath.basename(pasta), {"type": "dir"}))
        return iter(itens)

    def nlst(self, caminho: str = ""):
        self.comandos.append(f"NLST {caminho}")
        alvo = self._abs(caminho) if caminho else self.atual
        if alvo not in self.pastas:
            raise ftplib.error_perm("550 pasta ausente")
        return [
            posixpath.basename(nome)
            for nome in list(self.arquivos) + list(self.pastas)
            if nome != alvo and posixpath.dirname(nome) == alvo
        ]

    def cwd(self, caminho: str):
        self.comandos.append(f"CWD {caminho}")
        alvo = (
            self.atual
            if caminho == "."
            else (
                posixpath.dirname(self.atual) if caminho == ".." else self._abs(caminho)
            )
        )
        if alvo not in self.pastas:
            raise ftplib.error_perm("550 pasta ausente")
        self.atual = alvo

    def pwd(self):
        return self.atual

    def size(self, nome: str):
        self.comandos.append(f"SIZE {nome}")
        alvo = self._abs(nome)
        if alvo not in self.arquivos:
            raise ftplib.error_perm("550 arquivo ausente")
        return len(self.arquivos[alvo])

    def mkd(self, nome: str):
        self.comandos.append(f"MKD {nome}")
        alvo = self._abs(nome)
        if alvo in self.pastas:
            raise ftplib.error_perm("550 pasta existe")
        self.pastas.add(alvo)
        return alvo

    def delete(self, nome: str):
        self.comandos.append(f"DELE {nome}")
        alvo = self._abs(nome)
        if alvo not in self.arquivos:
            raise ftplib.error_perm("550 arquivo ausente")
        del self.arquivos[alvo]

    def rmd(self, nome: str):
        self.comandos.append(f"RMD {nome}")
        alvo = self._abs(nome)
        if alvo not in self.pastas or alvo == "/":
            raise ftplib.error_perm("550 pasta ausente")
        if any(posixpath.dirname(item) == alvo for item in self.arquivos) or any(
            posixpath.dirname(item) == alvo for item in self.pastas
        ):
            raise ftplib.error_perm("550 pasta nao vazia")
        self.pastas.remove(alvo)

    def rename(self, origem: str, destino: str):
        self.comandos.append(f"RNFR {origem}")
        self.comandos.append(f"RNTO {destino}")
        orig = self._abs(origem)
        dst = self._abs(destino)
        if orig not in self.arquivos:
            raise ftplib.error_perm("550 arquivo ausente")
        self.arquivos[dst] = self.arquivos.pop(orig)

    def storbinary(self, comando: str, fonte, blocksize: int = 8192):
        self.comandos.append(comando)
        nome = comando.split(" ", 1)[1]
        partes = []
        while dados := fonte.read(blocksize):
            partes.append(dados)
        conteudo = b"".join(partes)
        alvo = self._abs(nome)
        pai = posixpath.dirname(alvo)
        if pai not in self.pastas:
            raise ftplib.error_perm("550 pasta ausente")
        self.arquivos[alvo] = conteudo

    def quit(self):
        self.comandos.append("QUIT")

    def close(self):
        self.comandos.append("CLOSE")


def _conectar(servidor, monkeypatch):
    def fabrica(*args, **kwargs):
        servidor.conexoes += 1
        return servidor

    monkeypatch.setattr(espelho_ftp, "conectar", fabrica)
    return servidor


def _credenciais():
    return CredenciaisFtp(host="x", usuario="u", senha="p")


class TestValidarCaminho:
    def test_caminho_normaliza_barras_e_espacos(self):
        assert espelho_ftp.validar_caminho(" homolog/espelho/ ") == "homolog/espelho"
        assert espelho_ftp.validar_caminho("a//b") == "a/b"

    @pytest.mark.parametrize("invalido", ["", "/", "/abs", "a/../b", ".", "a/./b"])
    def test_caminho_invalido_e_recusado(self, invalido):
        with pytest.raises(ValueError):
            espelho_ftp.validar_caminho(invalido)


class TestListagem:
    def test_lista_com_mlsd(self, monkeypatch):
        servidor = _Servidor({"/r/sub/a.txt": b"a", "/r/b.txt": b"bb"}, mlst=True)
        sessao = espelho_ftp._Sessao(_credenciais())
        monkeypatch.setattr(espelho_ftp, "conectar", lambda *a, **k: servidor)

        arquivos, pastas = espelho_ftp.listar_remoto(sessao.conectar(), "/r")

        assert arquivos == {"sub/a.txt": 1, "b.txt": 2}
        assert pastas == {"sub"}
        assert servidor.atual == "/"

    def test_lista_sem_mlsd_usa_cwd_e_nlst(self, monkeypatch):
        servidor = _Servidor({"/r/sub/a.txt": b"a", "/r/b.txt": b"bb"}, mlst=False)
        sessao = espelho_ftp._Sessao(_credenciais())
        monkeypatch.setattr(espelho_ftp, "conectar", lambda *a, **k: servidor)

        arquivos, pastas = espelho_ftp.listar_remoto(sessao.conectar(), "/r")

        assert arquivos == {"sub/a.txt": 1, "b.txt": 2}
        assert pastas == {"sub"}
        assert any(comando.startswith("NLST") for comando in servidor.comandos)

    def test_lista_sem_mlsd_com_varias_entradas(self, monkeypatch):
        servidor = _Servidor(
            {
                "/r/primeiro.txt": b"a",
                "/r/sub/um.txt": b"bb",
                "/r/sub/dois.txt": b"ccc",
                "/r/ultimo.txt": b"dddd",
            },
            mlst=False,
        )
        sessao = espelho_ftp._Sessao(_credenciais())
        monkeypatch.setattr(espelho_ftp, "conectar", lambda *a, **k: servidor)

        arquivos, pastas = espelho_ftp.listar_remoto(sessao.conectar(), "/r")

        assert arquivos == {
            "primeiro.txt": 1,
            "sub/um.txt": 2,
            "sub/dois.txt": 3,
            "ultimo.txt": 4,
        }
        assert pastas == {"sub"}

    def test_raiz_inexistente_devolve_vazio(self, monkeypatch):
        servidor = _Servidor(mlst=True)
        sessao = espelho_ftp._Sessao(_credenciais())
        monkeypatch.setattr(espelho_ftp, "conectar", lambda *a, **k: servidor)

        assert espelho_ftp.listar_remoto(sessao.conectar(), "/nao-existe") == (
            {},
            set(),
        )


class TestSessao:
    def test_sessao_reconecta_e_repete(self, monkeypatch):
        monkeypatch.setattr(espelho_ftp, "RETRY_DELAY", 0)
        servidor = _Servidor()
        tentativas = []

        def acao(conexao):
            assert conexao is servidor
            tentativas.append(1)
            if len(tentativas) < 3:
                raise ftplib.error_temp("temporario")
            return "ok"

        sessao = espelho_ftp._Sessao(_credenciais())
        conexoes = []

        def fabrica():
            conexoes.append(1)
            return servidor

        monkeypatch.setattr(sessao, "conectar", fabrica)

        assert sessao.executar(acao) == "ok"
        assert len(tentativas) == 3
        assert len(conexoes) == 3

    def test_sessao_desiste_apos_tres_falhas(self, monkeypatch):
        monkeypatch.setattr(espelho_ftp, "RETRY_DELAY", 0)
        sessao = espelho_ftp._Sessao(_credenciais())
        conexoes = []

        def fabrica():
            conexoes.append(1)
            return _Servidor()

        monkeypatch.setattr(sessao, "conectar", fabrica)

        def acao(conexao):
            raise ftplib.error_temp("temporario")

        with pytest.raises(ftplib.error_temp):
            sessao.executar(acao)
        assert len(conexoes) == 3
