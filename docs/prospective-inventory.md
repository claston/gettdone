# Inventário de campanha em PostgreSQL

O [adaptador](../scripts/prospective/inventory.py) lê **apenas metadados**, sob autorização para a janela e para os dois históricos de conversão. Se o escopo for menor, não rode essa consulta. Não há acesso a PDF, resposta do OCR, lançamentos, diagnósticos livres, resultados, nomes de arquivos ou identificadores de proprietários no cliente. O banco usa o proprietário internamente na junção. O adaptador não chama serviços AWS nem procura credenciais.

## Preparação do custodiante no Windows

Na raiz do checkout com a candidata, use o Python 3.12 do projeto. Se o venv estiver no checkout principal, ajuste `$py` para o caminho absoluto dele. A primeira verificação dispensa conexão, privilégios e chaves.

```powershell
$py = (Resolve-Path backend/venv/Scripts/python.exe).Path
& $py -X utf8 -m scripts.prospective.inventory
```

**Somente com autorização específica** crie uma pasta nova, local, em volume protegido, fora do Git, de serviços de sincronização, backups e transcrição. Use uma identidade de sistema separada dos agentes de desenvolvimento. O laboratório e seus artefatos são restritos mesmo com pseudônimos. O exemplo gera a chave da campanha uma única vez. Registre-a no cofre temporário autorizado do custodiante para retomar após reinício. Em retomada, recupere a mesma chave do cofre. Não a escreva em histórico, Git ou arquivos de evidência.

```powershell
$lab = Join-Path $env:LOCALAPPDATA ("prospective-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $lab -ErrorAction Stop | Out-Null
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
icacls $lab /inheritance:r /grant:r "*${sid}:(OI)(CI)F" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Falha ao isolar o diretório" }
$env:PROSPECTIVE_KEY = & $py -I -B -c "import secrets; print(secrets.token_hex(32))"
if ($LASTEXITCODE -ne 0) { throw "Chave indisponível" }
& $py -X utf8 -m scripts.prospective check --authorized-metadata --root $lab
if ($LASTEXITCODE -ne 0) { throw "Verifique a ACL e os recursos" }
```

A verificação do Windows exige dono atual, herança da pasta desabilitada e permissões só para o dono, propagadas a arquivos e subdiretórios. Em POSIX use modo 0700 e dono atual. Não use unidades mapeadas ou pastas redirecionadas. A checagem recusa links e junções no caminho e ancestrais com `.git`. Não garante proteção contra administrador, cópia externa ou outro processo do mesmo usuário.

## Coleta no dia 4

Inicie a campanha de metadados com prazo autorizado antes da coleta. O custodiante fornece no ambiente do processo `PROSPECTIVE_DSN` e `PROSPECTIVE_SCHEMA` por mecanismo aprovado. Use função de leitura de privilégio mínimo, servidor PostgreSQL e CA confiáveis para `sslmode=verify-full`, driver psycopg 3 do projeto e relógio sincronizado. Sem essas condições use a simulação. Nunca passe credenciais por parâmetro ou registre o ambiente.

Exemplo para a primeira janela de 4 de janeiro de 2027 a partir da meia-noite de Brasília, com fim exclusivo às 8h. Execute depois do fim e antes de decorridas 24 horas do início. Obedeça à autorização mesmo se o programa permitir prazo mais amplo.

```powershell
$inicio = '2027-01-04T00:00:00-03:00'
$fim = '2027-01-04T08:00:00-03:00'
$nome = 'lote0800.json'
& $py -X utf8 -m scripts.prospective.inventory --authorized --start $inicio --end $fim --output (Join-Path $lab $nome)
if ($LASTEXITCODE -ne 0) { throw "Lote interrompido. Não importe." }
& $py -X utf8 -m scripts.prospective update --authorized-metadata --root $lab --input $nome
if ($LASTEXITCODE -ne 0) { throw "Verifique a janela e a custódia antes de continuar" }
```

Verifique a contagem antes da importação. Com zero registros, pule o `update` e emita um checkpoint. Repita com **mesmo início**, fim crescente, nome novo e a mesma chave. A releitura da janela inteira inclui mudanças de elegibilidade, tentativas pendentes, edição e download tardios. O programa recusa sobrescrita. Um lote parcial deve permanecer isolado até descarte verificado. Não importe arquivos de uma execução interrompida. Interrompa o ciclo diante de alerta de carga, falta de rede, expiração, deleção, erro de identidade ou contagem incompatível. O inventário não implementa vigilância de vencimentos nem lê o prazo local da campanha.

A transação confere `READ ONLY`, limita cada instrução a 1,8 s, espera de trava a 180 ms, ociosidade a 5 s, paralelismo a zero e memória por operação a 4 MB. Recusa mais de seis conexões cliente ativas visíveis ou espera de trava. Sempre executa rollback no bloco de consulta. Uma janela acima de 1.500 linhas ou identidade ausente, ambígua ou inadequada interrompe o lote inteiro. Não descarte linhas para completar a medição. Trate a cobertura como incompleta.

## Semântica do lote

