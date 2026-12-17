# Etapa 2 — Proposta de reconstrução

## 1. Princípio central: um único livro-caixa

Tudo o que mexe com dinheiro vira um **lançamento**: receita, despesa ou transferência, com situação **pago** ou
**pendente**.

- Previsão é lançamento pendente. Pagar é mudar a situação, e a conta é debitada de verdade.
- Recorrências e parcelamentos **geram** lançamentos.
- A fatura do cartão **agrupa** os lançamentos do cartão. Pagar a fatura é uma transferência da conta para o cartão.
- Saldos, Início, Planejamento e Relatórios são somas desse mesmo livro. Cada número tem uma única definição e é
  igual em todas as telas.

## 2. Modelo de dados

Prefixo `fin_` mantido. Nomes no código em inglês; valores e textos da interface em português, como hoje.

| Tabela | Campos principais | Observação |
| --- | --- | --- |
| `people` | nome | titular de contas e cartões (casal) |
| `accounts` | nome, tipo (corrente, poupança, dinheiro, investimento, **cartão**), instituição, titular, saldo inicial · cartão: limite, dia de fechamento, dia de vencimento, conta de pagamento | cartão continua sendo uma conta |
| `categories` | nome, tipo (despesa, receita), **categoria-pai** | subcategoria com 1 nível; o "grupo" de hoje vira categoria-pai |
| `transactions` | tipo, conta, valor (com sinal), descrição, categoria, **data** (competência/compra), **vencimento**, **situação** e data do pagamento, observação, **transferência** (par), **fatura**, **série** + parcela n/total, importação, chave de repetidos | o centro do sistema |
| `invoices` | cartão, mês de referência, data de fechamento, vencimento | situação calculada: aberta, fechada, paga, paga em parte |
| `series` | tipo (recorrência, parcelamento, empréstimo), frequência, início, fim ou nº de parcelas, modelo do lançamento | gera os lançamentos; editar "só esta / esta e as próximas / todas" |
| `loans` | série, credor, tipo, juros a.m., saldo informado | empréstimos e consignados; saldo devedor e quitação a valor presente |
| `budgets` | categoria, mês (vazio = todo mês), valor | como hoje |
| `goals` | nome, valor-alvo, data-alvo, conta vinculada (opcional) | **novo** |
| `goal_contributions` | meta, data, valor | aportes, quando a meta não tem conta vinculada |
| `rules`, `imports`, `passkeys`, `meta` | — | como hoje |

Deixam de existir (renomeadas para `fin_legacy_*` na migração, nada é apagado): `planned`, `planned_changes`,
`debts`, `actions`, `action_lines`, `groupings`, `grouping_members`.

## 3. Regras de cálculo

| Número | Definição |
| --- | --- |
| Saldo da conta | saldo inicial + lançamentos **pagos** da conta |
| Saldo total | soma das contas corrente, poupança e dinheiro (investimentos aparecem à parte) |
| Saldo disponível | saldo total − despesas pendentes e faturas que vencem até o fim do mês (inclui atrasados) |
| Previsto no fim do mês | saldo disponível + receitas pendentes do mês − o que ainda falta gastar do orçamento das categorias com limite |
| Receitas e despesas do mês | lançamentos de receita/despesa com data no mês, sem transferências nem pagamentos de fatura; compra no cartão conta na data da compra |
| Fatura | soma dos lançamentos do cartão ligados a ela; a compra vai para a fatura pelo dia de fechamento (ajustável no lançamento) |
| Limite usado | tudo o que foi comprado no cartão e ainda não foi pago, incluindo faturas fechadas e parcelas futuras |
| Parcelamento | total ÷ n, com os centavos de diferença na última parcela (100 em 3x = 33,33 + 33,33 + 33,34) |
| Projeção dos próximos meses | mesmo cálculo do fim do mês, mês a mês, mais o restante do orçamento das categorias com limite (orçamento − já lançado), mostrado como linha própria |

Dinheiro como `Decimal` (exato) do banco à API. "Hoje" sempre no fuso de São Paulo.

## 4. Navegação: 5 áreas e um botão "+"

| Área | Conteúdo |
| --- | --- |
| **Início** | saldo total, disponível e previsto no fim do mês; receitas × despesas do mês contra o mês anterior; contas e cartões em resumo; gráfico de 6 meses; atrasados e próximos vencimentos; consumo do orçamento |
| **Lançamentos** | lista do mês com filtros (período, tipo, conta/cartão, categoria, situação) e busca; pagar em um toque; editar e excluir tudo; importar OFX; revisar categorias |
| **Contas** | *Contas e carteira*: saldo, extrato, transferência · *Cartões*: fatura atual, limite, faturas abertas/fechadas/pagas, pagar fatura, compras e parcelas · *Empréstimos*: parcelas, saldo devedor, simular e registrar quitação, ordem sugerida para quitar |
| **Planejamento** | *Orçamento*: limites por categoria e consumo, sugestão pela média · *Compromissos*: recorrentes e parcelamentos, quanto de cada mês já está comprometido, quando cada compromisso termina · *Metas*: progresso |
| **Relatórios** | receitas × despesas, despesas por categoria, evolução do saldo, por período (mês ou ano), exportar CSV |

