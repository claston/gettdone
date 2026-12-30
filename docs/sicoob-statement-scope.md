# Escopo da conta em extratos Sicoob

No extrato moderno, leia cada número pelo rótulo e pela posição no cabeçalho da
tabela de lançamentos. Cooperativa, agência e conta têm papéis distintos. A
cooperativa sozinha não comprova a agência. Antes de importar o OFX, confira a
agência se o documento só identificar a cooperativa. O substituto do escritor
para uma agência ausente não é evidência de origem.

A moeda dos lançamentos pode ser declarada como BRL quando todas as operações
efetivadas na grade examinada trazem R$ na coluna de valor. Mantenha o
tratamento de conflito se o cabeçalho declarar outra moeda. Não use um valor
isolado, um saldo ou um agendamento para completar a moeda das operações.

Conserve referências repetidas, a ordem dentro do dia e a multiplicidade de
operações iguais. Uma tabela terminal de agendamentos precisa estar delimitada,
com as células conferidas, para ficar fora do movimento de caixa. Uma linha
sem classificação segura ou uma segunda identificação incompatível deve
impedir uma associação silenciosa.

## Aceite H6

Em 30/12/2026 o responsável pelo produto autorizou expressamente os quatro
artefatos OFX sintéticos por referência para a árvore de aplicação
`ee9b77484a7dca2f12d7a46a5a21494a9030c681`. A aprovação abrange somente
`$.artifacts.converted.ofx` nos quatro casos de `sicoob_period_direction`,
com ordem direta e inversa, em PDF nativo e OCR.

| Referência | SHA-256 das quatro diferenças exatas |
|---|---|
| `af402306a4208cc9561ef8297b9f3432d44e69db` | `080108458be5daea64546684d19e473b0995e92699f836d92bd6358796d64bbb` |
| `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b` | `0fe91f7a965d10530eed88b0e088008f4ca2d25946f98bacdd96fcbc57cb6c3d` |

Os resumos usam a lista de diferenças do [manifesto](transaction-document-approvals.json)
em JSON com chaves ordenadas, separadores compactos e escape ASCII. Na comparação
direta mudam apenas CURDEF e os três FITIDs por arquivo. Na referência congelada,
o campo também contém as diferenças históricas do OFX já presentes na base.
As 207 diferenças herdadas que permaneceram idênticas ficam fora deste aceite.

A [regra FITID V2](rel-02-6-5-1-identidade.md) inclui a moeda publicada. Os
12 identificadores mudam mesmo com as mesmas operações. Reimportar um período
já lançado pode duplicar movimentos no sistema de destino. O responsável
reconheceu esse risco. A autorização não inclui outra árvore, novos campos,
mudanças na referência, tolerâncias, merge ou implantação.

## Aceite H6 adicional

Em 30/12/2026 o responsável pelo produto autorizou separadamente a árvore
`3017870f2e5ab3cb70da34d510d5883c325538d9`. O comparador verificou os mesmos
quatro campos OFX por referência, com os dois resumos exatos da tabela
[acima](#aceite-h6). A autorização se limita a esses artefatos, nessa árvore,
para as duas referências indicadas. O risco de duplicação dos 12 FITIDs em
reimportações foi comunicado e aceito. As demais restrições permanecem
vigentes, inclusive a exclusão de merge e implantação.
