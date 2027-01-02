# Campanha prospectiva de recuperação

O piloto separa a fila de investigação do denominador de avaliação. Cada comando abre e fecha um processo local. A simulação não acessa o produto, a rede ou dados de clientes. Use Python 3.12 na raiz da candidata. Para PostgreSQL, consulte o [inventário e o isolamento](prospective-inventory.md). Para julgar uma recuperação, siga o [cartão causal e a paridade](prospective-causal.md).

## Ensaio imediato

Em PowerShell, na raiz do checkout com o piloto, aponte para o venv do projeto.

```powershell
$py = (Resolve-Path backend/venv/Scripts/python.exe).Path
& $py -X utf8 -m scripts.prospective check
& $py -X utf8 -m unittest discover -s scripts/prospective -t .
$ensaio = Join-Path $env:TEMP ("ensaio-" + [guid]::NewGuid().ToString("N"))
& .\scripts\prospective\checkpoint.ps1 -Python $py -Lab $ensaio
Get-ChildItem -LiteralPath $ensaio
```

O mesmo ensaio pode ser executado com `& $py -m scripts.prospective demo --root $ensaio` em destino novo. Abra `painel.html` localmente. Confira 121 conteúdos recebidos, 119 elegíveis, 102 aceites, cinco julgamentos, duas recuperações integrais, uma parcial e uma regressão. Os lançamentos e pareceres são inventados. O modelo de direção compara um par de sinais trocados. Nada aqui mede a correção do conversor.

## Operação assistida

**Antes de qualquer consulta**, o responsável confirma a janela, fontes, finalidade, identidades, prazo local, relógio, espaço, margem, escopo da saída, método de descarte e vigia de contingência. A autorização de metadados não permite abrir documentos, intermediários ou arquivos. Só o custodiante opera o laboratório. Exija uma conta de sistema exclusiva, volume protegido sem sincronização, diretório novo e fora do Git. Não compartilhe o laboratório com implementadores ou revisores de código. A criação e o teste da ACL e da chave estão no [guia do inventário](prospective-inventory.md). Não altere vigências de campanhas anteriores.

### 1. Início e leitura

Após preparar `$lab`, chave e ambiente pelo guia, defina o menor prazo autorizado. O exemplo usa um limite local ilustrativo. O programa recusa vigência superior a 24 horas. Use horários reais com fuso.

```powershell
$cli = @('-X','utf8','-m','scripts.prospective')
$modo = @('--authorized-metadata','--root',$lab)
$limite = '2027-01-04T18:00:00-03:00'
& $py @cli check @modo
if ($LASTEXITCODE) { throw 'Recursos ou isolamento insuficientes' }
& $py @cli start @modo --deadline $limite
if ($LASTEXITCODE) { throw 'Não inicie outra campanha na mesma pasta' }
```

Execute a consulta manual e o `update` do guia. Repita com o mesmo início, fim exclusivo crescente, chave estável e um nome novo. A leitura cumulativa permite observar revisões. Um lote vazio não é evidência de indisponibilidade nem deve substituir o anterior. Valide a população, os vínculos e as representações no espaço restrito. Antes de congelar, o custodiante pode completar o lote com atestados categóricos. Guarde a justificativa sob a mesma custódia. Para um corte enriquecido, mantenha os mesmos vínculos em cada releitura. O ciclo PowerShell automático usa somente o adaptador básico, sem enriquecimento humano.

```powershell
& $py @cli inventory @modo
& $py @cli checkpoint @modo
& $py @cli freeze @modo
if ($LASTEXITCODE) { throw 'Verifique a elegibilidade e o corte anterior' }
& $py @cli receipt @modo
& $py @cli pending @modo
& $py @cli cards @modo
```

`inventory` mostra o universo atualizado. `status` e o painel mostram a coorte congelada, inclusive denominador e versões originais. `deferred` conta envios novos ou modificados fora da fotografia. Confira ambas as visões a cada rodada. Para outra onda, abra outro laboratório em janela disjunta, verificando exposições entre ondas previamente. Não some janelas com possíveis repetições. Sem registro autorizado que permita verificar exposição anterior, deixe a equivalência indeterminada e abstenha-se de atribuir generalização cega.

### 2. Atendimento, teste e avaliação

`pending` ordena pendências. `cards` gera modelos para a mesma fila. Não transcreva a saída operacional em relatórios públicos. O custodiante resolve um alias de tentativa com `locate` apenas em caso selecionado e com prazo confirmado. O alias corresponde ao lote local e não é endereço de objeto. Confirme autorização, objeto e prazo real separadamente. Prazos inexistentes, revogados ou vencidos impedem localização. Um reenvio não prolonga a tentativa de referência.

