# Worker Debian e CVE-2026-146838

**Exceção do worker renovada até 02/04/2027 às 00h UTC.** Na
[PR #730](https://github.com/claston/gettdone/pull/730), a CI verificou os
pacotes corrigidos de sid. O Trivy ainda reportou a CVE nos dois pacotes
do runtime. A matriz abaixo registra o bloqueio anterior à autorização.

Na [#797](https://github.com/claston/gettdone/actions/runs/53212400445/job/164785763397)
o Trivy ainda registrou os dois HIGH, aceitos durante a vigência. Na
[#798](https://github.com/claston/gettdone/actions/runs/53230478964/job/164843802105)
ambos bloquearam após a virada UTC. O [changelog de sid](https://tracker.debian.org/news/1838959/accepted-glibc-243-10-source-into-unstable/)
confirma a correção em 2.43-10. O aviso de trixie continua sem revisão corrigida
na data da investigação. O detector por distribuição está descrito abaixo.

Em 02/01/2027, o proprietário autorizou na EXP-066L a renovação exclusiva
das duas entradas após reconferência da exposição. Na [imagem da #801](https://github.com/claston/gettdone/actions/runs/53239109684/job/164872527633),
o locale era C, com Python em UTF-8. O inventário não incluía locales,
locales-all ou yi_US. A aplicação empacotada e a configuração do worker
não selecionam esse locale nem usam as conversões vulneráveis com
MB_CUR_MAX. Abrir os conversores para conferir as bibliotecas não ativa
esse caminho. A API fica fora desta autorização. A equipe responsável
pelo worker deve reavaliar qualquer mudança de exposição e encerrar a
exceção quando houver correção reconhecida pelo scanner ou no vencimento.

## Antecipar vencimentos

Na raiz, rode `python -I scripts/worker_exception_deadlines.py --days 7` com o
venv do projeto. O preflight dos caminhos do worker e a CI da candidata
avisam antes da suíte. O [monitor independente](../.github/workflows/worker-exception-deadlines.yml)
roda diariamente às 10h17 UTC na branch padrão ou por disparo manual. A variável
do repositório `WORKER_EXCEPTION_WARNING_DAYS` define a antecedência na CI
(inteiro positivo, padrão 7). Só o monitor usa `--alert`, com saída 1 se
houver prazo na janela inclusiva até o dia do vencimento. Acompanhe as
falhas pelo GitHub Actions. A entrega de notificações depende da conta.

O calendário inclui todas as regras na janela, mesmo fora do inventário.
Uma regra antiga sai do aviso no dia seguinte ao vencimento. Um calendário
vazio nada diz sobre a segurança da imagem. Confira os achados brutos,
o SBOM e a decisão do último build. Se a entrega depender de uma exceção,
encaminhe ao responsável pela segurança antes do vencimento e valide a
correção numa nova imagem. O aviso não altera decisões, datas ou relatórios.
O artefato `initialization.json` registra importação do handler em processo
novo, pico de RSS até a medição, fuso e CAs do contêiner no runner Linux.
O tempo exclui a criação do contêiner e a primeira invocação na AWS.

## Limites da exceção aprovada em 18/12/2026 e renovada em 02/01/2027

Até o início de 02/04/2027 UTC (01/04 às 21h em Brasília),
somente achados HIGH de CVE-2026-146838 em `libc6` ou
`libc-gconv-modules-extra` na revisão exata `2.43-10` podem ser aceitos.
O verificador também impõe a data limite. Não há renovação automática.
Os relatórios brutos permanecem nos artefatos. As decisões registram cada
item aceito, motivo, referências e expiração, mesmo se outro achado bloquear.

- O build verifica as assinaturas Debian, os hashes do APT e os três
  SHA-256 abaixo antes de instalar os pacotes. A imagem verifica os arquivos
  contra os manifestos, incluindo libc, loader, resolver e módulos gconv.
- A decisão exige `glibc-runtime.json` da própria imagem, glibc 2.43,
  inventário e mapeamentos conferidos, NSS, locale C, Python UTF-8 e
  carregamento de CP1255 e CP1258. Evidência ausente ou divergente bloqueia
  a exceção. Não se presume que o código vulnerável seja inalcançável.
- O Trivy deve identificar o aviso Debian como `affected` sem versão
  corrigida e inventariar os dois pacotes amd64 da fonte glibc na revisão
  aprovada. O ECR Basic exige scan completo, sem versão corrigida indicada
  e digest correspondente à imagem construída e verificada na execução.
  O caminho da candidata histórica não fornece essa prova.
- A versão `2.43-7`, qualquer CRITICAL e demais HIGH continuam bloqueados.
  Ao surgir correção reconhecida pelo scanner, remover as duas entradas e
  a lógica específica da exceção, preservando as verificações da imagem.
  Para revogar imediatamente, remover as duas entradas e repetir a CI.
  A expiração bloqueia novas aprovações desses achados sem alterar imagens
  já implantadas.

## Evidências de 18/12/2026

A [GNU](https://sourceware.org/git/?p=glibc.git;a=blob_plain;f=advisories/GLIBC-SA-2026-0036;hb=HEAD)
descreve um limite de saída subestimado nas conversões de caracteres.
Em `yi_US` com CP1255, reservar espaço com base em `MB_CUR_MAX=1` pode
causar escrita além do buffer em `wcrtomb` ou `wcsrtombs`. CP1258 também
é afetado, sem locale padrão correspondente. A [NVD](https://nvd.nist.gov/vuln/detail/CVE-2026-146838)
registra HIGH, 7,4. Um achado por pacote não demonstra uso de `yi_US` pelo worker
nem exploração em produção.

O [Debian Security Tracker](https://security-tracker.debian.org/tracker/CVE-2026-146838)
indica `glibc 2.43-10` como a primeira revisão corrigida em unstable.
O changelog autenticado dessa revisão cita o bug Debian 1157142 e a
[correção GNU para 2.43](https://sourceware.org/git/?p=glibc.git;a=commit;h=8918113131ae0403606d5c2933d22dd950dd59c0).
Trixie e trixie-security ainda constam como vulneráveis, inclusive
`2.41-12+deb13u6`, com indicação `no-dsa` para trixie.

| Execução do worker | Inventário SO / Python | Base Trivy baixada | HIGH / CRITICAL | Decisão |
| --- | --- | --- | --- | --- |
| [#728](https://github.com/claston/gettdone/actions/runs/50305853290/job/155174744486) | 22 / 23 | 148,94 MiB | 0 / 0 | Passou |
| [main após #728](https://github.com/claston/gettdone/actions/runs/50331274863/job/155264547332) | 22 / 23 | 148,96 MiB | 2 / 0 | Bloqueou |
| [#729](https://github.com/claston/gettdone/actions/runs/50333281234/job/155272312177) | 22 / 23 | 148,96 MiB | 2 / 0 | Bloqueou |

Comparei os IDs e versões dos pacotes, `python-packages.json`, o runtime 2.43
e os relatórios dos três builds. Todos tinham os mesmos dois pacotes glibc
`2.43-7` no runtime. O Trivy 0.76.1 detectou Debian 13.7 em todos.
A diferença observada no download de `mirror.gcr.io/aquasec/trivy-db:2`
e o aparecimento de um único aviso em dois pacotes indicam mudança na
detecção de uma vulnerabilidade preexistente. Os logs não identificam
a alteração exata da base. O diff da #729 não modifica os insumos de
empacotamento nem a política. A reprodução local com o relatório da main
devolveu código 1, duas ocorrências HIGH e nenhuma exceção aceita.

## Origem e integridade

O [snapshot sid amd64](https://snapshot.debian.org/archive/debian/20261217T083433Z/dists/sid/)
mantém a versão exata de zlib. No WSL, `gpgv` validou as duas assinaturas de
`InRelease` com as [chaves de arquivo Debian 12 e 13](https://ftp-master.debian.org/keys.html).
Conferi o índice contra o documento assinado e os pacotes contra o índice.

| Arquivo | SHA-256 |
| --- | --- |
| main/binary-amd64/Packages.xz | `0a3feeedfa2a2fd135f2c371cecefb33df74c516f583f61490bf7db4761a9f3e` |
| libc6_2.43-10_amd64.deb | `3e6250d646dd0d2636b2fc75f9a9ebf79efdefef23df459b6ec04b14fa3d10ab` |
| libc-bin_2.43-10_amd64.deb | `40001ac9871d54340bc8f12116e65456056d6d431ecbf24b3c87699bf6bad0ea` |
| libc-gconv-modules-extra_2.43-10_amd64.deb | `03f11981bb91cfc638f4612a163e810a88d2caf5a310bf6c29b413e4499fe0e5` |

Extraí os pacotes sem instalá-los no host. Todos os arquivos nos manifestos
`md5sums` conferiram. A autenticação vem das assinaturas e dos SHA-256.
O loader do pacote executou a libc Debian 2.43-10 e o `iconv` converteu a
entrada sintética `ABC123` para CP1255 e CP1258. Conferi separadamente os
pacotes oficiais `locales` e `locales-all` da mesma revisão, fora da imagem.
Os mapas CP1255 e CP1258 declaram máximos de 3 e 2 bytes, respectivamente.
`locale` confirmou CP1255 em `yi_US` e UTF-8 em `pt_BR.utf8` e `C.utf8`.
A abertura dos conversores no worker verifica o carregamento dos módulos.
A evidência da correção nos mapas vem dos dados Debian.

`libc6` exige `libgcc-s1` já presente e gconv da mesma revisão. `libc-bin`
exige libc6 acima de 2.43 e abaixo de 2.44 e fica no estágio de construção.
Ambos os Dockerfiles conservam `signed-by`, a verificação de hashes pelo APT
e a dispensa de validade temporal somente para o snapshot histórico.
O repositório trixie-security continua sujeito à validade normal. Validei as
assinaturas do índice de segurança e seu SHA-256. Ele ainda oferece os pins
de zstd, OpenSSL e do provedor, além de glibc 2.41-12+deb13u6.
A revisão 2.43-10 preserva a série escolhida na [#610](https://github.com/claston/gettdone/pull/610)
para CVE-2026-19499 e CVE-2026-5435. Voltar à glibc do trixie perderia
a correção de CVE-2026-146838.
A CI e o fluxo de publicação usam `Dockerfile.lambda` e `requirements-worker.txt`.
A definição histórica `Dockerfile.lambda.debian` mantém o manifesto próprio
e os mesmos pacotes nativos. Os contextos restritos não mudaram.

## Comparação com a main 2bd9ec7

As bases permanecem fixadas em ambas as definições.

- `python:3.12-slim-trixie@sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704`
- `gcr.io/distroless/cc-debian13:nonroot@sha256:3ee00291cf386ec52a552e6a858d555debd74776eb4bfa53fa3df2cd6677515e`

| Item | Antes | Depois |
| --- | --- | --- |
| Snapshot sid | 20261026T022331Z | 20261217T083433Z |
| libc6, libc-bin, libc-gconv-modules-extra | 2.43-7 | 2.43-10 |
| zlib1g | 1:1.3.dfsg+really1.3.2-4 | Igual |
| libzstd1 | 1.5.7+dfsg-1+deb13u1 | Igual |
| libssl3t64 e openssl-provider-legacy | 3.5.10-1~deb13u1 | Igual |
| glibc carregada | 2.43 | 2.43, libc e loader nos caminhos conferidos |
| SO e inventário | Debian 13.7, 22 pacotes | Debian 13.7, 22 pacotes, somente libc6 e gconv mudaram |
| Python | 23 distribuições | Mesmas 23 versões |
| Usuário final e arquitetura | 65532:65532, amd64 | Iguais |
| Integridade e NSS | Passaram | Passaram, inclusive carregamento de CP1255 e CP1258 |
| Lambda, conversões, PDFium, PostgreSQL e Textract | Passaram | Passaram |
| Trivy HIGH / CRITICAL | 2 / 0, bloqueado | 2 / 0, bloqueado, mesma CVE, zero exceções |
| Tamanho informado pelo Docker | 71.442.197 bytes | 71.446.822 bytes (+4.625) |

### Validação da [revisão be976a8](https://github.com/claston/gettdone/commit/be976a859705ec391bcbf77a3de4527a5a1306f1)

No [primeiro build](https://github.com/claston/gettdone/actions/runs/50347157103/job/155318957285),
a nova verificação tentou selecionar `C.UTF-8`. Os arquivos de `C.utf8`
pertencem a `libc-bin`, ausente no runtime. Corrigi essa suposição.
A imagem usa locale `C` e o verificador exige UTF-8 para texto e nomes de
arquivos no Python, sem instalar binários adicionais.

No Windows, 283 testes focados e 594 testes da seleção ampliada em 21
módulos passaram. Os Dockerfiles e o verificador não tiveram correspondência
automática. A seleção incluiu explicitamente contratos do worker, OCR,
precisão, exportação, recuperação e revisão. A suíte completa sequencial e
a [suíte Linux com as dependências do worker](https://github.com/claston/gettdone/actions/runs/50349191633/job/155321671442)
registraram 6.308 sucessos, 247 skips e 2 falhas esperadas cada.
Localmente, 243 skips exigiam PostgreSQL isolado, três o build do PRO e um
Tesseract. Os dois casos conhecidos envolvem datas ISO e inferência de débito.
Ruff e os lints de texto e navegação passaram. Os comparadores locais em
`ddaeb21` não registraram erros em 90 casos de PDF e 170 de revisão.
A árvore de `backend/app` permaneceu em `9bb1f11c5eae85068ce992d39a2834e55698c88d`.

Na [CI do worker](https://github.com/claston/gettdone/actions/runs/50349191633/job/155327428954),
o build baixou as três revisões exatas. O teste negativo de zlib rejeitou
1.3.1 e o de recuperação passou em 1.3.2. OpenSSL 3.5.10, TLS e importações
nativas passaram. O canário com `awslambdaric` validou CSV, XLSX, OFX, PDF,
PDFium, psycopg, PostgreSQL e XML fiscal. O contrato de entrada continua
`app.workers.conversion_lambda.lambda_handler`. Os checks de Textract
validaram PNG, conversão e falha sem fallback local.

O SBOM CycloneDX contém 45 bibliotecas e o sistema operacional. A comparação
dos identificadores de pacote com a main mostra apenas as duas trocas de revisão.
O relatório bruto, com base baixada no job, registra `affected` sem versão
corrigida em ambos os pacotes, sem outros HIGH ou CRITICAL. A reprodução
local da decisão retornou 1. Não houve execução de Docker no host Windows.

| Evidência da execução 50349191633 | SHA-256 |
| --- | --- |
| ID local da imagem no runner | `043a15bf35cd18329b7443a4102c8b4beb322cf28e6f24d5a4cddfc403bb3842` |
| sbom.cdx.json | `76fe2782c2fecb33498810d5c026826433c15697b57804efa461c83ab7085424` |
| vulnerabilities.json | `c124d9d3bbb9083f44ed632af70fb760c6a0d6f88ff87f81c39d59236d71603f` |
| python-packages.json, igual à main | `c34fa433014f432156d769418a4848bd859441658a15d04168a0ac6729d9c4df` |

Passaram [lint e testes no push](https://github.com/claston/gettdone/actions/runs/50349179551),
[lint e testes na PR](https://github.com/claston/gettdone/actions/runs/50349191605),
[CodeQL](https://github.com/claston/gettdone/actions/runs/50349191950) e
[imagem da API](https://github.com/claston/gettdone/actions/runs/50349191635).
Os checks obrigatórios de proteção são `lint-and-tests` e `analyze (python)`.
A aprovação deles não substitui `validate-image`, exigido para a release.

## Interpretação da política

O [detector Debian do Trivy 0.76.1](https://github.com/aquasecurity/trivy/blob/v0.76.1/pkg/detector/ospkg/debian/debian.go)
consulta a versão principal da distribuição (13) e o pacote fonte (`glibc`).
Quando `FixedVersion` está vazio, inclui o aviso sem comparar a revisão
instalada. O registro de correção em sid, por si só, não libera o scan.
Trocar apenas para outra revisão de sid teria a mesma limitação.
A política do repositório recebe o relatório bruto de SO e bibliotecas,
inclusive achados sem correção. A saída 0 do comando que grava o JSON
não implica aprovação de `check_worker_vulnerabilities.py`.

Para reproduzir, baixar o artefato `worker-debian-image-*` da execução
e, na raiz do checkout com o venv ativo, apontar `artifacts` para seu conteúdo.

```sh
python scripts/check_worker_vulnerabilities.py --scanner trivy \
  --report artifacts/vulnerabilities.json --runtime-evidence artifacts/zlib-after.json \
  --openssl-evidence artifacts/openssl-runtime.json --glibc-evidence artifacts/glibc-runtime.json \
  --output tmp/decision.json
```

Comparar `Results[].Packages` e `Results[].Vulnerabilities` com
`sbom.cdx.json`, `glibc-runtime.json`, `python-packages.json`,
`image-inspect.json`, `runtime.json` e `textract-runtime.json`.
O artefato expira em sete dias. O canário usa o cliente real da Lambda
contra uma Runtime API local com entradas sintéticas e PostgreSQL descartável.
A arquitetura usa Textract com simulação isolada de sucesso e falha.
Tesseract local e fallback de OCR local ficam excluídos conforme o contrato.
Nenhum teste na AWS ou publicação de imagem faz parte da validação.

## Integração e REL-03.3

Manter o bloqueio enquanto houver achados fora da autorização. Repetir a CI com a base
atualizada quando houver alteração no aviso de trixie ou na detecção do
Trivy. Conferir a cobertura e exigir a aprovação efetiva da etapa de segurança.
Mudança de distribuição ou política exige decisão separada. Para desfazer
o código, reverter a alteração em PR e manter a publicação bloqueada.
A revisão 2.43-7 não é um destino seguro de rollback.

Após uma integração futura, confirmar a CI de push na nova main para o
mesmo SHA, inclusive `candidate-tests` e `validate-image`. Em atividade
própria, atualizar a [#729](https://github.com/claston/gettdone/pull/729)
com a main aprovada e verificar os vínculos das aprovações financeiras
com o commit de referência e a árvore candidata de `backend/app`.
Rodar novamente os comparadores de PDF e revisão, contratos OFX, testes
da PR, CodeQL e imagens. Investigar qualquer diferença e exigir revisão
explícita antes de registrar novas aprovações.
