# EXP-039 · REL-04.3 · Recuperação documental em PDFs nativos

Base de investigação `104c3c5029b9e92b866d9ff6855efd337c6edf9d`, após #736. Esta extensão de [REL-04.2](rel-04-2-especificacao.md) segue [CF-01 a CF-12](financial-contracts.md). Não muda o produto, as políticas de exportação, a incorporação ou o algoritmo de identidade.

## Critérios de aceite e rastreabilidade

Os nomes curtos remetem a famílias de casos em `backend/tests/test_native_document_recovery.py`. A aferição real usa os seis originais da EXP-037 e testemunhas locais congeladas antes dos leitores. Os dados detalhados ficam fora do Git.

| Requisito | Componente e condição observável | Prova |
| --- | --- | --- |
| RC-01 | native_cash_columns, Bradesco mensal. Só dispensar a consulta principal com declaração explícita de vazio na posição correta e ausência de grade ou movimento conflitante. Exigir abertura, lançamentos e total da seção recente. | bradesco, D01 com 5 linhas, 5 documentos e 4 referências distintas |
| RC-02 | Mesmo módulo, Santander Inteligente. Admitir resumo sem subtotal de débitos só com créditos na grade, subtotal correspondente, limites, posições e soma coerentes. | santander, D02 com 4 créditos e 2 posições |
| RC-03 | native_itau_monthly. Permitir movimento explicitamente datado no dia da abertura. Manter limite superior, coluna de data, contexto entre páginas, fechamento e totalizadores distintos. | itau, D06 com 48 linhas, 9 posições de caixa e 8 de aplicação |
| RC-04 | Ausência de rótulo difere de campo ilegível ou contraditório. Não publicar débito zero como impresso. Não relaxar edição básica ou outros bancos. | santander, test_recovery_first_layout_batch |
| RC-05 | CF-01 a 06 e 10. Comparar sequência e multiplicidade por data, centavos, sinal, histórico, documento, conta, moeda comprovada e origem. Reconciliar limites e controles independentes. | projeções, sensibilidade, testemunhas privadas, test_itau_monthly_native_controls |
| RC-06 | Ler continuações. Não considerar um trecho truncado como integral nem recontar resumos. | paginação, test_bb_document_coverage, test_multi_period_statements, D04 e D05 |
| RC-07 | Não usar data da abertura ou do histórico como data de movimento. Não deduzir emissor, conta, período ou moeda pela aritmética. | itau, test_ofx_qualification, D03, inspeção de artefatos |
| RC-08 | Variantes sintéticas com expectativas próprias, inclusive um grupo reservado para depois da implementação. | matriz M1 a M8 abaixo |
| RC-09 | Ambiguidade estrutural impede aceitação. Divergência aritmética exige revisão ou recusa. | adversos dos três bancos, mutações, D03 a D05 |
| RC-10 | CF-07 a 11. Mesma sequência financeira em /convert, worker, consulta persistida, formatos elegíveis e reimportação. | HTTP local, testes de revisão e exportação, instrumentos REL-03.6 |
| RC-11 | Sem nova diferença protegida ou perda de disponibilidade no conjunto avaliado. FITID V2 e vetores inalterados. | comparadores dos 90 PDFs e 170 estados, vetores, TIA ampliada e suíte completa |
| RC-12 | Free continua com envio, conversão e download. Nenhum cadastro, edição ou campo geral obrigatório. | navegador Free e testes PRO |

## Relações e controles negativos

| Transformação | Invariante | Mudança esperada |
| --- | --- | --- |
| M1 espaços e linhas de complemento | campos financeiros e histórico recomposto | coordenadas e espaços gráficos |
| M2 redistribuição de grade | sequência, identidade e controles | linhas e páginas físicas |
| M3 nome do arquivo | conteúdo, identidade e proveniência física | nome de entrada |
| M4 nova data e quantia | associação de colunas e reconciliação | data, centavos, totais, posições e possivelmente FITID |
| M5 subtotal opcional presente ou ausente | movimentos e limites | evidência impressa disponível |
| M6 texto institucional | movimentos, controles e identidade | metadados físicos |
| M7 repetição legítima | ocorrências anteriores iguais | multiplicidade, ordinal, totais e saldo |
| M8 ordem dos objetos de texto | significado da grade visual | índices da fonte |

O avaliador deve distinguir exclusão simples, perda de repetição, centavo, sinal, data, conta, saldo inserido, movimento suprimido como saldo, truncagem e controle conflitante. A comparação externa detecta alterações coerentes que o documento sozinho não revela. Rejeitar ou encaminhar para revisão qualquer conflito detectável com evidência remanescente. Não exigir estabilidade de FITID se mudar a identidade.

## Referência anterior à implementação

Sete trios de etapa, subcódigo e exceção coincidiram com a EXP-037. Quatro reproduções nativas completas até a falha e três parciais com OCR reidratado, em seis originais. Nenhum arquivo produziu movimentos exportáveis. A grade foi conferida por posição de glifos e leitura delimitada do texto, sem usar a saída dos leitores como gabarito. Conferência por ocorrência, inclusive complementos em outras linhas, datas de grupo, coluna de sinal e virada de página. Abertura de caixa do Itaú inferida pela primeira posição, separada da abertura consolidada. O símbolo monetário deve estar ligado ao escopo correto. A ausência de um campo na projeção não comprova a ausência no original.

Amostra de desenvolvimento conhecida. Não há documentos reais inéditos reservados. Classificar A integral, B integral com advertência legítima, C parcial ou inconclusivo, D recusa justificada, E falha técnica, F perda ou erro silencioso. Só A e B contam após confronto financeiro. H6 exige interromper a publicação e solicitar autorização específica diante de diferença protegida nova. Não recalibrar o harness.
