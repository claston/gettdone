# EXP-034 · Ambiente H2 e reprodução

A extensão do [protocolo](rel-03-6-especificacao.md) consiste nos [controles](../backend/tests/ofx_qualification.py), [testes](../backend/tests/test_ofx_qualification.py), [coletor histórico](../scripts/collect_ofx_history.py), [diagnóstico](../scripts/qualify_ofx.py) e [execução nativa](../scripts/qualify_ofx.sh). A aplicação não importa essas ferramentas. Use só documentos fictícios controlados. Não há instalação no produto, serviço, credencial, OCR ou consulta a fornecedores.

## Nível 1 · CI e Windows

Na raiz, com o ambiente de testes normal do projeto. O mesmo módulo entra por descoberta no passo `Run tests` da [CI Ubuntu](../.github/workflows/ci.yml), Python 3.12. Os dois scripts entram no lint existente.

```powershell
$py = 'backend\venv\Scripts\python.exe'
& $py -m pytest backend/tests/test_ofx_qualification.py -q --junitxml=tmp/ofx-qualification.xml
& $py -m ruff check backend/app backend/tests
& $py -m ruff check scripts/qualify_ofx.py scripts/collect_ofx_history.py --config backend/pyproject.toml
& $py scripts/check_pdf_compatibility.py --base-ref origin/main --approvals docs/transaction-document-approvals.json
& $py scripts/check_review_compatibility.py --base-ref origin/main --approvals docs/transaction-document-approvals.json
```

## Nível 2 · Instrumentos opcionais

Ambiente da medição em Windows, CPython 3.12.10 e WSL Ubuntu 24.04 amd64. Em Linux use Python do venv e os mesmos pacotes extraídos. No Windows o script chama a distribuição `Ubuntu`. O diretório de evidência da REL-03.1 já continha o ZIP, `libs` e `deb/usr`. Aponte `$lab` para ele ou prepare um diretório novo antes da execução offline. Não versionar binários, bibliotecas ou a DTD.

```powershell
$lab = 'tmp/rel031'
# Somente para provisionar uma instalação nova
New-Item -ItemType Directory -Path "$lab/deb" -Force
curl.exe -fsSL https://financialdataexchange.org/wp-content/uploads/2025/12/ofx1.0.2spec.zip -o "$lab/ofx1.0.2spec.zip"
& $py -m pip install --only-binary=:all: --no-deps --target "$lab/libs" ofxtools==1.2.0 beautifulsoup4==4.15.0 lxml==6.2.1 six==1.17.0 soupsieve==4.1.5 typing-extensions==4.16.0
wsl -d Ubuntu --exec sh -c 'cd tmp/rel031/deb && apt-get download opensp=1.5.2-15ubuntu2 libosp5=1.5.2-15ubuntu2 ofx=1:0.10.9-1.1build2 libofx7t64=1:0.10.9-1.1build2'
wsl -d Ubuntu --exec sh -c 'cd tmp/rel031/deb && for p in *.deb; do dpkg-deb -x $p . || exit 1; done'
```

Para [ofxparse 0.21](https://pypi.org/pypi/ofxparse/0.21/json) use o sdist SHA-256 `057ab68d31270dece4d1a47662096aa76341968aaee145ffc711cb44cbd5c4a7`. Copie só os módulos Python diretamente sob `ofxparse/` para `$lab/libs/ofxparse/`. O ambiente anterior dispensou executar o instalador desse pacote. Se o índice mudou, use os pacotes preservados nas versões indicadas.

```powershell
$env:PYTHONPATH = (Resolve-Path "$lab/libs").Path
& $py scripts/qualify_ofx.py --zip "$lab/ofx1.0.2spec.zip" --deb "$lab/deb" --output tmp/controles.csv
```

O comando executa os 39 controles. Para direcionar a análise, acrescente `--corpus caminho` com arquivos sintéticos `.ofx` nomeados apenas com letras ASCII, números, hífens e sublinhados. Escolha um CSV novo em cada rodada. A saída é um relatório de observações. O código zero indica execução concluída, inclusive quando uma mutação foi recusada. O programa recusa diretório vazio, alteração do ZIP, ausência das ferramentas, versão principal divergente, falha do controle mínimo e erros de execução. Exceções inesperadas de leitores interrompem a execução ou ficam marcadas com `error-` e saída diferente de zero. Não reaproveitar CSV antigo.

## Nível 3 · Reconstrução histórica opcional

O coletor requer os arquivos experimentais locais das investigações anteriores, ausentes de um clone limpo. Estes caminhos relativos correspondem à árvore isolada da EXP-034. O primeiro parâmetro identifica o diretório da REL-03.1. Não é preciso regenerar arquivos com um relógio novo.

```powershell
$lab = '../../tmp/rel031'
$env:PYTHONPATH = (Resolve-Path "$lab/libs").Path
& $py scripts/collect_ofx_history.py --original $lab --structure ../rel033/tmp/rel033 --text ../rel034/tmp/rel034 --evidence ../rel0355/tmp --output tmp/history
foreach ($n in 1,2) {
    & $py scripts/qualify_ofx.py --zip "$lab/ofx1.0.2spec.zip" --deb "$lab/deb" --corpus tmp/history --output "tmp/rodada-$n.csv"
    Write-Output $LASTEXITCODE
}
Get-FileHash tmp/rodada-*.csv
```

O coletor cruza os nomes das [50 origens](rel-03-4-matriz.csv) com os arquivos gravados e os SHA-256 dos respectivos `results.json`. Para EXP-033 lê `base355/candidate355` e `before355/after355` em JSON. Só a primeira dupla serializou quebras como LF. A recuperação exige CRLF e Windows-1252 **com igualdade exata ao hash prévio do arquivo**. A segunda dupla mantém CRLF. A [matriz P/C](rel-03-5-5-matriz.csv) prova a interseção de P e a identidade de C. Não se desconta DTSERVER. Cada sequência de bytes distinta é submetida uma vez aos executáveis por rodada. Cada observação mantém seu próprio identificador.

O diagnóstico completo termina com código 1 pelo erro interno reproduzido de ofxparse em `024_25`. Confira a linha e os hashes, nunca ignore um código de erro em automação. A publicação do CSV registra o resultado inconclusivo. As ferramentas de nível 2 e o histórico não são requisitos de CI.