- **Ajustes** (ícone no topo): categorias, regras, pessoas, planilha de importação, acesso (senha/Face ID), aparência.
- **Botão "+"** em todas as telas: um formulário só — Despesa | Receita | Transferência; valor, descrição (categoria
  sugerida), conta ou cartão, data, pago?; opções *Repetir* e *Parcelar*.
- Celular: barra inferior com as 5 áreas e o "+". Computador: menu lateral com as mesmas 5 áreas.

## 5. Arquitetura do código

```
app/
  main.py            app, acesso, rotas, arquivos estáticos
  config.py  db.py
  core/              money.py (Decimal), dates.py (hoje em São Paulo, meses), errors.py
  models.py          tabelas
  schemas/           entrada e saída da API (validação)
  services/          regras de negócio, sem HTTP: ledger, transfers, cards, series, loans,
                     budgets, goals, reports, dashboard, categorization, ofx_import, sheet_import
  api/               rotas finas: validam, chamam o serviço, devolvem
  integrations/      ofx.py, text.py, ai.py (reaproveitados)
migrations/          Alembic: versões do esquema e migração dos dados atuais
public/static/
  index.html  app.js (rotas)  api.js  format.js
  components/        Money, Lista, Folha, campos de formulário, seletor de mês, gráficos SVG
  pages/             inicio, lancamentos, contas, cartoes, emprestimos, planejamento, relatorios, ajustes
  styles/            tokens.css, base.css
tests/
```

- **Frontend com Preact + htm** (~15 KB, módulos ES, **sem etapa de build**: o deploy no Vercel continua igual).
  Componentes reutilizáveis em vez de HTML montado em strings.
- **Gráficos em SVG próprios** (barras, linha, rosca) no lugar do ECharts: de 1 MB para poucos KB.
- **Visual**: claro por padrão, escuro automático conforme o sistema, uma cor de destaque, fonte do sistema, números
  alinhados, sem gradientes nem vidro.
- **Consultas agregadas no banco** (somas por mês, categoria e conta), sem consulta dentro de laço.

## 6. Migração dos dados (preservar tudo)

0. **Antes do deploy**: criar um *branch* no Neon (cópia instantânea do banco) como backup.
1. O Alembic registra o esquema atual como versão base.
2. A versão 2 roda uma vez na subida, com trava para não rodar em paralelo:
   - pessoas, contas, regras, importações, orçamentos e passkeys: mantidos;
   - categorias: cada grupo vira categoria-pai; as de transferência viram o tipo transferência;
   - lançamentos: recebem tipo e situação "pago"; os de cartão ganham a fatura; pagamentos de fatura viram
     transferência ligada à fatura; parcelas de cartão do extrato geram as parcelas futuras pendentes;
   - previstos → recorrências e lançamentos: futuros e atrasados ficam pendentes; pulados não são criados; mês e
     valor alterados são respeitados; pago reconhecido pelo extrato passa a ser o próprio lançamento do extrato (sem
     duplicar); pago à mão vira lançamento pago, com o saldo inicial ajustado para que **o saldo atual de cada conta
     não mude**;
   - dívidas → empréstimos, com as parcelas futuras pendentes;
   - Cockpit e agrupamentos: conforme as decisões abaixo; as tabelas antigas viram `fin_legacy_*`.
3. Relatório de conferência gravado no banco: saldo de cada conta antes e depois (tem de ser igual), quantidade de
   lançamentos, total pendente por mês antes e depois.

A migração será testada com um banco no formato atual preenchido com dados sintéticos.

## 7. Testes (Etapa 5)

- **Cálculos**: dinheiro e datas (fim de mês, 29/02, fuso), saldos, transferência (soma zero), faturas (compra no dia
  do fechamento, vencimento antes/depois do fechamento, pagamento parcial e total, limite), parcelamento (centavos,
  edição em série), recorrência (geração, fim, "esta e as próximas"), empréstimo (valor presente, quitação), orçamento,
  metas.
- **Coerência**: os totais do Início, de Lançamentos e de Relatórios são iguais para o mesmo período.
- **Regressão**: os 3 erros confirmados na auditoria viram testes.
- **Migração**: banco no formato atual → novo, com saldos preservados.
- **API**: validações e mensagens de erro de cada rota.
- **Interface**: Playwright nos fluxos principais (novo lançamento, transferência, compra parcelada, pagar fatura,
  orçamento, meta), no celular e no computador.

## 8. Etapas seguintes

