# Funcionalidades

Catálogo do que o MedBot faz hoje, agrupado por área. Cada linha traz uma descrição de uma frase e o local principal do código (caminhos relativos à raiz do repositório). Serve para localizar rapidamente onde uma funcionalidade vive. O que ainda não foi construído está em [EVS Saúde Digital](evs-saude-digital.md) e no [Histórico](historico.md).

## Chat e triagem com IA

| Funcionalidade | Descrição | Código |
|---|---|---|
| Chat de agendamento | Conversa por WebSocket guiada por máquina de estados: dados, triagem, convênio, especialidade, horário, confirmação | `backend/app/services/ia/chat_service.py`, `backend/app/services/ia/state_machine.py`, `backend/app/api/v1/endpoints/chat.py` |
| Roteamento de modelos | Escolhe o modelo por tarefa (saudação e coleta, triagem clínica, intenção) | `backend/app/services/ia/router.py`, `backend/app/services/ia/intent_classifier.py` |
| Detecção de emergência | Padrões auditáveis (inclui intoxicação, ideação suicida, psicose e mania) que respondem com SAMU 192 e bloqueiam o agendamento | `backend/app/services/ia/triagem.py` |
| Sugestão de especialidade | Indica a especialidade e apresenta horários livres | `backend/app/services/ia/sugestao.py` |
| RAG de protocolos | Recuperação de protocolos clínicos no Qdrant, isolada por unidade | `backend/app/services/ia/rag.py`, `backend/app/api/v1/endpoints/rag.py` |
| Resumo de triagem | Resumo de até 200 palavras gravado no agendamento, sem diagnóstico | `backend/app/services/ia/resumo_triagem.py`, `backend/app/workers/resumo_medico.py` |
| Histórico clínico | Reconhece o paciente que volta e mostra triagens anteriores ao profissional | `backend/app/models/sessao_historico.py`, `backend/app/services/historico_service.py` |
| Robustez do fluxo | Validações de saída do modelo, limites do chat e contingência quando a IA falha | `backend/app/services/ia/robustez.py`, `backend/app/services/ia/limites_chat.py` |

## Agenda e recepção

| Funcionalidade | Descrição | Código |
|---|---|---|
| Agenda e horários | Slots por profissional, disponibilidade com filtro por convênio, reserva atômica com validade | `backend/app/services/agenda_service.py`, `backend/app/services/slot_reserva.py`, `backend/app/api/v1/endpoints/agenda.py` |
| Painel da recepção | Contadores por etapa, fila do dia, check-in e avanço de status com histórico | `backend/app/services/recepcao_service.py`, `frontend-admin/src/app/features/recepcao` |
| Lista de espera | Oferta automática de horário liberado ao primeiro da fila, com prazo de 30 minutos | `backend/app/services/fila_espera_service.py`, `backend/app/workers/fila_espera.py`, `frontend-admin/src/app/features/fila-espera` |
| Reagendamento | Até três horários numerados quando a unidade ou o profissional cancela | `backend/app/services/reagendamento_service.py`, `backend/app/workers/reagendamento.py` |
| Convênios e planos | Cadastro por unidade e carteirinha do cliente | `backend/app/services/convenio_service.py`, `frontend-admin/src/app/features/convenios` |
| Catálogo e vocabulário | Tipos de atendimento com preço e rótulos configuráveis por unidade | `backend/app/services/tipo_atendimento_service.py`, `frontend-admin/src/app/features/catalogo`, `frontend-admin/src/app/features/vocabulario` |
| Clientes e profissionais | Cadastros, vínculo do médico à agenda, profissional em várias unidades | `backend/app/services/cliente_service.py`, `backend/app/services/profissional_service.py` |

## Atendimento clínico e telemedicina

