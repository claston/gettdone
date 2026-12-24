# Ciclo de vida das worktrees

Use uma worktree temporária por investigação quando precisar de isolamento.
Registre a branch e a finalidade. Proteja trabalhos em uso com `git worktree lock`
e libere o lock da sua própria sessão ao encerrar. Preserve PRs abertas, dados de
reprodução, experimentos e código local. Remova ao final apenas as suas worktrees
descartáveis comprovadamente vazias de trabalho relevante. Informe criação,
remoção, permanência e motivo. A manutenção de outras sessões exige autorização
específica. Confira atividades, servidores, dependências e sessões antes de aplicar.

## Rotina local

Use Python 3.12, Git e GitHub CLI autenticado. A partir da raiz do checkout
principal, com as referências atualizadas, execute no PowerShell.

```powershell
$py = 'backend\venv\Scripts\python.exe'
$tool = 'scripts/worktree_maintenance.py'
& $py $tool inventory
& $py $tool cleanup --dry-run
& $py $tool cleanup --apply --worktree estudo
```

Sem subcomando ou sem `--apply`, o inventário e a limpeza apenas consultam.
O filtro é o nome exato da pasta. Sem filtro, a aplicação tenta todas as
elegíveis, A antes de B. A saída JSON por linha é local e pode conter caminhos
privados. A estimativa soma bytes lógicos das candidatas e indica o pico previsto
para uma delas. Ocupação física varia com compressão, alocação e atividade externa.

| Classe | Decisão |
| --- | --- |
| A | Integrada, sem arquivos extras ou só com saídas reproduzíveis revisadas. |
| B | Integrada, com evidências técnicas revisadas. Arquivar e validar antes de remover. |
| C | Inconclusiva. Preservar, inclusive em falha de consulta ou leitura. |
| D | Protegida por checkout principal, execução, lock, PR aberta ou atividade detectada. |

A ferramenta só remove filhas diretas de `.worktrees` registradas no mesmo
repositório. Exige uma única PR da branch no GitHub de origem, integrada à
`main`, com o mesmo HEAD publicado, referência local de acompanhamento igual,
merge em `origin/main` e árvores idênticas. Assim aceita squash equivalente.
Divergências de base, branch remota já podada, detached HEAD, referências
privadas, trabalho exclusivo no reflog, índice alterado ou mascarado, hardlinks,
junctions e repositórios aninhados impedem a remoção. Uma regra de proteção pode
encerrar a análise antes da medição ou das demais consultas.

## Revisão de arquivos extras

Mesmo ignorados ficam preservados por padrão. Inspecione a procedência, a
retenção e a reprodutibilidade antes de ler ou autorizar cada arquivo.
Nunca autorize dados de clientes, segredos, originais, logs sensíveis ou formatos
desconhecidos. Não gere aprovações em massa. Na dúvida mantenha a worktree.
Para material técnico autorizado, obtenha o SHA-256 com
`(Get-FileHash -LiteralPath $arquivo -Algorithm SHA256).Hash.ToLowerInvariant()`.
Crie um JSON UTF-8 privado fora do repositório. Substitua os marcadores.

```json
{
  "estudo": {
    "head": "<commit completo>",
    "archive": {"tmp/ensaio.md": "<sha256>"},
    "discard": {"pro/tsconfig.tsbuildinfo": "<sha256>"}
  }
}
```

As duas listas são mapas, use `{}` para um mapa vazio. Cubra exatamente todos os
extras, usando `/`. Só autorize descarte de bytecode em `__pycache__` e metadados
incrementais TypeScript com origem comprovada. Ambientes virtuais e node_modules
ficam para revisão independente. O arquivo de revisão é uma decisão de confiança,
não um detector de dados pessoais.

```powershell
$review = '..\revisao.json'
& $py $tool cleanup --dry-run --review $review
& $py $tool archive --worktree estudo --review $review
# Use o caminho retornado pelo comando anterior.
$zip = '..\projeto-archives\worktrees\<identificador>\evidencias.zip'
& $py $tool verify --archive $zip
& $py $tool restore --archive $zip --destination ..\ensaio-restaurado
& $py $tool cleanup --apply --worktree estudo --review $review
```

O ZIP64, o manifesto e SHA256SUMS ficam juntos na pasta irmã
`<repositório>-archives/worktrees/<identificador>`. O identificador deriva da
origem, da versão e dos arquivos. Um pacote existente é revalidado e reutilizado.
Guarde o conjunto em local confiável. Os hashes detectam corrupção, sem autenticar
o autor ou criptografar dados. Restaure em diretório novo fora de checkouts,
com pasta mãe existente. Para recompor o código use a branch preservada.

## Limites e recuperação

- Revise semanalmente e ao encerrar campanhas. Não há agendamento nem limpeza na CI.
- O intervalo mínimo de 24 horas desde atividade observada ou integração é uma
  precaução. No Windows, o CIM expõe apenas executáveis e argumentos visíveis.
  Terminais ociosos e acessos indiretos podem passar despercebidos. Bloqueie
  worktrees em dúvida antes de executar. A verificação e a remoção não são atômicas.
- O lock exclusivo em `.git/worktree-maintenance.lock` serializa arquivamento e
  limpeza. Após interrupção comprove que o processo terminou antes de liberar um
  lock residual. Preserve pacotes incompletos para diagnóstico.
- A ferramenta revalida Git, PR, processos, hashes e inventário. Usa apenas
  `git worktree remove` normal. Arquivos não ignorados podem causar recusa do Git,
  mesmo após arquivamento. Inspecione a origem e o manifesto, sem forçar a remoção.
  Erros de execução retornam código diferente de zero. Consulte cada decisão
  mesmo em execução bem-sucedida.
