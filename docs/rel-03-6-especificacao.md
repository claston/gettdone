# EXP-034 · REL-03.6 · Protocolo H2

Base de ensaio f0c7999 (#734). Antes de implementar, fixamos estas hipóteses e critérios para saídas SGML 102 sintéticas. A extensão só observa arquivos. Preserva o produto, as aprovações e os comparadores H2.

| Requisito | Ensaio e expectativa prévia | Evidência prevista |
| --- | --- | --- |
| Q1 · Transporte (CF-11) | Verificar bytes completos, declaração, CRLF, ausência de BOM/controles e escapes uma vez. Injetar LF, BOM, byte indefinido, UTF-8 conhecido sob 1252, controle e reservados. Um leitor tolerante pode aceitar. | Hash, guarda de bytes e verificação do perfil |
| Q2 · Gramática | Usar DTD FDX 102 íntegra e OpenSP. Banco mínimo, cartão, duas contas, listas com sinal e repetição, opcionais, acentos e escapes devem passar. Omissão obrigatória, ordem, hierarquia, duplicação e extensão desconhecida devem falhar na DTD estrita. Separar lista vazia de ausência da lista. | Saída por documento, catálogo e repertório alternados independentemente |
| Q3 · Domínio | Conferir nos controles moeda, data, valor, identificação, limites e unicidade de FITID por conta. PCDATA não restringe esses valores. ofxtools é uma segunda interpretação, sem presunção de cobertura. | Mutações de campo, leitura do modelo e perfil de teste |
| Q4 · Integridade (CF-01/02/05/10) | O comparador H2 contra referência independente deve perceber centavo, sinal, perda de linha, perda de uma tarifa idêntica e troca de saldos entre contas. A DTD deve aceitar essas alterações. | Diferenças do artefato e conferência de campos por bloco em exportação real |
| Q5 · Interpretação | Medir leitura por ofxparse, diagnósticos de libofx e reimportação interna separadamente. Caracterizar vazios, ausência de evidência, X-parcial e múltiplos blocos sem promover a positivos. | Matriz por coorte da REL-03.1, EXP-026, 028 e 033, com recusas à parte |

A base normativa é o [pacote FDX](https://financialdataexchange.org/wp-content/uploads/2025/12/ofx1.0.2spec.zip) §§2.2–2.5, 3.1–3.2, 5.1 e 11.3–11.4, em conjunto com OFXMAIN, OFXSIGN e OFXBANK. Os controles não chamam o escritor. Para Q2 separar o cabeçalho na primeira linha em branco, preservar o corpo, testar catálogo local e conversão reversível do repertório, sem corrigir conteúdo. Bloquear declarações vindas do arquivo. Repetir com a mesma configuração e comparar resultados e hashes.

**Decisão prévia de CI.** Só bloquear no subconjunto com oráculo independente, zero falso positivo, zero omissão prevista, zero inconclusivo e resultados idênticos, sem download adicional nem dependência de produção. Medir o tempo. Falha técnica invalida a execução. Leituras complementares ficam em diagnóstico. Corpus amplo e reimportações sucessivas ficam para avaliação periódica. Nenhum resultado atesta homologação comercial.

Registrar defeito estrutural (A), financeiro (B), configuração (C), limitação (D), interpretação (E), exceção autorizada (F) ou inconclusivo (G). Não inferir perda financeira de uma recusa estrutural. Manter os denominadores por versão e por operação.
