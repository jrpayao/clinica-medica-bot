# Histórico de entregas

Esta página lista, por grupo de trabalho (G0 a G32), o que cada um entregou, com base no `TASK.md`. Serve para entender a ordem em que o MedBot foi construído e o que ainda está aberto. Grupos em backlog não foram iniciados e dependem de aprovação.

| Grupo | Nome | O que entregou | Status |
|---|---|---|---|
| G0 | Setup e infra | Esqueleto do backend FastAPI, banco, Redis, Qdrant e ambiente local com uv | Concluído |
| G1 | Autenticação | Login da equipe, JWT e login do paciente por CPF | Concluído |
| G2 | Agenda e consultas | Médicos, especialidades, slots e agendamento | Concluído |
| G3 | Chat IA | LangChain com OpenRouter, roteador de modelos, memória de sessão no Redis, triagem, sugestão de especialidade, WebSocket e webhook do WhatsApp | Concluído |
| G4 | RAG | Qdrant com protocolos clínicos, ingestão de PDFs e recuperação na triagem | Concluído |
| G5 | Billing de tokens | Captura de uso, custo por modelo, dashboard, alertas e exportação CSV | Concluído |
| G6 | Notificações | WhatsApp (Evolution API), e-mail, lembretes D-1 e H-2 e link de confirmação | Concluído |
| G7 | Frontend portal | Portal Angular 21: login, chat, confirmação, meus agendamentos, PWA | Concluído |
| G8 | Frontend admin | Painel Angular 21: dashboard, calendário, detalhe com triagem, cadastros, billing e limites | Concluído |
| G9 | Deploy | Dockerfiles, demo em Railway e produção em Hostinger com CapRover (T47 a T50) | Pendente (0/4) |
| G10 | Refinamento da IA | Classificador de intenção separado, máquina de estados do chat, prompts por modelo e validações de robustez | Concluído |
| G11 | Multi-tenancy | Estabelecimentos, `estabelecimento_id` nas tabelas e no JWT, seleção de unidade | Concluído |
| G12 | Licenciamento | Licença por unidade (TRIAL, ATIVA, EXPIRADA, SUSPENSA), quotas por plano e gestão pelo ADMIN_GLOBAL | Concluído |
| G13 | Revisão de qualidade | Passada de simplificação nos dois frontends e validação final | Concluído |
| G14 | Fluxo guiado de agendamento | Convênios, coleta de dados no chat, filtro por convênio e reserva temporária de horário | Concluído (2026-11-19) |
| G15 | Diferenciais de mercado | Histórico clínico, lista de espera, resumo de triagem, relatórios, reagendamento, avaliação e NPS, abstração de provedor WhatsApp | Concluído (2026-11-19) |
| G16 | N3 Enterprise | Integração FHIR HL7, telemedicina nativa, painel de saúde pública B2G (T105 a T107) | Backlog, não iniciar |
| G17 | Plataforma BotFlow | Núcleo reutilizável e bots de outros domínios, como EduBot e TransitoBot (T108 a T111) | Backlog, não iniciar |
| G18 | Qualidade: correções da IA | Regressões do billing, prompts com SAMU 192 e saudação no chat | Concluído |
| G19 | Dashboard gerencial v2 | Endpoint agregado, KPIs navegáveis, alertas e próximas consultas | Concluído |
| G20 | Agenda gerencial | Agenda do dia por slots, suporte ao ADMIN_GLOBAL e filtros | Concluído |
| G21 | Multi-tenancy UX | Reatividade do filtro global, modo global, "Todas as clínicas" | Concluído |
| G22 | ADMIN_GLOBAL Platform | Dashboard da plataforma, licenças globais, usuários, auditoria (2026-04-08) | Concluído |
| G23 | Painel RECEPCIONISTA | Painel e fila do dia, check-in, menu e guarda por perfil (2026-11-19) | Concluído |
| G24 | Painel MÉDICO | Vínculo do usuário ao profissional, isolamento por profissional e painel próprio (2026-11-19) | Concluído |
| G25 | Refatoração agnóstica | Renomeação Médico para Profissional, Paciente para Cliente, Consulta para Atendimento e histórico de status | Concluído |
| G26 | Convênios e planos | Convênios com planos e carteirinha do cliente | Concluído |
| G27 | Vocabulário e catálogo | Catálogo de serviços e rótulos configuráveis por unidade | Concluído |
| G28 | Correções pós-varredura | Chat público, contrato admin com a API, usuários globais, auditoria, seed (2026-11-19) | Concluído |
| G29 | Telemedicina | Atendimento online, Jitsi próprio com marca, registro do atendimento, receita e atestado em PDF, papel timbrado (2026-11-19) | Concluído; falta subir no VPS |
| G30 | Observabilidade e cache | Histórico enxuto para a IA, cache Redis, Prometheus e Grafana, GlitchTip (2026-11-19) | Concluído; falta subir no VPS |
| G31 | Segurança e robustez | Autorização por papel, isolamento por unidade, emergência confiável, reserva atômica, login por WhatsApp, webhook seguro, LGPD nos logs (2026-11-20) | Concluído |
| G32 | EVS Saúde Digital | Casos sem horário, modalidades por unidade, triagem de risco antes do pagamento; ver [EVS Saúde Digital](evs-saude-digital.md) | Em andamento (T174 e T175 no código, T176 a T186 pendentes) |

!!! warning "Divergência"
    O `TASK.md` tem inconsistências internas: o cabeçalho do G3 mostra 50%, mas a tabela de progresso e as tasks mostram 8/8; o G32 aparece como 0/13 apesar de T174 e T175 já estarem no código; o `README.md` na raiz ainda mostra 95% com G14, G15 e G23 em andamento e G24 em backlog, enquanto o `TASK.md` os dá como concluídos. Vale o `TASK.md` e o código.

Detalhes de cada decisão ficam em [Decisões técnicas](../desenvolvimento/decisoes.md).