```powershell
$fila = & $py @cli cards @modo | ConvertFrom-Json
$caso = $fila.PSObject.Properties.Name | Select-Object -First 1
if (!$caso) { throw 'Sem cartão disponível nesta fase' }
& $py @cli locate @modo --independent --case $caso
```

O avaliador preenche **só o objeto** `card` daquele caso, em arquivo JSON UTF-8 exclusivo do laboratório. Não inclua valores, textos, nomes, chaves de clientes nem explicações livres. Se faltar prova, marque `decision=inconclusive`, `level=E0`, campos de verificação nulos, estado de custódia e próximo passo. Um parecer é definitivo para esta rodada. Para avaliação posterior, fixe a revisão completa da candidata uma única vez após encerrar o desenvolvimento. Não exponha B em nenhuma fase anterior.

```powershell
$candidata = git rev-parse HEAD
& $py @cli lock @modo --candidate $candidata
if ($LASTEXITCODE) { throw 'Confira a revisão já fixada' }
& $py @cli cards @modo --independent
& $py @cli judge @modo --case $caso --input parecer.json
```

Use `--independent` em `judge` para B. Se houver exposição, registre `& $py @cli contaminate @modo --case $casoB` com o alias de B. O piloto invalida o grupo de equivalência e preserva o julgamento e os checkpoints anteriores. Resultados válidos devem sempre usar o último estado de invalidação. Não apresente um checkpoint antigo como prova atual. O parâmetro declara o papel, sem autenticar a pessoa. A segregação efetiva depende de identidade, ACL e liberação sob responsabilidade do custodiante. Não use o mesmo perfil de sistema para desenvolver e operar a reserva.

### 3. Checkpoints e retomada

Horários ilustrativos de Brasília, 08h, 10h, 12h, 14h, 16h e antes do encerramento. Se houver evidência em risco, confira antes do próximo checkpoint. O procedimento abaixo salva o histórico acumulado em `report-N`. Cada pasta é exclusiva. Se a emissão falhar após o commit, confira `receipt` e emita um novo checkpoint, sem repetir o julgamento.

```powershell
& $py @cli custody @modo
& $py @cli resume @modo
& $py @cli inventory @modo
& $py @cli pending @modo
& $py @cli checkpoint @modo
& $py @cli report @modo
```

Opcionalmente, para janela básica autorizada e sem enriquecimentos, execute **um** ciclo em primeiro plano no lugar da coleta manual e do checkpoint. A interface exige que o relógio já tenha passado pelo fim da janela. Não há tarefa instalada.

```powershell
& .\scripts\prospective\checkpoint.ps1 -Python $py -Lab $lab -AuthorizedMetadata -WindowStart '2027-01-04T00:00:00-03:00' -WindowEnd '2027-01-04T10:00:00-03:00'
```

Após queda, desligamento ou troca de operador, confirme autorização e relógio, restaure a mesma identidade e a mesma chave pelo cofre, confira ACL, processos, custódia e recibo. Reabra com `resume`. SQLite desfaz a transação incompleta ao reabrir. Não remova arquivos de journal ou force desbloqueio. Faça nova leitura cumulativa autorizada após falha de rede. Preserve o último checkpoint e rotule a lacuna de cobertura. Com pouca memória ou disco, interrompa entradas, libere recursos próprios e verifique o prazo. O mínimo operacional local é 128 MiB disponíveis e 64 MiB livres. Isso não dimensiona OCR ou ensaios do produto.

### 4. Encerramento e descarte

```powershell
& $py @cli close @modo
& $py @cli report @modo
& $py @cli receipt @modo
& $py @cli dispose @modo --confirm
if ($LASTEXITCODE) { throw 'Descarte pendente. Mantenha a área isolada e acione o custodiante.' }
& $py @cli custody @modo
```

O prazo vencido deixa apenas conferência de custódia e descarte. A operação lógica usa SQLite com `secure_delete`, troca o estado por recibo mínimo, não varre o disco e não toca originais. `other_entries` conta entradas adicionais imediatas da pasta. **A obrigação continua** até conferir todos os lotes, pareceres, painéis, temporários, cópias, cofre e artefatos fora da pasta. Faça descarte pelo procedimento aprovado para o volume, verifique ausência e registre hora, responsável e exceções. Um recibo SQLite não comprova eliminação física em SSD, memória, paginação ou backups. Em falha, mantenha o isolamento, comunique a pendência e verifique novamente. O tempo continua correndo com a máquina desligada. Sem vigia externa aprovada para a janela, não aceite custódia de documentos.

