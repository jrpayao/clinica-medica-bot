// Roteiro MedBot — "a plataforma" (investidor/parceiro, ~5 min). Fonte: roteiro-plataforma.md.
// Legendas: no máximo 110 caracteres cada. Números por extenso na fala (TTS) e em algarismos na legenda.
export const CENAS = [
  {
    id: '01', nome: 'abertura', // cartaz c3
    falas: [{
      texto: 'No Brasil, a maioria das clínicas ainda agenda por telefone e mensagem, à mão. O MedBot é uma plataforma que atende o paciente com inteligência artificial, organiza a agenda e leva a consulta até o vídeo, com prontuário e receita, numa ferramenta só.',
      legendas: [
        'No Brasil, a maioria das clínicas ainda agenda por telefone e mensagem, à mão.',
        'O MedBot atende o paciente com inteligência artificial, organiza a agenda',
        'e leva a consulta até o vídeo, com prontuário e receita, numa ferramenta só.',
      ],
    }],
  },
  {
    id: '02', nome: 'plataforma',
    falas: [{
      texto: 'Tudo começa pela plataforma. Daqui cadastramos cada clínica cliente, definimos o plano e acompanhamos licenças, uso e o custo de inteligência artificial de cada uma. Um único servidor atende muitas clínicas, com os dados de cada uma separados.',
      legendas: [
        'Tudo começa pela plataforma.',
        'Daqui cadastramos cada clínica cliente, definimos o plano',
        'e acompanhamos licenças, uso e o custo de inteligência artificial de cada uma.',
        'Um único servidor atende muitas clínicas, com os dados de cada uma separados.',
      ],
    }],
  },
  {
    id: '03', nome: 'configuracao',
    falas: [{
      texto: 'Cada clínica monta o próprio espaço: profissionais, especialidades, convênios e planos aceitos, e os serviços que oferece. Até o vocabulário se ajusta, e o mesmo sistema serve a um consultório médico, a uma clínica odontológica ou de estética.',
      legendas: [
        'Cada clínica monta o próprio espaço: profissionais, especialidades,',
        'convênios e planos aceitos, e os serviços que oferece.',
        'Até o vocabulário se ajusta: o mesmo sistema serve a um consultório médico,',
        'a uma clínica odontológica ou de estética.',
      ],
    }],
  },
  {
    id: '04', nome: 'identidade',
    falas: [
      {
        texto: "A clínica envia o logotipo, a marca d'água e o rodapé,",
        legendas: ["A clínica envia o logotipo, a marca d'água e o rodapé,"],
      },
      {
        texto: 'e todas as receitas e atestados saem com a identidade dela.',
        legendas: ['e todas as receitas e atestados saem com a identidade dela.'],
      },
    ],
  },
  {
    id: '05', nome: 'chat', // portal /chat — a IA decide o número de perguntas: a fala 1 só termina com os horários na tela
    falas: [
      {
        texto: 'O paciente conversa com o assistente pelo site.',
        legendas: ['O paciente conversa com o assistente pelo site.'],
      },
      {
        texto: 'Conta o que está sentindo, e a inteligência artificial indica a especialidade e mostra os horários livres.',
        legendas: [
          'Conta o que está sentindo, e a inteligência artificial',
          'indica a especialidade e mostra os horários livres.',
        ],
      },
      {
        texto: 'Ele escolhe, confirma e recebe o protocolo, sem esperar ninguém atender o telefone. Se a consulta for online, já recebe o link da teleconsulta.',
        legendas: [
          'Ele escolhe, confirma e recebe o protocolo, sem esperar ninguém atender o telefone.',
          'Se a consulta for online, já recebe o link da teleconsulta.',
        ],
      },
    ],
  },
  {
    id: '06', nome: 'emergencia',
    falas: [{
      texto: 'Diante de sinais de emergência, o assistente não agenda: orienta ligar na hora para o SAMU, cento e noventa e dois.',
      legendas: [
        'Diante de sinais de emergência, o assistente não agenda:',
        'orienta ligar na hora para o SAMU, 192.',
      ],
    }],
  },
  {
    id: '07', nome: 'recepcao',
    falas: [
      {
        texto: 'Na recepção, a equipe acompanha a fila do dia e confirma as chegadas.',
        legendas: ['Na recepção, a equipe acompanha a fila do dia e confirma as chegadas.'],
      },
      {
        texto: 'Quando alguém cancela, a fila de espera oferece o horário ao próximo interessado pelo WhatsApp, e os lembretes automáticos ajudam a reduzir as faltas.',
        legendas: [
          'Quando alguém cancela, a fila de espera oferece o horário',
          'ao próximo interessado pelo WhatsApp,',
          'e os lembretes automáticos ajudam a reduzir as faltas.',
        ],
      },
    ],
  },
  {
    id: '08', nome: 'medico',
    falas: [
      {
        texto: 'O médico começa o dia já com o resumo da triagem de cada paciente.',
        legendas: ['O médico começa o dia já com o resumo da triagem de cada paciente.'],
      },
      {
        texto: 'Na teleconsulta, o vídeo é próprio, com a marca da clínica,',
        legendas: ['Na teleconsulta, o vídeo é próprio, com a marca da clínica,'],
      },
      {
        texto: 'e ao lado ficam o prontuário e a emissão de receita e atestado em PDF.',
        legendas: ['e ao lado ficam o prontuário e a emissão de receita e atestado em PDF.'],
      },
    ],
  },
  {
    id: '09', nome: 'paciente-tele',
    falas: [
      {
        texto: 'Para o paciente, basta o link: ele aceita o termo, aguarda na sala de espera',
        legendas: ['Para o paciente, basta o link: ele aceita o termo, aguarda na sala de espera'],
      },
      {
        texto: 'e entra quando o médico chega.',
        legendas: ['e entra quando o médico chega.'],
      },
      {
        texto: 'Ao sair, vê uma tela de encerramento que permite voltar à chamada se tiver saído sem querer.',
        legendas: ['Ao sair, vê uma tela de encerramento que permite voltar à chamada se tiver saído sem querer.'],
      },
    ],
  },
  {
    id: '10', nome: 'gestao',
    falas: [{
      texto: 'O gestor acompanha ocupação, faltas, canais de agendamento e a satisfação dos pacientes, medida automaticamente depois de cada consulta.',
      legendas: [
        'O gestor acompanha ocupação, faltas e canais de agendamento,',
        'e a satisfação dos pacientes, medida automaticamente depois de cada consulta.',
      ],
    }],
  },
  {
    id: '11', nome: 'confianca',
    falas: [{
      texto: 'Por trás, a operação é monitorada: tempo de resposta, custo de inteligência artificial por clínica e alerta de erros, sem expor dados de pacientes. O CPF aparece mascarado, e cada clínica enxerga apenas o que é dela.',
      legendas: [
        'Por trás, a operação é monitorada: tempo de resposta,',
        'custo de inteligência artificial por clínica e alerta de erros, sem expor dados de pacientes.',
        'O CPF aparece mascarado, e cada clínica enxerga apenas o que é dela.',
      ],
    }],
  },
  {
    id: '12', nome: 'encerramento', // cartaz c4
    falas: [{
      texto: 'O modelo é assinatura mensal por clínica, com custo de infraestrutura baixo e a mesma base pronta para outros segmentos. O próximo passo é colocar no ar com as primeiras clínicas. MedBot: atendimento inteligente, do primeiro contato à receita.',
      legendas: [
        'O modelo é assinatura mensal por clínica, com custo de infraestrutura baixo',
        'e a mesma base pronta para outros segmentos.',
        'O próximo passo é colocar no ar com as primeiras clínicas.',
        'MedBot: atendimento inteligente, do primeiro contato à receita.',
      ],
    }],
  },
]

// Termos que não devem aparecer na tela gravada (texto da página; iframes não entram).
export const PROIBIDAS = /ADMIN_GLOBAL|ADMIN_ESTABELECIMENTO|Documentos RAG|localhost|jitsi/i

export const TROCAS = [
  [/ADMIN_GLOBAL/g, 'Administrador'],
  [/ADMIN_ESTABELECIMENTO/g, 'Gestor da clínica'],
  [/Documentos RAG/g, 'Protocolos'],
  [/http:\/\/localhost:4200/g, 'https://paciente.medbot'],
]
