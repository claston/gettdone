# Publicação dos saldos de extratos

## Aceite H6

Em 30/12/2026, o responsável pelo produto autorizou exclusivamente os conjuntos
enumerados no [manifesto](transaction-document-approvals.json) para a base
`5f6c6f213f09553455bd80d2d803a3c1dc1ca52f`, a candidata
`960d23982c7a2e47a0692659020ad31ed9e44835` e a árvore de aplicação
`029ec988c9dc1918a1c271e3811757123efa9ddc`. A referência PDF congelada é
`26d1b7b231daa09d69d68ee0fcfed515cef8ec4b`.

| Comparação | Ocorrências autorizadas | SHA-256 |
| --- | --- | --- |
| Revisão direta | 1.144 em 104 estados | `888a067c808f1d09c7c734c75669e112ff6405b063071e2140ce4168b6029217` |
| PDF direto e congelado | As mesmas 43 em 21 casos por referência | `ddf990721305ba76a92f561bfd0980981454d97539b11863f3f41c128649763e` |

Os resumos usam os vetores sem aceite anterior, na ordem de cada comparador,
em JSON compacto com chaves ordenadas e codificação UTF-8. Os 29 registros
anteriores e as 168 diferenças herdadas permanecem fora do novo aceite.

O documento pode informar um fechamento que diverge da série calculada.
A divergência deve permanecer visível. Saldos sem sustentação podem ficar
ausentes sem descartar lançamentos. Um saldo manual mantém a indicação de
origem e não comprova conciliação. O conjunto PDF inclui seis marcações
de saldos impressos e uma ressalva de período em três casos sintéticos
do Banco do Brasil.

O responsável reconheceu o risco de duplicação ao reimportar movimentações
cuja conta foi corrigida. A mudança da conta pode mudar o FITID com a mesma
regra V2. O aceite não cobre diferenças adicionais ou outra árvore de aplicação.
