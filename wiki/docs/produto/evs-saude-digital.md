# EVS Saúde Digital (G32)

Esta página descreve a iniciativa EVS Saúde Digital, o grupo G32 do `TASK.md`: avaliação clínica sem horário marcado, em duas modalidades, dentro do MedBot. Serve a produto e a desenvolvedores para saber o que já está no código, o que falta e quais decisões estão abertas. A proposta completa está em `docs/evs-saude-digital.md` e as tasks em `TASK.md` (T174 a T186).

!!! warning "Premissa de segurança"
    Nada vai ao ar antes da validação no CRM-DF e da revisão jurídica. Por isso as modalidades nascem **desligadas** em cada unidade e só são ligadas por configuração. A IA só coleta e organiza; avaliação, diagnóstico e conduta são do médico.

## O que é

O EVS entra como uma unidade do MedBot, reaproveitando multiunidade, papéis, auditoria e billing de IA. Cada unidade pode ligar duas modalidades, cada uma com preço e prazo (SLA) próprios:

| Modalidade | Fluxo | Padrão (preço, prazo) |
|---|---|---|
| ASSINCRONA | Questionário adaptativo, IA organiza no prontuário, médico avalia dentro do prazo | R$ 99,90, 24 h |
| CHAT | Anamnese com IA, médico disponível agora, chat de texto em tempo real | R$ 149,90, 1 h |

Os valores padrão estão em `backend/app/services/caso_service.py` (constante `PADROES`). A triagem de risco vem antes do pagamento: emergência, ideação suicida, psicose, mania ou intoxicação geram orientação imediata e o caso não entra na fila.

## Estado da entrega

O `TASK.md` deste ramo ainda mostra G32 com 0/13 e todas as tasks como pendentes. O código e o `git log` mostram que parte da Fatia 1 já está feita.

| Task | Tema | Situação | Evidência |
|---|---|---|---|
| T174 | Modalidades por unidade e entidade "caso" | Feita no código | `backend/app/models/caso.py`, migration `8170cee1bf3a_g32_t174_modalidades_e_casos.py`, `backend/app/services/caso_service.py`, `backend/app/api/v1/endpoints/casos.py`, `backend/tests/unit/test_caso_service.py` |
| T175 | Triagem de risco ampliada antes do pagamento | Feita no código | Psicose e mania em `backend/app/services/ia/triagem.py`, testes em `backend/tests/unit/test_triagem_psicose_mania.py`, `triar_caso` em `caso_service.py`, endpoint de triagem do paciente |
| T176 | Escalas PHQ-9, GAD-7, ASRS, ISI | Pendente | nenhuma ocorrência de escalas em `backend/app` |
| T177 | Questionário adaptativo no portal | Pendente | sem tela nem endpoint de questionário |
| T178 | Resumo da anamnese com lacunas | Pendente | só existe o resumo de triagem do agendamento comum |
| T179 | Fila de casos do médico | Pendente | o endpoint de equipe só lê um caso por id |
| T180 | Gateway de pagamento | Pendente | o caso vai a `NA_FILA` por transição, sem gateway |
| T181 a T182 | Disponibilidade do médico e chat em tempo real | Pendente | sem código |
| T183 a T184 | Pedido de exames, controlados, "meus atendimentos" | Pendente | `documentos_pdf.py` só tem RECEITA e ATESTADO |
| T185 | Validação de CRM, repasses, indicadores | Pendente | sem código |
| T186 | Assinatura ICP-Brasil | Pendente | sem código |

Commits da branch `feature/evs-saude-digital` neste ramo: plano do G32, tabelas, service com máquina de estados e consentimento, API de modalidades e casos, serviço de triagem de risco, índice único de caso aberto e consentimento único, endpoint de triagem do paciente, e categorias PSICOSE e MANIA no detector.

!!! warning "Divergência"
    O `TASK.md` não marca T174 nem T175 como concluídas, apesar do código. T175 também está parcial frente ao texto da task: o caso bloqueado e a orientação existem, mas o item 9 do PHQ-9 depende das escalas (T176), que não existem.

## O que já funciona

A API de casos está registrada em `backend/app/api/v1/router.py`, sob a dependência de licença.

| Endpoint | Quem usa | O que faz |
|---|---|---|
| `GET /v1/modalidades` | equipe | Lista as duas modalidades da unidade (sem linha gravada, vale o padrão desligado) |
| `PUT /v1/modalidades/{modalidade}` | gestor e admin global | Liga, desliga e define preço, prazo e versão do termo |
| `GET /v1/casos/{id}` | equipe | Detalhe do caso, limitado à unidade do token |
| `GET /v1/paciente/modalidades` | paciente | Modalidades disponíveis |
| `POST /v1/paciente/casos` | paciente | Abre um caso (201), ou devolve o aberto (200); o preço e o prazo são copiados da configuração |
| `GET /v1/paciente/casos` e `/{id}` | paciente | Lista e detalhe dos próprios casos |
| `POST /v1/paciente/casos/{id}/triagem` | paciente | Triagem de risco única por caso; risco bloqueia |
| `POST /v1/paciente/casos/{id}/consentimento` | paciente | Aceite do termo vigente, com versão, data e IP |
| `POST /v1/paciente/casos/{id}/cancelar` | paciente | Cancela em TRIAGEM ou AGUARDANDO_PAGAMENTO |

