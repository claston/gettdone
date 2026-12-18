# REL-02.6.5.1 — Decisão sobre o FITID sintético V2

## Motivação e alcance

Decisão aprovada pelo responsável pelo produto em 18/12/2026. Adotar V2 na geração de novos arquivos. A autorização de incompatibilidade limita-se aos [FITIDs auditados](rel-02-6-5-1-evidencias.md#aceite-v2) e não inclui mudanças de valor, saldo, data, ordem, controles ou proveniência.

Uma mudança de credencial entre worker e API podia renumerar um extrato inteiro após uma edição neutra. A V2 usa uma função pública e pura em [ofx_identity.py](../backend/app/application/ofx_identity.py). É proibido usar segredos de autenticação, outras chaves, infraestrutura, usuário, sessão, arquivo, relógio ou estado persistido para gerar identidade financeira. A regra é comum a Free e PRO. Não há seleção de versão por ambiente.

Uma chave dedicada manteria o risco de rotação e divergência. UUID aleatório perderia repetibilidade. Uma tabela de equivalências exigiria persistência e não resolveria o reconhecimento de dois IDs pelo importador. Publicar diretamente o identificador recebido depende de outra decisão de produto.

## Contrato de bytes

O [escritor](../backend/app/application/ofx_writer.py) projeta a conta e o valor que realmente envia. O [exportador por conta](../backend/app/application/statement_account_export.py) conta ocorrências entre blocos desse mesmo escopo, na ordem de publicação, sem reunir saldos. A entrada é um array JSON compacto em UTF-8, sem BOM, espaços de formatação ou escape ASCII obrigatório. A ordem é fixa. Exemplo da segunda tarifa dos PDFs sintéticos A e B

```json
["ofxsimples.fitid.v2",["BANKACCTFROM","000","0001","000012345","CHECKING",null,null,null,null],"2026-11-06","-9.90","TARIFA BANCARIA",2]
```

Os primeiros 16 bytes de SHA-256 em hexadecimal minúsculo produzem `f75fe1bc5e5bad3beb9c9b72026a780a`. Os 32 caracteres ASCII evitam separadores, prefixos e dependências de codificação. Sob distribuição uniforme, a probabilidade aproximada de alguma colisão em um milhão de entradas distintas é 1,47 × 10⁻²⁷. Essa estimativa não mede ambiguidades da fonte. Não houve homologação com importador externo.

- A conta contém, em ordem, agregado bancário ou cartão, BANKID, BRANCHID, ACCTID, ACCTTYPE, ACCTKEY, FID, ORG e CURDEF. Esses campos distinguem os escopos nativos preservados, inclusive cartões e moedas de contabilização. Identificadores opacos mantêm caixa, pontuação e zeros, em NFC e sem espaços externos. Ausência no OFX vira `null`. O escritor comum já publica dígitos e, quando necessários, substitutos como 000, 0001 e 000000. Estes mantêm a releitura estável, mas não comprovam a conta real. Mudanças de metadados da instituição podem mudar a identidade. ORIGCURRENCY não define a moeda contabilizada.
- Dia civil ISO da movimentação, sem hora, fuso, período ou data do saldo. Valor decimal assinado em texto, zero sem sinal e pelo menos duas casas. O gerador não faz aritmética binária nem arredonda. Na exportação recebe exatamente o TRNAMT de duas casas do contrato existente. A V2 não recupera precisão já perdida na origem ou no modelo anterior à publicação.
- Histórico conforme o [normalizador compartilhado](../backend/app/application/normalization/text.py), com maiúsculas, NFKD, remoção de marcas, separadores fora de A–Z e 0–9 e espaços compactados. Essa transformação pode juntar textos distintos. O documento editável, CHECKNUM e REFNUM não são discriminadores obrigatórios estáveis entre PDF, edição e OFX. Tampouco entram FITID de origem, nome do titular, saldo, página ou posição global.
- Ocorrência inteira positiva, a partir de 1, dentro dos campos anteriores. Adicionar ou mover outra classe não altera o ID. Recortar, reordenar, inserir, editar ou excluir dentro da mesma classe pode trocar a associação por evento. Repor a ordem e os campos recompõe a sequência. Duas tarifas iguais em arquivos distintos podem parecer a mesma. Preservar a multiplicidade tem prioridade.

## Evidências de origem e releitura

O FITID bancário permanece em `ofx_source`. REPLACE e DELETE continuam a ser resolvidos no escopo original, antes da publicação do retrato consolidado. Um ID ausente, repetido, reutilizado em outra conta ou vindo de outra conversão não prova unicidade. Uma correção local com o mesmo ID pode ser descartada pelo destino. Um novo ID pode duplicar o anterior. Misturar originais e sintéticos ainda exigiria resolver colisões entre eles. Não há publicação direta, exclusão remota ou deduplicação automática.

Para um documento longo, o escritor mantém o histórico em NAME e acrescenta o documento ao MEMO. O [leitor](../backend/app/application/parsers/ofx.py) só separa o sufixo sem referência estruturada, fora de correções, quando o nome é o prefixo exato, a referência ultrapassa 12 caracteres e o FITID V2 recalculado para a ocorrência coincide. Recupera o texto como documento genérico. O sufixo não prova que existiu um REFNUM. Um recorte que altere a ocorrência pode impedir essa recuperação. O hash é público e não autentica o arquivo.

## Compatibilidade e evolução

**A estabilidade é condicional aos atributos extraídos.** Uma melhoria no leitor pode descobrir agência, conta ou moeda antes ausente. A identidade pode mudar em toda a conta, mesmo que o PDF e a versão do algoritmo permaneçam iguais. A correção de um histórico que mude o texto normalizado pode alterar a identidade daquela linha e a numeração das ocorrências nas classes de origem e destino. Se o resultado normalizado não mudar, a representação textual isolada não renumera os movimentos. Os testes `test_newly_extracted_scope_changes_every_id_even_for_the_same_postings` e `test_improved_history_changes_only_the_affected_class` caracterizam essa fronteira. Toda alteração futura nos leitores deve auditar as diferenças de identidade que produzir.

O formato V1 tinha prefixo e 16 dígitos hexadecimais. A troca invalida a correspondência textual de todo FITID sintético V1 em uma nova geração. Arquivos já emitidos continuam intactos. Reimportar datas antigas pode duplicar movimentos. Uma reversão coordenada da API e do worker volta a emitir V1 nas novas gerações e não desfaz importações nem reescreve downloads guardados. Evite republicar durante a troca. Confira conta, período e repetições antes de reimportar.

O resultado permite correlação e testes de hipóteses sobre entradas previsíveis. Não serve para anonimizar, autorizar, comprovar origem ou proteger dados sensíveis. Evite coletar valores e entradas em telemetria. Qualquer mudança de bytes, normalização, projeção ou contagem requer nova avaliação de versão, vetores independentes, auditoria comparativa e aprovação explícita das diferenças antes da integração. Consulte as [evidências](rel-02-6-5-1-evidencias.md).
