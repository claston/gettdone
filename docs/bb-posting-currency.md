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
