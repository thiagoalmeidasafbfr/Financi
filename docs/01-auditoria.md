# Etapa 1 — Auditoria do Financi

Estado analisado: commit `7b3eeaa` (17/12/2026). Todo o código foi lido; os 59 testes passam; o desempenho e os erros
de cálculo citados abaixo foram medidos e reproduzidos com bases sintéticas (sem dados reais).

## 1. Visão geral

| Item | Situação atual |
| --- | --- |
| Backend | Python, FastAPI, SQLAlchemy 2, Pydantic 2 · ~4.800 linhas · ~75 endpoints |
| Banco | SQLite (local) e PostgreSQL/Neon (produção) · 16 tabelas `fin_*` |
| Frontend | SPA em JavaScript puro, sem build: `app.js` com 2.405 linhas, CSS com ~1.500 linhas, ECharts (1 MB) |
| Publicação | Vercel (função Python em São Paulo) + Neon |
| Extras | PWA instalável, senha por aparelho + Face ID (passkeys), categorização por regras e IA (Anthropic) |
| Testes | 59 testes de backend (todos passando); nenhum teste da interface |
| Histórico | 42 commits em ~6 semanas; o visual foi refeito 3 vezes e a página inicial foi redefinida várias vezes |

## 2. Inventário de funcionalidades

| Módulo | O que faz hoje | Avaliação |
| --- | --- | --- |
| Contas | Corrente, poupança, dinheiro, investimento e cartão; saldo = inicial + lançamentos; titular ou conjunta | Manter |
| Extrato (lançamentos) | Lista do mês, busca, filtro por conta, fila "Para revisar", categorização em massa, lançamento manual | Manter e completar: **não é possível editar valor, data, descrição nem conta** de um lançamento (a API só muda categoria e observação) |
| Importação OFX | Vários arquivos, reconhece a conta, ignora repetidos, alinha o saldo ao do banco, desfazer importação | Manter |
| Categorização automática | Regras aprendidas com as correções, palavras-chave padrão, IA para o resto | Manter |
| Lançamento rápido (+) | Despesa/receita; "já paguei" vira lançamento, "vou pagar" vira previsto; sugere a categoria | Manter, fundido num formulário único |
| Previstos | Mensais ou pontuais; mover, mudar valor, pular ou marcar pago por mês; atrasos; reconhecimento pelo extrato por texto | Reorganizar: viram lançamentos pendentes e recorrências |
| Orçamento | Limite por categoria (todo mês ou um mês); sugestão pela média | Manter |
| Planejamento → Mês | Entradas − fixas − cartões − dívidas − variáveis = sobra; atrasados; consumo do orçamento | Fundir com Orçamento/Compromissos |
| Planejamento → Fluxo | Tabela de 6 a 24 meses, colunas "em atraso" e "agora", saldo acumulado, edição por célula | Simplificar (projeção única) |
| Início | Comprometido por mês, indicadores, linha do tempo, receitas × despesas, tabela, alívios, vencimentos, categorias no tempo, cenários | Simplificar: hoje tem ~10 blocos |
| Gastos | Pago no mês × previsto, "falta pagar" com botão Pagar, por grupo, últimos 6 meses | Fundir em Lançamentos e Relatórios |
| Cockpit | Ações liga/desliga que somam ou substituem previstos (com frações de outros previstos, modelo de férias) e quitação simulada de dívidas | Decisão pendente (ver proposta) |
| Dívidas | Cartões (fatura, limite, parcelas futuras), empréstimos (saldo devedor a valor presente, juros restantes, quitar hoje), ordem avalanche/bola de neve | Manter, separando Cartões e Empréstimos |
| Agrupamentos | Soma informativa de linhas da tabela (ex.: salário líquido) | Decisão pendente (ver proposta) |
| Planilha .xlsx | Modelo e importação por seção (previstos, atrasos, dívidas, cartões, orçamento), modos adicionar/substituir | Manter, adaptada ao novo modelo |
| Pessoas (casal) | Titular em contas, dívidas e previstos; filtro global | Simplificar: titular da conta |
| Acesso e PWA | Senha salva no aparelho, Face ID, Basic para scripts; abre offline, avisa nova versão | Manter |

**Ausente** em relação ao escopo pedido: transferências entre contas de verdade, faturas com situação (aberta, fechada,
paga), compra parcelada lançada à mão, subcategorias reais, metas financeiras, relatório anual, data de vencimento
em lançamentos.

## 3. Telas e navegação

- **Duas navegações diferentes**: no computador, 8 itens (Início, Planejamento, Cockpit, Gastos, Dívidas, Extrato,
  Importações, Ajustes); no celular, 5 abas sem Extrato nem Importações, que só aparecem como links no fim de Gastos.
- **A mesma informação em várias telas, com regras diferentes**: o saldo projetado aparece no Início, no Fluxo, no
  Mês ("saldo acumulado") e no Cockpit; "o que falta pagar" aparece no Início, no Mês e em Gastos.
- **Edição espalhada**: um previsto pode ser alterado em 5 lugares (folha do previsto, ocorrência, célula do Fluxo,
  célula do Início, ação do Cockpit), cada um com opções próprias.
- **~20 folhas (modais)** diferentes, várias abertas a partir de outras folhas.

## 4. Banco de dados

```
Person ─┬─ Account ── Transaction ── Category (grupo = texto)
        │                 └─ ImportBatch
        ├─ Debt ─────────── Action (quitação)
        └─ Planned ── PlannedChange
Rule · Budget · Grouping ── GroupingMember · Action ── ActionLine · Passkey · Meta
```

Problemas estruturais:

