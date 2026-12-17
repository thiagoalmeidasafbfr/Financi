// Lições do Aprender: textos curtos e originais sobre o dia a dia do dinheiro, cada um com o que levar e uma ação no app.
// Conteúdo educativo e geral — não é recomendação de investimento nem aconselhamento financeiro individual.

export const TOPICS = [
  ["orcamento", "Orçamento", "Enxergar e planejar o mês"],
  ["guardar", "Guardar dinheiro", "Reserva, metas e o hábito de poupar"],
  ["dividas", "Cartão e dívidas", "Fatura, juros e como sair do vermelho"],
  ["habitos", "Hábitos", "Pequenas rotinas que mantêm o controle"],
];

export const LESSONS = [
  {
    id: "para-onde-vai", topic: "orcamento", minutes: 3, title: "Para onde vai o seu dinheiro",
    intro: "Antes de cortar qualquer coisa, vale saber para onde o dinheiro está indo. Sem esse retrato, todo plano é chute.",
    sections: [
      ["Comece registrando, não cortando", "Durante um mês, registre tudo o que entra e sai — inclusive o café e o Pix pequeno. Não tente mudar nada ainda: o objetivo é enxergar. Importar o extrato do banco e a fatura do cartão poupa trabalho e evita esquecimentos."],
      ["Agrupe em poucas categorias", "Moradia, alimentação, transporte, saúde, lazer, compras e contas fixas já explicam quase tudo. Categorias demais viram trabalho, e o que dá trabalho ninguém mantém."],
      ["Olhe as três maiores", "Em quase todo orçamento, três categorias somam mais da metade dos gastos. É nelas que pequenas mudanças fazem diferença: gastar 10% menos no mercado costuma valer mais do que cortar o cafezinho."],
    ],
    takeaway: "Primeiro enxergar, depois decidir. Um mês de registros honestos vale mais que qualquer planilha perfeita.",
    action: { label: "Importar o extrato do último mês", href: "#/ajustes/importar" },
  },
  {
    id: "regra-50-30-20", topic: "orcamento", minutes: 3, title: "A regra 50/30/20",
    intro: "Uma forma simples de dividir a renda líquida — o que de fato cai na conta — em três partes.",
    sections: [
      ["Como funciona", "Até 50% para necessidades: moradia, contas da casa, mercado, transporte, saúde e escola. Até 30% para desejos: restaurantes, viagens, assinaturas e compras. Pelo menos 20% para o futuro: reserva de emergência, metas, investimentos e quitar dívidas além do mínimo."],
      ["É um ponto de partida, não uma lei", "Em cidades com aluguel caro, as necessidades podem passar de 50% — e tudo bem, desde que você saiba disso e ajuste as outras partes. O valor da regra está em dar um número de referência para comparar."],
      ["Como olhar no Financi", "Na Visão geral de Relatórios, a taxa de poupança mostra quanto do que entrou sobrou no período. Compare com os 20% e veja, em Para onde foi, quanto levam as categorias de necessidade."],
    ],
    takeaway: "Necessidades, desejos e futuro: saber quanto vai para cada parte já muda as escolhas do mês.",
    action: { label: "Ver a taxa de poupança do mês", href: "#/relatorios?view=geral" },
  },
  {
    id: "montar-orcamento", topic: "orcamento", minutes: 3, title: "Um orçamento que você consegue seguir",
    intro: "Orçamento bom é o que sobrevive ao dia 20. O segredo é começar pequeno e realista.",
    sections: [
      ["Comece pelo histórico", "Use a média dos últimos três meses de cada categoria como primeiro limite. Um limite muito abaixo do que você gasta de verdade só gera frustração."],
      ["Limite só no que varia", "Contas fixas, como aluguel, escola e internet, não precisam de limite: elas já têm valor. Coloque limite onde a decisão é sua — mercado, restaurantes, compras e lazer."],
      ["Revise uma vez por mês", "No fim do mês, compare o limite com o gasto. Suba o que era irreal e baixe o que sobrou com folga. Em três meses o orçamento fica com a sua cara."],
      ["Deixe os avisos trabalharem", "Quando uma categoria chega a 75% do limite, o Financi avisa quanto resta e quantos dias faltam — tempo de ajustar sem susto."],
    ],
    takeaway: "Limites baseados no seu histórico, só nas categorias que variam, revisados todo mês.",
    action: { label: "Definir os limites do mês", href: "#/planejamento/orcamento" },
  },
  {
    id: "gastos-invisiveis", topic: "orcamento", minutes: 2, title: "Assinaturas e gastos invisíveis",
    intro: "Valores pequenos que se repetem todo mês passam despercebidos — e, somados, pesam.",
    sections: [
      ["O efeito da repetição", "Uma assinatura de R$ 39,90 parece pouco, mas são quase R$ 480 por ano. Quatro serviços assim passam de R$ 1.900."],
      ["Faça a lista", "Reúna tudo o que se repete: streaming, aplicativos, academia, plano de celular, seguros, anuidade do cartão. Para cada item, pergunte: usei no último mês? Assinaria de novo hoje?"],
      ["Negocie antes de cancelar", "Plano de celular, internet e anuidade costumam ter desconto para quem pede. Uma ligação pode render mais que um corte."],
    ],
    takeaway: "Tudo o que se repete merece uma revisão por ano. O que você não usa, cancele.",
    action: { label: "Revisar as recorrências", href: "#/planejamento/compromissos" },
  },
  {
    id: "reserva-de-emergencia", topic: "guardar", minutes: 3, title: "Reserva de emergência",
    intro: "É o dinheiro que separa um imprevisto de uma dívida.",
    sections: [
      ["Quanto guardar", "A referência mais comum é de 3 a 6 meses dos seus custos essenciais — não da renda. Quem tem renda variável ou trabalha por conta própria costuma mirar mais alto, perto de 6 a 12 meses."],
      ["Onde deixar", "A reserva precisa render pelo menos a inflação, estar disponível no mesmo dia e não oscilar. Opções comuns são o Tesouro Selic, CDBs com liquidez diária de bancos sólidos (cobertos pelo FGC até R$ 250 mil por CPF em cada instituição) e contas remuneradas. Ações e fundos que sobem e descem não servem para isso."],
      ["Comece com uma meta menor", "Seis meses de custos assusta. Comece com um mês, depois três. Cada etapa já protege de um imprevisto comum, como um conserto no carro ou uma consulta."],
    ],
    takeaway: "Guarde de 3 a 6 meses de custos essenciais num lugar seguro, que rende e pode ser sacado no mesmo dia.",
    action: { label: "Criar a meta Reserva de emergência", goal: "Reserva de emergência" },
  },
  {
    id: "metas-em-passos", topic: "guardar", minutes: 2, title: "Metas em passos pequenos",
    intro: "Uma meta grande vira possível quando cabe no mês.",
    sections: [
      ["Valor, prazo e parcela", "Defina quanto e até quando. Divida o que falta pelos meses até o prazo: esse é o valor a guardar por mês. Se não couber, estique o prazo ou diminua a meta — melhor uma meta real do que uma abandonada."],
      ["Poucas metas por vez", "Dividir o pouco que sobra entre muitas metas faz todas andarem devagar. Priorize a reserva de emergência e depois uma ou duas metas de cada vez."],
      ["Comemore os marcos", "Um quarto, metade, três quartos. Acompanhar o progresso dá ânimo para continuar."],
    ],
    takeaway: "Meta boa tem valor, prazo e uma parcela mensal que cabe no seu orçamento.",
    action: { label: "Criar uma meta", goal: "" },
  },
  {
    id: "pague-se-primeiro", topic: "guardar", minutes: 2, title: "Pague-se primeiro",
    intro: "Guardar o que sobra no fim do mês quase nunca funciona: o mês sempre acha onde gastar.",
    sections: [
      ["Inverta a ordem", "No dia em que o salário cai, separe o valor das metas antes das outras contas. O que fica é o que você tem para viver no mês."],
      ["Automatize", "Uma transferência ou aplicação programada para o dia do pagamento tira a decisão da frente. Se 20% parecer muito, comece com 5% e aumente a cada aumento de renda."],
      ["Trate como conta fixa", "Lance o valor guardado como recorrente no Financi: ele aparece no mês a mês como qualquer conta e você enxerga o compromisso."],
    ],
    takeaway: "Separe o dinheiro das metas no dia do pagamento, de forma automática.",
    action: { label: "Ver minhas metas", href: "#/planejamento/metas" },
  },
  {
    id: "fatura-do-cartao", topic: "dividas", minutes: 3, title: "Como funciona a fatura do cartão",
    intro: "Fechamento, vencimento e melhor dia de compra: entender as datas evita surpresas.",
    sections: [
      ["Fechamento e vencimento", "A fatura junta as compras de um período e fecha alguns dias antes do vencimento. O que você compra depois do fechamento só entra na fatura seguinte."],
      ["O melhor dia de compra", "É logo depois do fechamento: a compra só será cobrada no vencimento da próxima fatura, até uns 40 dias depois. Útil para uma compra grande planejada; perigoso se virar hábito de empurrar."],
      ["Pague o total", "Pagar menos que o total aciona o rotativo, um dos créditos mais caros do país. Se não der para pagar tudo, compare o custo efetivo total (CET) do parcelamento da fatura com outras opções antes de decidir."],
      ["Parcelas ocupam o futuro", "Cada compra parcelada pega um pedaço das próximas faturas. No Financi, as parcelas aparecem nos meses seguintes: olhe o mês a mês antes de parcelar algo novo."],
    ],
    takeaway: "Saiba o dia do fechamento, pague sempre o total e olhe as próximas faturas antes de parcelar.",
    action: { label: "Ver meus cartões", href: "#/contas/cartoes" },
  },
  {
    id: "rotativo-e-minimo", topic: "dividas", minutes: 2, title: "Rotativo e pagamento mínimo",
    intro: "Pagar o mínimo da fatura resolve o mês, mas sai caro.",
    sections: [
      ["O que acontece", "O valor não pago vira dívida no rotativo, com juros altos e IOF sobre o saldo. No mês seguinte, a fatura traz essa dívida com juros mais as compras novas."],
      ["O teto que vale desde 2024", "Desde janeiro de 2024, juros e encargos do rotativo e do parcelamento da fatura não podem passar do valor original da dívida. Ajuda, mas continua caro: uma dívida de R$ 1.000 ainda pode chegar perto de R$ 2.000."],
      ["Como sair", "Pare de usar o cartão enquanto paga a dívida. Se conseguir trocar por um crédito com CET menor, como consignado ou empréstimo pessoal, troque, e coloque essa dívida no topo do seu plano."],
    ],
    takeaway: "O mínimo é para emergência, não para rotina. Caiu no rotativo? Troque por uma dívida mais barata e deixe o cartão de lado até quitar.",
    action: { label: "Ver dívidas e simular a quitação", href: "#/contas/emprestimos" },
  },
  {
    id: "parcelado-sem-juros", topic: "dividas", minutes: 2, title: "Parcelado sem juros: o acúmulo",
    intro: "Sem juros não quer dizer sem peso no orçamento.",
    sections: [
      ["Cada parcela é uma conta fixa", "Três compras em 10 vezes viram três contas fixas por quase um ano. Somadas, elas reduzem o espaço para imprevistos e metas."],
      ["Pergunte pelo desconto à vista", "Muitas lojas dão desconto no Pix ou à vista. Se o desconto for maior que o rendimento do dinheiro no período das parcelas, pagar à vista sai mais barato."],
      ["Tenha um teto", "Defina um limite para o total de parcelas por mês — por exemplo, 10% da renda — e só parcele algo novo quando houver espaço."],
    ],
    takeaway: "Some as parcelas que já existem antes de parcelar mais uma, e pergunte sempre pelo desconto à vista.",
    action: { label: "Ver recorrentes e parcelas", href: "#/planejamento/compromissos" },
  },
  {
    id: "avalanche-ou-bola-de-neve", topic: "dividas", minutes: 3, title: "Avalanche ou bola de neve",
    intro: "Com mais de uma dívida, a ordem em que você paga muda o total de juros — e o ânimo.",
    sections: [
      ["O básico", "Pague o mínimo de todas para não atrasar nenhuma e coloque todo o dinheiro extra em uma só. Quando ela acabar, o valor que ia para ela passa para a próxima."],
      ["Avalanche: a mais cara primeiro", "Priorize a dívida com a maior taxa de juros. É o caminho que paga menos juros no total."],
      ["Bola de neve: a menor primeiro", "Priorize a de menor saldo. Você quita uma dívida mais rápido e ganha motivação para seguir — bom para quem já desistiu de planos antes."],
      ["Antes de escolher", "Veja se dá para trocar dívidas caras, como rotativo e cheque especial, por uma mais barata. Renegociar também conta: bancos costumam oferecer acordos com desconto."],
    ],
    takeaway: "Mínimo em todas, extra em uma. A avalanche economiza mais; a bola de neve motiva mais.",
    action: { label: "Simular a quitação das dívidas", href: "#/contas/emprestimos" },
  },
  {
    id: "check-in-semanal", topic: "habitos", minutes: 2, title: "O check-in de 10 minutos",
    intro: "Dez minutos por semana mantêm o controle sem virar obsessão.",
    sections: [
      ["Um roteiro curto", "Lance ou importe o que faltou. Confira os pendentes e atrasados. Veja a semana na Visão geral: o que subiu e o que caiu. Olhe os limites que passaram de 75%."],
      ["Mesmo dia, mesma hora", "Escolha um momento fixo, como domingo à noite. Hábito com hora marcada dura mais."],
      ["Sem culpa", "O objetivo é enxergar e ajustar, não se punir. Uma semana fora do plano é informação para a próxima."],
    ],
    takeaway: "Um momento fixo por semana para registrar, conferir e ajustar.",
    action: { label: "Ver a minha semana", href: "#/relatorios?view=geral&per=semana" },
  },
  {
    id: "compras-por-impulso", topic: "habitos", minutes: 2, title: "Compras por impulso e fim de semana",
    intro: "Boa parte do gasto que surpreende no fim do mês vem de decisões rápidas.",
    sections: [
      ["A regra das 24 horas", "Para compras fora dos planos acima de um valor que você define — R$ 100, por exemplo —, espere um dia. Se ainda fizer sentido amanhã, compre sem culpa."],
      ["Um valor para o fim de semana", "Combine quanto pode gastar no sábado e no domingo, sozinho ou com quem divide as contas. Ter um número evita o “só dessa vez” repetido."],
      ["Atrito do lado certo", "Não deixe cartão salvo em aplicativos de compra e desligue a compra com um toque. Deixe fácil o que ajuda (guardar) e difícil o que atrapalha (gastar por impulso)."],
    ],
    takeaway: "Espere 24 horas antes de comprar o que não estava nos planos e combine um valor para o fim de semana.",
    action: { label: "Definir um limite para lazer", href: "#/planejamento/orcamento" },
  },
];

export const lessonById = (id) => LESSONS.find((l) => l.id === id);

// lidas ficam no aparelho
const READ_KEY = "financi-licoes-lidas";
export const readLessons = () => { try { return JSON.parse(localStorage.getItem(READ_KEY)) || []; } catch { return []; } };
export function markRead(id) {
  const all = readLessons();
  if (!all.includes(id)) {
    try { localStorage.setItem(READ_KEY, JSON.stringify([...all, id])); } catch { /* navegação privada */ }
  }
}
