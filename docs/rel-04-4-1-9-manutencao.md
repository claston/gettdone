# Manutenção da conservação S2

[Especificação e critérios CS2-01 a CS2-12](rel-04-4-1-9-especificacao.md) · [Mapa dos contratos financeiros](financial-contracts.md)

## Onde declarar que uma operação existe

O leitor que constrói uma grade verificada deve separar os controles antes de marcar cada lançamento com `NormalizedTransaction.confirmed_posting`. A declaração é transitória. Nunca a derive do texto, da presença de uma referência, do sinal ou de uma recomendação global de exportação. O caminho de compatibilidade de PDFs com `financial_controls_validated` também pressupõe uma lista de lançamentos já separada. Uma nova origem desse indicador precisa comprovar essa pré-condição. Teste um documento em revisão com pelo menos um par compensatório.

Nas tabelas mistas, a decisão de papel ainda é a da base. Uma linha ausente na saída do leitor ou um controle mal identificado nessa etapa exige diagnóstico de cobertura ou classificação. Verificar só o saldo final pode ocultar duas perdas de mesmo valor absoluto.

## Como manter uma transformação legítima

1. Localize a análise e a sequência física. O ID segue a sequência dentro da análise. O FITID pertence à exportação. Não o use para deduplicar ocorrências.
2. Identifique a transformação entre `capture`, `authorize_selection` e `Publication.check`. Documente sua pré-condição. Derive o esperado de valores imutáveis anteriores à transformação. Guarde o vínculo de página, linha, região, conta, moeda, documento e bloco quando disponível.
3. Verifique os dois sentidos com um controle legítimo e uma mutação que mantém os totais. Para posições calculadas em grupo, preserve as impressas e respeite a ordem contábil. No OFX, DELETE e REPLACE já foram interpretados pelo leitor. Compare com a versão ativa.
4. Exija coerência na saída do pipeline e depois da projeção estruturada, antes de salvar. A mensagem de interrupção protege a análise inteira contra perda comprovada. Falha de codificação de uma mídia continua localizada. Não contorne uma interrupção substituindo a referência pelas linhas finais.
5. Depois de uma edição, use a versão autorizada. Um histórico editado não cria um controle. A exceção de compatibilidade para abertura literal vale somente para artefatos antigos sem identidade, sequência e documento. Verifique exclusão, restauração, posições e arquivos baixados.

## Diagnóstico e regressão

O log `movement_conservation_failed` contém etapa e quantidades. Contagens iguais ainda podem indicar troca de valor, origem ou vínculo. Para investigar, reproduza com dados sintéticos. Nunca registre o histórico ou os dados bancários. A referência existe em memória durante a conversão. Há verificação por testes dos escritores e da reabertura. Não há monitor permanente do armazenamento nem garantia de que o leitor capturou todas as páginas.

Execute `backend/tests/test_movement_conservation.py` e amplie a seleção conforme [o roteiro de testes](test-runtime.md), incluindo revisão, correções OFX, PDF em vários períodos, reabertura, exportadores e worker. Compare arquivos efetivos por ocorrência, além de contar aceitações e recusas. Use as duas bases correspondentes quando combinar leitores e conservação. Reexecute os comparadores PDF e revisão sobre árvore limpa. Uma diferença protegida nova precisa de avaliação própria.

Na qualificação de 21/12/2026, a árvore da aplicação `b9b49444a3621ccb6e98f68beacdd906353d74cf` preservou a TED 004653 quando o leitor a entregou. Sem os leitores adicionais, persistiram falhas de cobertura e da seleção inicial CSV/XLSX. A mudança isolada impediu perder o crédito de R$ 31,07 no OFX após editar o histórico para “SALDO INICIAL”. Uma nova importação desse histórico ainda pode ser recusada. Ao testar compatibilidade, compare o mesmo arquivo nas duas bases e nunca complete uma moeda ausente por suposição.

## Reversão

A mudança dispensa migração. Em caso de regressão, restaure em conjunto as alterações de aplicação do recorte e reexecute os contratos da versão anterior. Preserve os testes como evidência do defeito. Não regenere, remova nem reimporte automaticamente documentos anteriores. Uma versão já importada pode compartilhar identificadores ou divergir após edição.
