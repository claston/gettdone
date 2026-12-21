# EXP-046D · Geração de extratos e redução de falhas

A [especificação](rel-04-4-1-4-especificacao.md) define o aceite. O [gerador](../backend/tests/financial_scenarios.py) conhece apenas o contrato da planilha. Os [testes](../backend/tests/test_contextual_classification.py) conhecem os pontos de entrada da aplicação. As [reduções](../backend/tests/fixtures/contextual_minima.json) independem da sequência pseudoaleatória.

## Modelo e oráculo

1. Um `Statement` imutável contém abertura opcional, ocorrências datadas com centavos inteiros assinados e observações impressas em intervalos entre ocorrências. A verdade existe antes da escrita. A conta e a moeda são omitidas nestes leiautes. Escopos de conta são exercícios de OFX e de mutação separados.
2. O líquido é a soma dos lançamentos. Só há fechamento global calculado se a abertura for conhecida. O modelo conserva a repetição e a referência textual, inclusive zeros iniciais. A posição de cada ocorrência deriva da intercalação e da ordem física, inclusive na apresentação descendente.
3. A representação usa CSV UTF-8 com separador `;` ou uma planilha XLSX com referências textuais. Há valor assinado, saldo em coluna adicional e débito/crédito separados. Neste último leiaute usa-se o leitor operacional real e em seguida `run_parsed_document`. O upload público não aceita genericamente esse leiaute. A coluna adicional testa independência do valor, sem prometer que a planilha valida todas as posições.
4. `check` compara prévia e relatório com o modelo por sequência, data, valor, documento e histórico original. Verifica unicidade de identificadores na versão, multiplicidade, créditos, débitos, líquido e limites. Não usa a normalização, seleção ou conciliação da aplicação para formar o esperado. Os PDFs de colunas concorrentes têm controles dirigidos separados.
5. O caso válido precisa conservar a lista inteira. No ambíguo, tipo e fechamento sem documento admitem leituras incompatíveis. No contraditório, a posição diverge em um centavo. Estes dois estratos exigem conflito localizado. Se a escrita destruir uma pista do modelo, investigar a materialização e classificar a observabilidade antes de imputar erro ao conversor.

## Amostra e redução

Não havia Hypothesis ou redutor equivalente no ambiente do projeto. Os geradores de arquivos e casos parametrizados existentes ajudam nos formatos e nos controles de regressão. Usamos `random.Random` local e openpyxl já disponível. A semente determina os dados, sem expectativa de bytes ZIP idênticos para XLSX.

Cada volta percorre 20 estratos. Duas voltas exercitam os dois formatos. Em 640 casos há 32 exemplos por estrato e 320 de cada formato. Variam ano, mês, lacuna, sinais, zero, diferença de um centavo, compensações, repetições, textos multilinha, capitalização, acentos, pontuação e documentos ausentes, repetidos, com zeros ou aparência de data. É uma amostra dirigida. A taxa de falhas não estima prevalência em clientes.

| Grupo de falha em E | Estratos com redução | O que diferencia as leituras |
|---|---|---|
| Competência | month, named_start | Mês escrito no reinício ou no primeiro limite |
| Terminal | terminal, empty_period, descending | Sem sucessor, par sem atividade e ordem inversa |
| Referência | collision, reference | Movimento qualificado com e sem posição posterior |
| Mesmo dia | same_day | TED comum antes da reabertura no mesmo dia |
| Agregados | total, subtotal | Parcela posterior a subtotal e soma sem abertura |
| Diário | daily | Posição seguida de reabertura consistente |
| Natureza | terminal_type, typed_collision | Direção concorrente ou confirmada por posição independente |

Os sete demais estratos são `commercial`, `split`, `positions`, `conflict`, `cancel`, `repeated` e `paired`. Os treze estratos com falha representam sete mecanismos analíticos sobrepostos. Uma parte já era conhecida. A combinação TED sem rótulo, valor igual ao acumulado e abertura no mesmo dia isola o defeito temporal mesmo sem o rótulo de Z7.

Para cada estrato com falha, a campanha preservou o primeiro original e tentou subconjuntos crescentes dos lançamentos. Manteve a testemunha essencial e as equações ainda demonstráveis, confirmou a mesma classe de falha e gravou o pequeno CSV junto com os parâmetros e ambos os resultados. A minimização é condicionada a esses invariantes. Textos e valores não foram minimizados caractere por caractere. A busca por subconjuntos só ocorre na redução de extratos minúsculos no laboratório.

## Proteções e reprodução

O pytest regular contém 40 exemplos dirigidos, 13 reduções, 12 relações pareadas e 32 controles de fronteira, publicação e regressão. M01–02 acrescentam reabertura e período vazio. M03 inclui o lançamento coincidente. M04 insere o par compensado. M05 acrescenta o total. M06–08 alteram texto, documento e representação. M09 muda um centavo. M10 duplica. M11 inverte a apresentação sem perder a sequência física esperada. M12 introduz leitura concorrente. Cada relação executa os dois lados e verifica os dois modelos. As relações de edição de CSV não são aplicadas a correções OFX ou a texto PDF sem a mesma estrutura.

Com o ambiente de desenvolvimento do repositório no Windows, execute fora do sandbox de arquivos. A partir da raiz do checkout, use o Python do projeto, ajustando o caminho se o ambiente estiver em outro worktree.

```powershell
$python = (Resolve-Path backend\venv\Scripts\python.exe).Path
$env:PYTHONUTF8 = '1'
$env:PDF_OCR_ENABLED = 'false'
$env:TEXTRACT_ENABLED = 'false'
Push-Location backend
try {
    & $python -m pytest tests/test_contextual_classification.py -q
    if ($LASTEXITCODE) { throw 'Falha no recorte permanente' }
    @'
from tests.financial_scenarios import generate
from tests.test_contextual_classification import check
for seed in (4614, 970341):
    for i, (case, fmt) in enumerate(generate(seed, 640)):
        try:
            check(case, fmt)
        except BaseException:
            print(seed, i, case.family, fmt, case)
            raise
    print(seed, i + 1, "OK")
'@ | & $python -
    if ($LASTEXITCODE) { throw 'Falha na campanha' }
} finally { Pop-Location }
```

Para investigar um caso, obtenha `case, fmt = list(generate(seed, i + 1))[i]`, inspecione `case.expected()` e salve `case.render(fmt)` em diretório temporário. Use a revisão do gerador correspondente à semente. Aumente o volume ou introduza uma nova representação somente após definir quais pistas permanecem visíveis. As campanhas ampliadas e as injeções ficam fora da suíte regular. Não há workflow, dependência ou tratamento especial de produção.
