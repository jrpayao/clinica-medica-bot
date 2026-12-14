# Tarefas agendadas

Esta página descreve o Celery do MedBot: o app, o cronograma do beat, o que cada tarefa faz, como evita enviar a mesma mensagem duas vezes e como lida com fusos horários. É para quem opera o worker ou altera um job.

## Como roda

- **App.** `backend/app/workers/celery_app.py` cria o `Celery("medbot")` com Redis como broker e como backend de resultados, serialização JSON. O módulo lista em `include` todos os módulos de tarefas; sem isso o worker sobe sem conhecer as tasks e o beat agenda nomes que ninguém executa.
- **Processos.** Dois contêineres da mesma imagem da API: um **worker** (executa) e um **beat** (agenda). O `HEALTHCHECK` do Dockerfile serve só a API; nos contêineres do Celery deve ser desligado ou o comando trocado.
- **Execução de cada tarefa.** `backend/app/workers/base.py` (`executar`) roda a rotina assíncrona em um event loop novo, abrindo engine próprio (sem pool, `NullPool`) e cliente Redis próprio, e confirma a transação no fim. Isso evita reaproveitar conexões presas ao loop de outra execução.
- **Erros.** O worker liga o envio ao GlitchTip com `erros.iniciar("worker")` ([Observabilidade](observabilidade.md)).
- **Validação de configuração.** Só a API valida a `SECRET_KEY` no startup; confira que worker e beat usam a mesma chave (`docs/deploy-configuracao.md`).

## Cronograma

| Nome no beat | Tarefa Celery | Frequência | O que faz |
|---|---|---|---|
| `slots-reservados` | `app.workers.slot_cleanup.limpar_slots_reservados` | 3 min | Devolve a `DISPONIVEL` slots `RESERVADO` há mais de 35 min e sem atendimento ativo |
| `fila-espera` | `processar_fila_espera` | 5 min | Vence ofertas sem resposta e oferece horários livres a quem aguarda |
| `reagendamento-expirar` | `expirar_ofertas_reagendamento` | 5 min | Ofertas de reagendamento sem resposta há mais de 30 min viram pendência da recepção |
| `resumo-triagem-profissional` | `enviar_resumos_triagem` | 15 min | Envia ao profissional o resumo de triagem 30 min antes do atendimento |
| `avaliacoes` | `solicitar_avaliacoes` | 1 h | Pede nota a quem foi atendido entre 24 h e 72 h atrás |
| `verificar-billing-diario` | `verificar_billing_diario` | 10 min | Compara o custo de IA do dia com os limites |
| `lembretes-d1` | `enviar_lembretes_d1` | 1 h | Lembrete de consulta no dia seguinte |
| `lembretes-h2` | `enviar_lembretes_h2` | 30 min | Lembrete de consulta nas próximas 2 horas |

!!! note "Tarefa removida"
    `limpar_slots_expirados` saiu do cronograma: cancelava todo atendimento `AGENDADA` com mais de 10 minutos, ou seja, qualquer agendamento ainda não confirmado pela recepção. O comentário no `celery_app.py` registra o motivo.

## Detalhes por tarefa

### Lembretes D-1 e H-2 (`backend/app/workers/lembretes.py`)

- **Quem recebe.** Atendimentos `AGENDADA` ou `CONFIRMADA` que ainda não têm o marcador do lembrete. Cancelados, realizados e faltas não recebem.
- **Janela D-1.** O slot é do dia seguinte **no relógio da unidade** e a hora local da unidade está na faixa `LEMBRETE_D1_HORA_INICIO` a `LEMBRETE_D1_HORA_FIM` (padrão 9h às 20h, fim exclusivo). A primeira rodada dentro da faixa envia o que ficou pendente.
- **Janela H-2.** O início do atendimento cai nas próximas 2 horas e a hora local está entre 7h e 22h (o H-2 não sai de madrugada, porque o D-1 já avisou).
- **Canais.** WhatsApp e e-mail; falha em um não impede o outro. Conta como enviado se ao menos um canal entregou.
- **Busca em duas etapas.** O SQL é folgado (dia UTC de -1 a +2 dias) e o corte exato usa o fuso de cada unidade.

### Fila de espera

`processar_fila` primeiro vence ofertas (`PRAZO_RESPOSTA_MIN` = 30 min; `MAX_TENTATIVAS` = 2 ofertas sem resposta tiram a pessoa da fila). Depois, em ordem de chegada, toma o horário livre de forma atômica como `RESERVADO` (`tomar_slot`), envia a oferta pelo WhatsApp e registra a pendência no Redis por 30 min. Se o envio falha, o horário volta a `DISPONIVEL`.

### Reagendamento, avaliações e resumo ao médico

Servem os fluxos descritos em [WhatsApp e notificações](mensageria.md). O resumo ao profissional usa a janela de 30 minutos (`ANTECEDENCIA_MIN`) e só envia atendimentos com `triagem_resumo`.

### Alerta de custo de IA (`backend/app/workers/billing_alert.py`)

A cada 10 minutos, `avaliar_custo_diario` lê os limites efetivos (padrão do ambiente sobreposto pelo que o `ADMIN_GLOBAL` gravou em `configuracoes_plataforma`) e compara com o custo do dia. A partir do percentual de alerta (`ALERT_THRESHOLD_PCT`, padrão 80) gera nível `warning`; a partir de 100%, `critical`.

!!! warning "Divergência"
    O resultado do alerta traz `acao = "notificar_admin"`, mas o job apenas **registra no log** (`billing_alerta_disparado`, `billing_limite_atingido`). Não há envio de e-mail ou mensagem. O README de `infra/observabilidade` também diz que o painel mostra, mas ainda não avisa.

## Idempotência

| Job | Marcador ou proteção |
|---|---|
| Lembretes | Colunas `atendimentos.lembrete_d1_enviado_em` e `lembrete_h2_enviado_em`. O marcador é gravado com `UPDATE ... WHERE marcador IS NULL` e confirmado **antes** do envio: execução concorrente não repete. Se nenhum canal entregou, o marcador é desfeito para a próxima rodada tentar de novo |
| Resumo ao médico | `atendimentos.resumo_enviado_em`, preenchido só se algum canal entregou |
| Avaliação | `atendimentos.avaliacao_solicitada_em`, mais a checagem de avaliação já existente e de pendência em aberto para o número |
| Fila de espera | Status da entrada (`AGUARDANDO`, `NOTIFICADO`, ...), tentativas e `UPDATE` condicional do slot |
| Slots reservados | Um único `UPDATE` condicional, seguro contra corrida com quem está aceitando a oferta; nunca solta horário que tem atendimento ativo |
| Reagendamento | Só ofertas `PENDENTE` com envio vencido mudam para `EXPIRADA` |

## Fusos horários

- `celery_app.py` define `timezone="America/Sao_Paulo"` com `enable_utc=True`. O cronograma usa intervalos em segundos, então o fuso do Celery não altera o disparo.
- Slots guardam data e hora **locais** da unidade (`DATE` e `TIME` sem fuso). Os jobs nunca comparam com o relógio do servidor, que em produção roda em UTC: convertem o instante atual para o fuso da unidade (`estabelecimentos.timezone`, via `backend/app/core/tempo.py`) antes de decidir.
- `APP_TIMEZONE` é só o padrão quando a unidade não tem fuso válido.

!!! warning "Divergência"
    O fuso do Celery está fixo no código (`America/Sao_Paulo`), e não lê `APP_TIMEZONE`. Hoje não tem efeito prático porque nenhum agendamento do beat é do tipo `crontab`; se algum for criado, o fuso fixo passa a valer.