| Etapa | Entrega |
| --- | --- |
| 3. Reconstrução | modelos, serviços e API novos; migração de dados; nova interface |
| 4. Integração | todas as telas ligadas à API; remoção do código antigo |
| 5. Testes | suíte acima passando |
| 6. Finalização | revisão visual, README e instruções de deploy/migração |

Tudo no branch `claude/festive-keller-dnvylb`, com pull request em rascunho: nada chega à produção antes do seu merge.

## 9. Decisões para aprovar

1. **Cockpit** (cenários liga/desliga, frações de previstos, modelo de férias). Proposta: remover. A simulação de
   quitação continua em Empréstimos. Na migração, ações **ligadas** viram lançamentos pendentes (ou quitação
   programada); as desligadas ficam guardadas em `fin_legacy_*`.
2. **Agrupamentos** (ex.: salário líquido). Proposta: remover; subcategorias e relatórios por categoria cobrem o uso.
3. **Planilha .xlsx**. Proposta: manter, adaptada (abas Recorrentes, Lançamentos, Empréstimos, Orçamento; compras
   de cartão, inclusive parceladas, entram pela aba Lançamentos).
4. **Casal**. Proposta: manter só o titular de contas e cartões, com filtro por pessoa.
5. **Tecnologia e visual**. Proposta: backend continua em Python/FastAPI + Neon; frontend em Preact sem build; visual
   claro/escuro minimalista.

## 10. Como ficou (Etapas 3 a 6)

Decisões aprovadas como propostas. Ajustes feitos durante a reconstrução:

- **Previsto no fim do mês** desconta também o que ainda falta gastar do orçamento (sem isso, o número ficava
  otimista sempre que havia limite definido).
- **Limite usado** do cartão é calculado pelas faturas: compras lançadas e ainda não pagas, parcelas futuras
  inclusive, menos o que já foi pago de cada fatura.
- **Planilha**: a aba Cartões saiu; compras de cartão (e parceladas) entram pela aba Lançamentos, escolhendo o cartão
  como conta. As abas do modelo antigo continuam sendo lidas.
- **Pagos à mão antes do histórico**: na migração, um previsto marcado como pago à mão vira lançamento pago e o saldo
  inicial da conta é compensado, para o saldo de hoje não mudar.
- **Categorias frequentes** do formulário contam só lançamentos avulsos já feitos (recorrências e parcelas já se
  lançam sozinhas).

- **Extrato em CSV** (pedido depois da aprovação): para bancos sem OFX. O arquivo é lido com detecção automática do
  formato e conferido na tela (conta, linhas, colunas, sinais) antes de importar; depois segue o mesmo caminho do OFX.

Testes: 77 do backend (cálculos, importação de OFX, CSV e planilha, migração, API), que passam em SQLite e em
PostgreSQL, e 13 de interface em navegador (`tests/e2e`, Playwright), no computador e no celular.

## 11. Revisão visual e edição em tabela (depois da entrega)

Pedido: o visual da reconstrução ficou pior que o anterior; apagar a base inteira; excluir e editar fácil, como numa
tabela (ex.: aluguel de R$ 1.300 todo mês que muda num mês específico). Depois, seguir o estilo de um estudo de
caso de app de finanças pessoais (GROH, de Avelina Shadrina, no Behance) — só o visual e as funções reais: sem o
nome, o mascote, as ilustrações e os textos do projeto, e sem telas que não fazem nada.

- **Visual**: tipografia Khand (números e títulos) e Hind (texto), navy/roxo/verde-limão/laranja, cartões sem borda,
  botões em pílula, barra flutuante com o **+** no meio, cartão escuro do saldo, anel nas metas, medidor em
  meia-lua no orçamento, blocos coloridos e rosca nos relatórios. Claro e escuro. Calma em vez de alarme.
- **Mês a mês** (primeira aba do Planejamento): a planilha dos próximos 6 ou 12 meses, editável por célula — só
  aquele mês, dali em diante, excluir o mês, encerrar a série, marcar pago, lançar numa célula vazia. Os valores
  seguem as regras do livro-caixa (`ledger.update`/`delete` com alcance), e o saldo previsto é o da Projeção.
- **Excluir**: lixeira na linha, **Selecionar** vários e excluir (`POST /api/transactions/bulk-delete`).
- **Apagar todos os dados** (`GET/POST /api/reset`): mostra o que existe e só apaga com a palavra APAGAR.
- **Aviso a 75%** do limite da categoria no Início (com Dispensar) e no Orçamento (`dashboard.alertas_orcamento`).
- **Plano da meta**: opções de quanto guardar por mês e o prazo que cada uma dá, comparadas com a média do que sobrou
  nos últimos 3 meses (`GET /api/goals/capacity`).

Testes: 84 do backend (passam em SQLite e em PostgreSQL) e 17 de interface em navegador, incluindo o aluguel
alterado no Mês a mês, excluir vários, o aviso a 75%, a meta com plano e apagar todos os dados.
