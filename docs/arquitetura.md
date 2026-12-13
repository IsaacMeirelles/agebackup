# Arquitetura do AgeBackup

Visão resumida para revisão no Git. A versão detalhada, com animação dos fluxos e vista estática, está em [`arquitetura.html`](arquitetura.html).

```mermaid
flowchart LR
  subgraph Entrada["Entrada"]
    Drive[("Google Drive<br/>Meu Drive + compartilhados")]
    Config[("agebackup.json")]
    Auth["ADC / Service Account"]
  end

  subgraph App["Aplicacao (GUI + CLI)"]
    Cliente["Cliente Drive"]
    Motor["Motor de backup"]
    Manifesto[("Manifesto")]
    Check["--check offline"]
  end

  subgraph Tier1["Tier-1 (espelho local)"]
    Destino[("Backup local")]
    Logs[("Logs e falhas")]
    Compact["Compactacao .tar.gz"]
  end

  subgraph Externo["Servico externo"]
    FTP[("FTP/FTPS")]
    Chave[(".agebackup-ftp.key")]
  end

  subgraph Tier2["Tier-2 (regra 3-2-1)"]
    Rotina["Rotina full/inc/dif"]
    Snaps[("Snapshots")]
    Estado[("estado da rotina")]
  end

  Config --> Motor
  Auth --> Cliente
  Drive -->|"files.list + supportsAllDrives"| Cliente
  Cliente -->|"metadados"| Motor
  Motor -->|"get_media / export / LRO"| Destino
  Motor <-->|"delta (mtime + tamanho) e renomeacoes"| Manifesto
  Motor -->|"retries esgotados (403 de cota repete)"| Logs
  Destino --> Compact
  Compact -->|"/YYYY/MM"| FTP
  Chave -->|"senha cifrada"| FTP
  Destino -->|"fonte"| Rotina
  Rotina -->|"hardlink destino a destino"| Snaps
  Rotina <-->|"ancora e run-id"| Estado
  Destino -->|"leitura"| Check

  classDef external fill:#e8f1fd,stroke:#1a73e8,color:#174ea6;
  classDef store fill:#f1f3f4,stroke:#9aa0a6,color:#3c4043;
  classDef success fill:#e8f5e9,stroke:#2e7d32,color:#2e7d32;
  classDef warn fill:#fff7e6,stroke:#f59e0b,color:#a16207;
  classDef fail fill:#fdecea,stroke:#c62828,color:#c62828;

  class Drive,FTP external;
  class Config,Manifesto,Destino,Logs,Snaps,Estado,Chave store;
  class Cliente,Check success;
  class Compact,Rotina warn;
  class Motor fail;
```

**Leitura das cores:** azul = serviço externo; cinza = armazenamento/estado; verde = leitura/verificação; amarelo = decisão com atenção (export LRO, hardlink, retenção); vermelho = ponto onde falhas são registradas.

**Detalhes que o resumo omite:**

- `atualizar.sh` encadeia backup → compactar → enviar com `flock`; a rotina (E1) é independente e não entra nesse encadeamento nem no PyInstaller.
- O `full` da rotina copia tudo da fonte; o `incremental` usa o último run como âncora; o `diferencial` usa o último `full`. Hardlinks são sempre destino → destino, nunca fonte → destino.
- Cada run grava uma árvore completa com id `AAAA-MM-DDTHHMMSS-full|inc|dif[-N]`, promovida de `.<id>.tmp` por `os.replace`. A retenção padrão é `4/14/8` (`0` = guardar todos).
- O estado fica na fonte em `.agebackup-rotina/estado-<nome>.json` e é reconstruído do disco se corromper. Nada é apagado durante a cópia: só a retenção remove snapshots.
- Credenciais FTP/FTPS e JSON da Service Account são cifradas; a chave `.agebackup-ftp.key` fica com modo `0600`.
- **Drives compartilhados:** com `include_shared_drives`, `files.list`, `files.get`, `export` e `download` (inclusive LRO) enviam `supportsAllDrives`; sem isso, o Drive responde 404 nesses itens.
- **Falhas:** 5xx, 429 e 403 de cota (`rateLimitExceeded` e afins) são temporárias e repetem com espera linear de 2 s × tentativa (padrão 3). 401/403 de acesso caem na categoria `permissao` do `falhas.log`; as mensagens de erro não expõem URL assinada.
- **Retenção:** a compactação nunca apaga o arquivo recém-criado nem o full mais recente (base dos incrementais); o envio preserva o arquivo recém-enviado e retém N no servidor. A rotação de logs só considera `.log` e `.log.gz`.
- **Configuração:** a migração de `config.json` é atômica (`.tmp` + `os.replace`) e grava `agebackup.json` com modo `0600`.
- **Reconstrução:** um Google Docs grande só vira `.md` quando a API nativa (Docs) falha ou está indisponível; o `.docx`/`.pptx`/`.xlsx` reconstruído é a via principal.
- **FTPS:** o canal é cifrado, mas o certificado do Storage Box não é validado (`FTP_TLS` com `CERT_NONE`) — decisão intencional para esse servidor.