| Funcionalidade | Descrição | Código |
|---|---|---|
| Painel do médico | Agenda e pacientes próprios, iniciar e concluir atendimento, troca de unidade | `backend/app/services/painel_profissional_service.py`, `backend/app/api/v1/endpoints/painel_profissional.py` |
| Teleconsulta | Sala Jitsi própria, link tokenizado, consentimento e sinal de presença do paciente | `backend/app/services/telemedicina_service.py`, `backend/app/models/teleconsulta.py`, `infra/jitsi` |
| Marca na sala de vídeo | Identidade da plataforma e logo da unidade na sala | `backend/app/services/marca_sala_service.py` |
| Registro do atendimento | Queixa, evolução e conduta com salvamento automático | `backend/app/api/v1/endpoints/telemedicina.py` |
| Receita e atestado em PDF | PDF com cabeçalho da unidade, registro profissional e código de verificação | `backend/app/services/documentos_pdf.py` |
| Papel timbrado | Logo, marca-d'água e rodapé por unidade | `backend/app/services/papel_timbrado_service.py`, `frontend-admin/src/app/features/receituario` |

## Mensageria e notificações

| Funcionalidade | Descrição | Código |
|---|---|---|
| WhatsApp | Provedor abstrato (Evolution API, uazapi), troca por variável de ambiente | `backend/app/services/whatsapp`, `backend/app/services/whatsapp_service.py` |
| Webhook do WhatsApp | Recebe respostas (confirmações, lista de espera, avaliação), por unidade | `backend/app/services/whatsapp_respostas.py`, `backend/app/api/v1/endpoints/chat.py` |
| Lembretes | D-1 e H-2 por WhatsApp e e-mail | `backend/app/workers/lembretes.py`, `backend/app/services/notificacao_service.py` |
| Confirmar ou cancelar por link | Link tokenizado enviado ao paciente | `backend/app/services/link_tokenizado.py` |
| Avaliação e NPS | Pedido de nota 24 h após o atendimento; alerta à recepção para nota abaixo de 3 | `backend/app/services/avaliacao_service.py`, `backend/app/workers/avaliacao.py` |

## Gestão e relatórios

| Funcionalidade | Descrição | Código |
|---|---|---|
| Dashboard gerencial | KPIs navegáveis, alertas e próximos atendimentos; agregado para o admin global | `backend/app/api/v1/endpoints/admin_dashboard.py`, `frontend-admin/src/app/features/dashboard` |
| Relatórios | Ocupação, comparecimento, sintomas, especialidades, lista de espera, custo de IA por agendamento | `backend/app/services/relatorio_service.py`, `backend/app/api/v1/endpoints/relatorios.py` |
| Billing de IA | Captura de tokens, custo por modelo, limites, alertas e exportação CSV | `backend/app/api/v1/endpoints/billing.py`, `backend/app/services/ia/billing.py`, `backend/app/workers/billing_alert.py` |

## Plataforma, segurança e operação

| Funcionalidade | Descrição | Código |
|---|---|---|
| Multiunidade | Tudo filtrado por `estabelecimento_id` do token; redes de unidades | `backend/app/api/v1/endpoints/estabelecimentos.py`, `backend/app/models/estabelecimento.py` |
| Licenciamento | Ciclo TRIAL, ATIVA, EXPIRADA, SUSPENSA com quotas por plano | `backend/app/services/licenca_service.py`, `backend/app/api/v1/endpoints/licenca.py` |
| Usuários e papéis | Gestão da equipe, RBAC por rota, login do paciente por código no WhatsApp | `backend/app/api/v1/endpoints/admin_usuarios.py`, `backend/app/services/auth_service.py`, `backend/app/core/security.py` |
| Auditoria | Registro de acessos a clínicas e alterações de licença | `backend/app/services/auditoria_service.py`, `frontend-admin/src/app/features/auditoria` |
| Observabilidade | Métricas Prometheus, painéis Grafana, erros no GlitchTip, logs com mascaramento de dados pessoais | `backend/app/core/metricas.py`, `backend/app/core/logging.py`, `infra/observabilidade`, `infra/glitchtip` |
| Cache | Redis para a licença; falha do Redis nunca derruba a requisição | `backend/app/core/cache.py` |
| Tarefas agendadas | Celery com Redis: lembretes, avaliação, lista de espera, alertas de custo | `backend/app/workers/celery_app.py` |

## Frontends

| Aplicação | Conteúdo | Código |
|---|---|---|
| Portal do paciente | Chat, meus agendamentos, teleconsulta, PWA | `frontend-portal/src/app/features` |
| Painel administrativo | Recepção, agenda, atendimentos, atender, relatórios, billing, licenças, usuários, auditoria | `frontend-admin/src/app/features` |