Só promova aprendizado conforme o guia causal, com revisão humana de sínteses, células pequenas e exemplos autorais. O painel real, o banco, a chave, o mapeamento e os cartões operacionais são restritos. Não os inclua em ZIP de demonstração.

## Protocolo científico e arquitetura

- **Unidade e corte.** Conte um documento por conteúdo opaco. Preserve todos os envios, execuções extras conhecidas, versões e revisões. O identificador não comprova equivalência entre duas renderizações. Em mistura de origens, a confirmação interna exclui o conteúdo. Entre os demais, a origem é externa apenas com confirmação unânime. A referência é o primeiro aceite elegível ou a primeira recusa terminal. Um envio ainda aberto sem êxito deixa o caso pendente. Desempate pelo alias. A janela inicial e o universo seguem a definição do inventário.
- **Atribuição prévia.** Uma semente aleatória nasce em `start`. SHA-256 da semente e do agrupamento, módulo 100, determina o sorteio. Até 24 inclusive, reserve B dentre grupos de recusas com equivalência demonstrada e sem conflito. As demais recusas ficam em A. Grupos mistos com falha e aceite seguem juntos para A. Nos demais aceites, C recebe todos os grupos com risco e sorteio abaixo de 10 nos restantes. Familiares não equivalentes continuam distintos. Sem classificação de equivalência, a reserva B fica vazia. Proíba recomeçar para melhorar a amostra. O selo registra política, semente, horário, elegibilidade, tentativas, referência, versões e grupos. É verificação de consistência, sem assinatura externa.
- **Prioridade.** Primeiro prazo positivo até duas horas, depois desconhecido para conferência, demais vigentes e vencidos. Dentro da faixa, quatro pontos por recusa financeira, três por sinal de direção, parcialidade ou saldo, dois por mudança de versão, resultado, família nova ou OCR ausente e um por revisão, edição, download ou impacto comercial documentado. Desempate pelo menor prazo e alias. O sinal de família nova exige confronto com catálogo anterior pelo custodiante. Mudança de versão é hipótese. Para regressão, exija comparação pareada com mesmo gabarito, percurso e cobertura.
- **Independência.** Custodiante define equivalências, gabarito, exposições e critérios antes de compartilhar A. A equipe de implementação só recebe sínteses permitidas de A. O avaliador conserva C separado. Selo da candidata precede abertura de B. Pontes, mudanças materiais e exposição invalidam crédito. O operador bloqueia também equivalências indiretas não detectáveis pelo lote. Registre o resultado cego agregado e revisado antes de aproveitar a família em desenvolvimento futuro. Não reteste o mesmo caso como independente. Sem permissão para vincular campanhas, declare a independência desconhecida.
- **Amostras pequenas.** Não force representação de família rara. Reporte contagens e cobertura, sem percentuais de família para menos de cinco unidades independentes. Não extrapole a taxa de erros de C, que é enriquecida por risco. Analise separadamente o sorteio de aceites sem risco e audite perdas de seguimento. Para comparar campanhas, pré-registre janela e composição, congele juiz, estratifique por família e rota e mostre ganhos e regressões pareados, inconclusivos e custos. O ganho líquido é a diferença entre recuperações integrais e regressões verificadas. O piso financeiro divide integrais comprovados pelo denominador, mantendo os demais desconhecidos.
- **Módulos.** `inventory` isola SQL, pseudônimos e autorização. `cohort` executa seleção, prioridade e indicadores. `campaign` serializa o estado em transações locais e registra decisões. `causal` valida cartões e compara ocorrências. `dashboard` só recebe agregados. A política é versionada, sem serviço ou migração. Uma atualização incompatível exige encerrar ou retomar com a versão anterior. O limite é uma campanha por pasta e uma gravação por vez. Laboratórios distintos não compartilham trava nem registro de exposições.
- **Evolução.** Primeiro valide a conexão e o menor prazo por objeto em campanha autorizada. Depois meça latência por etapa, perdas por indisponibilidade e custo humano. Prepare a integração com inventário por campo, evidência e confiança, preservando a fronteira anterior à seleção. Só após medir necessidade avalie agendamento de ciclo único pelo Agendador do Windows com conta segregada, sem sobreposição, prazo absoluto, aviso de falha e vigia independente. Não há automação de coleta privada, retenção, aprovação financeira ou publicação.
