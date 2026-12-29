# Privacy Request Evidence Lab

Projeto de estudo desenvolvido com assistência de IA.

Exemplo inteiramente fictício. Sem dados pessoais, nomes, e-mails, documentos, conteúdo de solicitação, rede, autenticação real ou manipulação de dados. **Não constitui orientação jurídica, interpretação de LGPD, avaliação de conformidade ou demonstração de experiência profissional.**

## Objetivo técnico
Modelar metadados de solicitações abstratas de acesso, correção e eliminação, com autorização simulada por papel, segregação de funções, estado, auditoria e idempotência transacional. O estado `fulfilled` só representa conclusão fictícia; não acessa, corrige ou elimina qualquer registro.

- A01/A02: solicitantes; R01/R02: revisores; D01: duplo papel (não pode revisar a própria solicitação); P01: processador.
- Q001–Q999 (Q000 também válido): solicitação; E000–E999: identificador global de evento. IDs puramente abstratos. Campos permitidos: ID, tipo enumerado, papel inferido do ID, estado e ticks inteiros. Não existe campo de texto livre.
- Fluxo: pending → approved ou denied, approved → fulfilled; pending/approved → expired após o prazo. Prazo = tick de criação + TTL (1–1000), aprovação/conclusão até o tick inclusivo do prazo. Tick é cenário simulado informado pelo CLI, não relógio de produção.
- Owner/revisor vinculado podem ler metadados. Auditoria visível somente ao revisor vinculado, distinto do solicitante. Revisores do catálogo têm escopo global de decisão em pedidos pendentes; revisor vinculado deve expirar um aprovado. Processador conclui apenas aprovados. CLI não comprova identidade e não contém login.
- BEGIN IMMEDIATE serializa mutações; contexto sqlite3 confirma ou desfaz atomicamente estado e evento. Replay exige mesmo ID de evento e argumento canônico; retorna o resultado original marcado replayed=true, não o estado atual. Conflito rejeitado. Auditoria registra apenas transições bem-sucedidas, não log de tentativas negadas. Impressão explícita de campos, sem SQL concatenado. Não há criptografia, integridade fora da aplicação, isolamento entre organizações, ACL de arquivo, hash chain ou proteção contra edição direta de SQLite.

## Como testar (Python 3.12, somente stdlib)
Execute em uma pasta temporária privada; nunca use dados reais.
```
python -B -m unittest -v
python lab.py --db demo.db init
python lab.py --db demo.db submit --request Q001 --actor A01 --event E001 --at 10 --kind access --ttl 10
python lab.py --db demo.db approve --request Q001 --actor R01 --event E002 --at 15
python lab.py --db demo.db fulfill --request Q001 --actor P01 --event E003 --at 20
python lab.py --db demo.db show --request Q001 --actor A01
python lab.py --db demo.db audit --request Q001 --actor R01
```
Saídas JSON; código 0 sucesso, 2 rejeição/erro de argumento, 3 falha SQLite. O replay de E001 retorna o antigo estado pending por contrato; show retorna o estado atual. Os testes usam subprocessos isolados, incluindo concorrência real de processos no mesmo SQLite, não mocks.

## Exercícios avançados (implementação própria)
1. Evolua a autorização simulada para escopo por organização fictícia e atribuição de revisor antes de decisão; adicione testes concorrentes de transferência de responsabilidade e escalada de papel.
2. Modele clock monotônico confiável por fonte injetável, segregue timestamps de ocorrência/recepção e cubra reordenação, reinício e expiração simultânea.
3. Adicione registro minimizado de rejeições sem permitir que entrada malformada, texto livre ou identidade não autenticada vaze; teste idempotência, flooding e retenção.
4. Crie verificador de consistência que reconstrói estado a partir de eventos e encontra discrepâncias, inclusive edição direta do banco. Documente por que uma cadeia de hashes local não prova integridade perante um invasor com acesso total.
5. Escreva um ADR sobre isolamento, minimização e limites de SQLite concorrente, além de uma suite de testes de propriedade para estados terminais.

Estude a implementação e consiga explicar as escolhas antes de mencionar domínio em currículo ou entrevista. O código assistido não substitui aprendizagem pessoal.