O JSON contém `key_id`, SHA-256 dos 32 bytes da chave, e `rows`, os registros. O identificador detecta chave trocada acidentalmente. Não autentica o autor. Emprega-se HMAC-SHA256 com separação por domínio para o identificador tipado do envio, resumo binário do arquivo e nome do leiaute. As entradas originais desses três campos existem só em memória. A chave é exclusiva da campanha. Igualdade de bytes não prova titularidade ou equivalência de duas renderizações.

| Dimensão | Fonte e limite |
| --- | --- |
| Evento e oportunidade | União de `anonymous_conversion_events.id` e `user_conversions.analysis_id`. Chaves e instantes são texto no histórico. Converta `created_at` a timestamptz. O UPSERT pode alterar esse instante. Esse registro não conta todo upload iniciado. |
| Unidade documental | Comparação exata de `file_sha256` em 64 hexadecimais minúsculos. Um provável extrato requer pelo menos uma classificação de extrato com confiança ≥ 0,70 e nenhuma concorrente nesse limiar entre fiscal, recibo bancário ou cartorial, cartão e relatório de pagamentos. A regra 074A/B exclui por **código principal** os cinco limites enumerados no SQL. Reavalie a janela inteira antes do corte. A classificação pode depender do motor. |
| Trabalho e execução | Mesma origem tipada, proprietário, conteúdo e chave derivada do SHA-256 de `job_id`, prefixos de 12 caracteres para cadastro e 24 para anônimo. A busca de trabalhos recua um dia antes da janela. `attempt_count` menos uma execução, truncado em zero, mede extras conhecidos. Sem vínculo, zero extras comprovados é limite inferior. |
| Disponibilidade | Só para vínculo Free válido, use o menor vencimento entre trabalho, lote e recibo de cadastro quando presente. Sem vínculo, outro produto, exclusão documental ou estado expirado, o prazo fica desconhecido. É um **limite superior**. Para qualquer futura leitura valide autorização, presença atual e menor prazo aplicável, inclusive manifesto e custódia. Uma chave S3 ou data de inventário não comprova vigência. |
| Modalidade e diagnóstico | `ocr_used` com provedor reconhecido separa Textract de Tesseract e Paddle. Texto nativo com OCR explicitamente inativo é indicação de percurso. Falta de informação mantém `unknown`. `quality_status`, `balance_consistency_failed` e códigos em `warning_types_json` indicam revisão, saldo, direção e parcialidade. Ausência do código não certifica a ocorrência. O primeiro subcódigo, ou código, indica sintoma. |
| Edição e download | `product_events` com proprietário tipado e `processing_id` da análise, ou chave de cadastro na ausência de ponte, na janela e após o evento. Edição e download são sinais independentes. Não comprovam revisão concluída, entrega, importação ou conteúdo do arquivo final. |
| Origem e reserva | O adaptador marca `population=unknown`, `cluster=null`. Antes do corte, o custodiante pode completar a classificação confirmada e o identificador opaco comum às representações equivalentes, cobrindo todos os reenvios. Preserve a origem das decisões no ambiente restrito. Não copie a impressão binária como se comprovasse equivalência. Sem equivalência certificada, o documento não integra B. Mantenha o mesmo enriquecimento nas atualizações. |
| Versão e prova | `api` e `worker` ficam nulos. Só associe release observada do mesmo trabalho e evidência independente de versão completa. `conversion_worker_result` emite até 12 caracteres. Data de implantação não determina a versão por requisição. Nunca atribua uma versão ao lote inteiro pela data. Somente sinais diagnósticos são registrados como evidência. |

O percurso de recuperação pode preservar PDF, artefato determinístico, intermediário e manifesto em objetos separados. O intermediário admite linhas, caixas, vínculos de palavras, tabelas e provedor conforme o material existente. Não há garantia de resposta Textract bruta, relações completas, representação nativa preservada, resultado canônico ou exportação final. Nenhum desses objetos é lido pelo adaptador. Há TTL máximo de um dia para a solicitação de recuperação no código e regra de ciclo de vida separada na infraestrutura. O descarte físico pode ocorrer depois do vencimento lógico. Uma futura verificação precisa de autorização própria.

**Fontes no repositório.** Compare [pipeline](../backend/app/application/conversion/document_conversion_pipeline.py), [histórico](../backend/app/application/conversion_history.py), [histórico anônimo](../backend/app/application/anonymous_conversion_history.py), [avisos](../backend/app/application/conversion_quality_history.py), [eventos](../backend/app/application/product_telemetry.py), [worker](../backend/app/workers/conversion_lambda.py), [evidência de origem](../backend/app/application/ai_recovery/shadow_dispatch.py) e [retenção](../infra/ai-recovery-shadow.yaml). Confira o [mapa financeiro](financial-contracts.md) antes de concluir qualquer equivalência.

Ao terminar, remova do ambiente da sessão as variáveis privadas e do cofre a chave ao término da custódia. Verifique separadamente o descarte de cada lote, cópia temporária, cartão avulso e relatório. O descarte do estado SQLite não comprova essas ações.