1. **Dois mundos paralelos**: o realizado (`fin_transactions`) e o previsto (`fin_planned` + `fin_planned_changes`)
   só se ligam por um texto opcional (`match_pattern`, busca por trecho no mês). Pagar um previsto é só uma marcação:
   nenhuma conta é debitada.
2. **Transferência não existe como conceito**: é uma categoria do tipo "transferencia"; cada lado é um lançamento
   solto, sem ligação com o outro.
3. **Cartão sem fatura**: a fatura é recalculada a cada tela pelo dia de fechamento; não há fatura fechada ou paga.
   Parcelas futuras não são gravadas (saem da descrição "PARC 03/10" do extrato) e não há compra parcelada manual.
   A "fatura prevista" (categoria *Fatura de cartão*) convive com a fatura calculada: dois conceitos para a mesma coisa.
4. **Regras presas a textos**: os grupos "Dívidas" e "Cartões" (texto) mudam o comportamento da projeção; previstos são
   referenciados **pelo nome** no Cockpit, na edição pela tabela e nos agrupamentos — renomear um previsto quebra
   ações e agrupamentos sem aviso.
5. **Subcategoria** é só o campo de texto "grupo".
6. **Dinheiro em ponto flutuante**: as colunas são `Numeric(14,2)`, mas lidas como `float`, com `round(…, 2)`
   espalhado pelo código.
7. **Sem ferramenta de migração**: a subida faz `create_all` e acrescenta colunas novas; não há como renomear, mudar
   tipos, criar restrições ou transformar dados. As tabelas da versão anterior (`scenarios`, `accounts`,
   `transactions`…) continuam no banco sem uso.

## 5. Arquitetura e código

- **Camadas misturadas**: regra de negócio dentro das rotas (`routers/planned.py`, edição pela tabela);
  `spending.py` importa uma função de rota; `commitments.py` importa funções privadas de `services.py`, que tem
  668 linhas misturando consultas, projeção, tabela, agrupamentos e plano do mês.
- **Cinco cálculos diferentes do mesmo mês** (`month_view`, `month_plan`, `projection`, `commitments`, `spending`),
  cada um com suas regras de inclusão (pago, pulado, atrasado, grupos, média histórica, ações do Cockpit). Os números
  de telas diferentes não batem por construção.
- **Regras escondidas**: série mensal cadastrada com início no passado só conta a partir do mês do cadastro (com
  exceções forjando a data de criação); parcela de dívida é considerada paga quando a data passa, sem conferir
  pagamento; a projeção usa a média dos últimos 3 meses das categorias sem orçamento.
- **Código morto**: `/api/dashboard` e `/api/budget` não são usados pela interface.
- **Frontend monolítico**: um arquivo de 2.405 linhas, HTML montado em strings, estado global.
- **"Hoje" no fuso do servidor** (`date.today()` em 8 pontos): no Vercel o relógio é UTC, então das 21h à meia-noite
  (Brasília) o app já considera o dia seguinte — vencimentos e atrasos mudam antes da hora.

### Desempenho medido

Base sintética: 2 contas, 1.200 lançamentos, 31 previstos, 6 dívidas (SQLite local, sem rede).

| Tela (endpoint) | Consultas ao banco | Tempo local |
| --- | ---: | ---: |
| Gastos (`/api/spending`) | 3.354 | 1,9 s |
| Planejamento → Mês (`/api/plan`) | 778 | 0,5 s |
| Início (`/api/commitments`) | 498 | 0,3 s |
| Cockpit (`/api/cockpit`) | 410 | 0,2 s |
| Fluxo (`/api/projection`) | 396 | 0,2 s |
| Extrato (`/api/transactions`) | 2 | 0,01 s |

No Neon cada consulta tem custo de rede; telas com centenas ou milhares de consultas levam segundos. A causa é
consulta dentro de laço (ex.: uma busca no extrato por previsto e por mês).

## 6. Erros de cálculo confirmados

Reproduzidos com script (base sintética):

1. **Fatura fechada e não paga desaparece.** Cartão fecha dia 5 e vence dia 15; em 10/12, com R$ 1.000 na fatura
   fechada: o app mostra fatura atual R$ 0, limite usado R$ 0 e disponível R$ 5.000, e a projeção não desconta os
   R$ 1.000 que vencem no dia 15 (saldo inicial 3.000 em vez de 2.000).
2. **Previsto pago é contado duas vezes.** Aluguel previsto de R$ 2.000, sem "texto no extrato", pago por PIX: o saldo
   da conta já caiu e o aluguel continua pendente — fim do mês projetado em R$ −1.000 em vez de R$ 1.000.
3. **"Pago" não movimenta conta.** Marcar um previsto como pago não debita nenhuma conta: saldo e histórico ficam sem
   a saída.

Identificados na leitura (não reproduzidos): duas compras parceladas iguais no mesmo cartão (mesmo estabelecimento,
valor e número de parcelas) contam como uma só nas parcelas futuras; o erro de fuso descrito acima.

## 7. O que funciona bem e será reaproveitado

- Leitura de OFX (SGML e XML, codificações dos bancos brasileiros) e chave estável contra repetidos.
- Normalização de descrições e detecção de parcelas; regras de categorização com aprendizado; IA opcional.
- Cálculos de empréstimo: valor presente, quitação numa data, parcelas restantes de dívidas sem prazo.
- Acesso por senha + passkeys sem estado no servidor; conexão com o pooler do Neon.
- PWA (service worker, manifest, ícones).

## 8. Dependências

Todas as bibliotecas Python listadas são usadas. No frontend, o ECharts (1 MB) é desproporcional para gráficos de
barras e linhas simples. Falta uma ferramenta de migração de banco (Alembic).
