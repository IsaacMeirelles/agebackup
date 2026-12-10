"""Testes da chave e da criptografia das credenciais FTP."""

from agebackup import crypto_ftp


def test_descriptografar_sem_chave_nao_gera_uma_nova(tmp_path, monkeypatch):
    monkeypatch.setattr(crypto_ftp, "_caminho_chave", lambda: tmp_path / "chave.key")

    assert crypto_ftp.descriptografar("valor-cifrado") == ""
    assert not (tmp_path / "chave.key").exists()


def test_criptografar_gera_chave(tmp_path, monkeypatch):
    monkeypatch.setattr(crypto_ftp, "_caminho_chave", lambda: tmp_path / "chave.key")

    cifrado = crypto_ftp.criptografar("senha")

    assert cifrado
    assert (tmp_path / "chave.key").exists()
    assert crypto_ftp.descriptografar(cifrado) == "senha"
