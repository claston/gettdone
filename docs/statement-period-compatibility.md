# Seleção de período no controle de compatibilidade

## Evidência de origem

O [extrato sintético](../backend/tests/test_pdf_parser_bradesco_opening_sign.py) de
`bradesco_separate_section_opening` solicita 01/09/2026 a 30/09/2026. A leitura
física conserva as quatro ocorrências. A seleção para prévia e exportação contém
somente as duas da consulta.

| Tabela | Abertura | Movimentos na ordem impressa | Fechamento | Destino |
| --- | ---: | --- | ---: | --- |
| Setembro | 1.000,00 | +100,00 e −20,00 em 30/09 | 1.080,00 | Extrato solicitado |
| Outubro | −2.500,00 | −12,50 e +20,00 em 01/10 | −2.492,50 | Seção posterior identificada e excluída |

O segundo movimento de outubro herda a data dentro da própria tabela, em outra página.
O [caso do comparador](../scripts/check_pdf_compatibility.py) confere as duas
ocorrências exportáveis, os limites de setembro em centavos e os arquivos OFX,
CSV e XLSX. O [teste da seleção](../backend/tests/test_pdf_compatibility_gate.py)
confere também as duas ocorrências separadas e rejeita a união das tabelas ou a
perda de um lançamento do mês.

## Aceite H6

Em 28/12/2026, o responsável pelo produto ratificou a correção de origem acima
e autorizou exclusivamente os dois conjuntos de 50 diferenças desta referência
sintética no [manifesto](transaction-document-approvals.json). A candidata
qualificada é `eebfc9e4ec24307e2f6fd12e66896e7480fa5e38`, com árvore
`backend/app` igual a `dfd5529b579493e80f66cecda680137c3bf78416`.

| Comparação | Referência | SHA-256 das diferenças |
| --- | --- | --- |
| Direta | `ffefd92961429d0832bab6f954aa53b4668eacef` | `b8c529eb40c54ef868e5b334aadaded77e8e3260ccc4d3ef1b3d1ac733f4878a` |
| Congelada | `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b` | `4e1cba978d40dc6c23d5dcfb3dc4555aa441e57dddeb237669eb77b1b781ff6e` |

Os conjuntos cobrem os mesmos 50 caminhos. O valor anterior do OFX difere entre
as referências. Para reproduzir cada resumo, use o vetor na ordem registrada
em JSON UTF-8 compacto com chaves ordenadas e caracteres não ASCII literais.
Os [testes do manifesto](../backend/tests/test_free_converter_guard.py)
conferem os resumos e exercitam alterações fora do aceite.

As colunas monetárias comprovam BRL. Na base direta, a inclusão de `CURDEF`
muda os dois FITIDs V2 de setembro sem mudar seus históricos, agência ou conta.
O responsável reconheceu o risco de duplicação ao reimportar um período já
importado com identificadores anteriores. O algoritmo permanece igual.
As 118 diferenças herdadas mantêm os registros anteriores. O aceite não abrange
outra árvore, base, caso, campo ou valor. As referências congeladas e tolerâncias
permanecem intactas.

## Complemento H6

Em 28/12/2026, o responsável pelo produto autorizou dez remoções exatas na
comparação direta em Linux, com a mesma base `ffefd92961429d0832bab6f954aa53b4668eacef`
e a mesma árvore `backend/app` `dfd5529b579493e80f66cecda680137c3bf78416`.
O SHA-256 do vetor adicional é
`9ca3096648f95f1c34f89984a84b314c1e3ebc0dc6e8c49055ec2ac756f49b05`.
Os dois vetores anteriores permanecem válidos e inalterados.

O comparador representa a saída de uma ocorrência da seleção como a remoção
do objeto inteiro. Nas duas linhas de outubro, somente os quatro limites de
`before.source_regions[0]` variam em cada uma de cinco representações
(`canonical`, `persisted_preview`, `persisted_rows`, `preview` e `rows`).
Os retângulos cobrem os mesmos caracteres impressos no PDF sintético em
Courier 10, com avanço de seis pontos e entrelinha de doze pontos.

| Página | Linha | Referência | Movimento | Posição | Destino |
| --- | --- | --- | --- | --- | --- |
| 1 | 13 | 1003 | −12,50 | −2.512,50 | Tabela posterior |
| 2 | 4 | 1004 | +20,00 | −2.492,50 | Continuação da mesma tabela |

As regiões preservam as células de histórico, referência, valor e saldo.
A data de 01/10/2026 está impressa na primeira linha e é herdada na segunda.
O aceite cobre os objetos enumerados no [manifesto](transaction-document-approvals.json).
Não altera tolerâncias, FITIDs, saldos publicados ou a referência congelada.