Regras que o código impõe em `caso_service.py`:

- Modalidade desligada recusa a abertura do caso.
- Um paciente tem no máximo um caso aberto por unidade e modalidade (índice único parcial no banco; a corrida entre duas requisições devolve o caso existente).
- `primeira_avaliacao` é verdadeiro quando o paciente nunca teve consulta realizada nem caso concluído na unidade.
- A triagem usa sinais marcados pelo paciente (ideação suicida, alucinações, agitação sem dormir, intoxicação, emergência física) e, na falta deles, o detector de texto da queixa. Qualquer risco leva a `BLOQUEADO_RISCO` com `alerta_risco`.
- O consentimento só é aceito em TRIAGEM, depois da triagem aprovada, e uma única vez.
- Ir para `AGUARDANDO_PAGAMENTO` exige triagem aprovada e consentimento; `EM_AVALIACAO` exige profissional; `ENCERRADO_SEM_CONDUTA` exige motivo.
- Ao entrar em `NA_FILA`, o sistema grava `pago_em` e calcula `prazo_em` somando o prazo da modalidade.
- Toda transição passa por `transicionar` e deixa linha em `caso_status_historico`.

## Máquina de estados do caso

Extraída da tabela `TRANSICOES` em `backend/app/services/caso_service.py`.

```mermaid
stateDiagram-v2
    [*] --> TRIAGEM
    TRIAGEM --> AGUARDANDO_PAGAMENTO: triagem aprovada e consentimento
    TRIAGEM --> BLOQUEADO_RISCO: sinal de risco
    TRIAGEM --> CANCELADO
    AGUARDANDO_PAGAMENTO --> NA_FILA: pagamento confirmado
    AGUARDANDO_PAGAMENTO --> CANCELADO
    NA_FILA --> EM_AVALIACAO: médico assume
    NA_FILA --> CANCELADO
    EM_AVALIACAO --> AGUARDANDO_PACIENTE: pede complemento
    AGUARDANDO_PACIENTE --> EM_AVALIACAO: paciente responde
    EM_AVALIACAO --> CONCLUIDO
    EM_AVALIACAO --> ENCERRADO_SEM_CONDUTA: motivo obrigatório
    EM_AVALIACAO --> CONVERTIDO: chat, vídeo ou presencial
    BLOQUEADO_RISCO --> [*]
    CANCELADO --> [*]
    CONCLUIDO --> [*]
    ENCERRADO_SEM_CONDUTA --> [*]
    CONVERTIDO --> [*]
```

Os rótulos das setas descrevem a intenção; o código só valida a origem e o destino e as exigências listadas acima.

!!! warning "Divergência"
    A task T174 e `docs/evs-saude-digital.md` listam nove status. O código tem dez: acrescenta `CANCELADO`, o paciente o aciona em TRIAGEM ou AGUARDANDO_PAGAMENTO pela API; a tabela de transições também o permite a partir de NA_FILA.

## O que falta, por fatia

1. **Base do caso (T174 a T176):** falta só a pontuação das escalas.
2. **Assíncrona de ponta a ponta (T177 a T179):** questionário no portal, resumo com lacunas e fila do médico. O pagamento seria confirmado manualmente pela recepção no piloto.
3. **Pagamento (T180):** gateway com PIX e cartão, webhook idempotente e reembolso.
4. **Chat síncrono (T181, T182):** disponibilidade do médico, roteamento e chat gravado no prontuário, com migração para vídeo.
5. **Documentos e portal (T183, T184):** pedido de exames, bloqueio de controlados sem assinatura, "meus atendimentos".
6. **Administração (T185):** validação de CRM, repasses, indicadores por modalidade.
7. **Assinatura ICP-Brasil (T186).**

## Decisões em aberto

| Decisão | Recomendação do documento |
|---|---|
| Gateway de pagamento | Asaas ou Mercado Pago |
| Provedor de assinatura ICP-Brasil | Escolher na fatia 7 |
| Licença da escala ISI | Confirmar antes de usar (PHQ-9 e GAD-7 são de uso livre) |
| Validação CRM-DF e revisão jurídica | Fora do código; modalidades desligadas até lá |

Ver também [IA, chat e triagem](../arquitetura/ia.md) e [Emergência e segurança do paciente](../seguranca/emergencia.md).
