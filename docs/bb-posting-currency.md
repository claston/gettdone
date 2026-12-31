# Moeda da coluna de lançamentos do Banco do Brasil

## Aceite H6

Em 31/12/2026 o responsável pelo produto autorizou os quatro FITIDs da
EXP-065D3 após a integração da A1. A autorização abrange apenas o campo
`$.artifacts.converted.ofx` de dois casos sintéticos, cada um comparado
às duas referências abaixo. As quatro operações são as mesmas nas duas
comparações. O responsável reconheceu o risco de duplicação ao reimportar
um período já lançado com identificadores anteriores.

| Objeto | Revisão |
|---|---|
| Base direta | `349fe4a48955395163024d473cc7732fc0029ac1` |
| Aplicação da base | `ab634b88f92ea54afdf1732b8c841df637c5fd67` |
| Referência congelada | `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b` |
| Commit qualificado | `f8f9fd4fa7cbfbba87124af52bd337367d7c0483` |
| Árvore Git do commit qualificado | `15b3d919cd56cc3f4035c8a58c42ea9508bbe0a9` |
| Árvore autorizada de `backend/app` | `0067898f30784762ac003ec16b24c85a82447a2c` |

Nos dois extratos a coluna de lançamentos traz “Valor R$” entre Documento
e Saldo. A inclusão de `CURDEF BRL` muda a [identidade V2](rel-02-6-5-1-identidade.md).
Contra a base direta, todo o restante do OFX permanece igual. A moeda de
outro quadro, como uma tabela de limites, não comprova a unidade da grade.

| Caso | Operações abrangidas |
|---|---|
| `bb_native_pending_marker_balance` | O Pix de R$ 50 e o depósito de R$ 200 são efetivos. A pendência entre os dois permanece excluída. |
| `bb_value_before_page_break` | O Pix de R$ 10 e o crédito de R$ 20 conservam a ordem. O segundo valor no fim da página corresponde ao documento e ao sinal da página seguinte. |

O [manifesto](transaction-document-approvals.json) registra integralmente o
antes e o depois de cada artefato. O [teste do inventário](../backend/tests/test_bb_posting_currency_approval.py)
reconstrói os três resumos com JSON compacto em UTF-8, chaves ordenadas,
Unicode literal e sem quebra de linha final.

| Conjunto | SHA-256 |
|---|---|
| Direto | `634b7fef6a5880d8d7f5cc4badfecda90853ba8cb038ef04db777772e26084fe` |
| Congelado | `a23303f1696d33e4ffb087594a47fc79ca3d30bf46b4b6e2d568b5895d6c7d9a` |
| Inventário vinculado às revisões e árvores | `9d9806c558f18899b2801ebb07a1313d874ef1827c303e8bf9b0d9cb7ea77b2d` |

As 209 diferenças herdadas conservam os respectivos aceites. Os seis
FITIDs da sonda BTG T19 ficam fora do manifesto. A autorização preserva
referências, comparadores, tolerâncias e algoritmo FITID V2. Qualquer
diferença adicional exige uma nova decisão humana.

## Aceite H6 da D3 sobre a PR 790

Em 31/12/2026 o responsável pelo produto autorizou expressamente um novo
vínculo para a composição com a #790. O aceite anterior continua restrito
à árvore `0067898`. Os dois grupos adicionais do manifesto cobrem apenas
os mesmos quatro pares de FITIDs do BB nos dois OFX descritos acima.
O responsável reconheceu o risco de duplicação em reimportações.

| Objeto | Revisão |
|---|---|
| Base direta | `ea0fbb21bc22ec4d0e39d119da9a6cedfedc2729` |
| Aplicação da base | `890c51ce6e5c3a9ed06e13789c3ca3d2f5de5925` |
| Referência congelada | `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b` |
| Commit qualificado | `0968fd6e1f1e0ff92944c0f35b0dd30fea10224d` |
| Árvore Git do commit qualificado | `9a84a0f9f70decd27021555971b1a86ca526a971` |
| Árvore autorizada de `backend/app` | `7bc0499689c50e411bd9bd2b08c64b0d64745f54` |

Os conteúdos anteriores e posteriores de cada OFX coincidem com os da
primeira decisão, inclusive a exclusão da pendência em agosto e a
continuação entre páginas em julho. A base direta e a árvore de aplicação
mudaram. A comparação congelada conserva a referência e passa a ter um
aceite próprio para a nova árvore.

| Conjunto | SHA-256 |
|---|---|
| Direto | `634b7fef6a5880d8d7f5cc4badfecda90853ba8cb038ef04db777772e26084fe` |
| Congelado | `a23303f1696d33e4ffb087594a47fc79ca3d30bf46b4b6e2d568b5895d6c7d9a` |
| Inventário vinculado às revisões e árvores | `a2c37688a75b9f50bc2aa3bea0266d3f4ccc781a7675ae98f219203ee8462b13` |

As 209 diferenças herdadas conservam os fatos e aceites de origem. Os
seis FITIDs do BTG T19 continuam fora do manifesto. Qualquer diferença
financeira adicional exige nova decisão humana.
