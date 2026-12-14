# Referência da API

Esta página mostra como acessar a API do MedBot e lista todos os endpoints por router, com método, caminho, papéis e finalidade. É para quem integra um cliente (portal, painel, Postman) ou audita permissões. A fonte de verdade é o código em `backend/app/api/v1/endpoints/` e `backend/app/api/v1/router.py`; esta tabela foi montada lendo os decoradores e as dependencies.

## Como usar

- **Documentação viva (OpenAPI)**: com o backend rodando, abra `/docs` (Swagger UI) na raiz do backend. Em desenvolvimento local é `http://localhost:8100/docs`. O esquema OpenAPI traz os modelos de entrada e saída, que esta página não repete.
- **Versionamento**: todas as rotas ficam sob o prefixo `/v1` (`app.include_router(api_router, prefix="/v1")` em `backend/app/main.py`). Os caminhos abaixo estão relativos a `/v1`.
- **Autenticação**: `Authorization: Bearer <access_token>`. O token vem de `POST /v1/auth/login` (equipe) ou `POST /v1/auth/sms/verify` (paciente). Veja [Autenticação e papéis](../seguranca/autenticacao.md).
- **Unidade**: vem do token. `ADMIN_GLOBAL` sem token escopado envia o cabeçalho `X-Estabelecimento-ID` nas rotas de unidade.
- **Licença**: os routers de domínio exigem licença válida (402 expirada, 403 suspensa).
- **Postman**: a coleção `postman/MedBot-API.postman_collection.json` e o ambiente `postman/MedBot-Local.postman_environment.json` cobrem as rotas principais.
- **Erros comuns**: 401 token inválido ou sessão encerrada; 403 papel sem permissão; 404 recurso inexistente **ou de outra unidade**; 409 regra de negócio dos casos; 429 limite de taxa.

Siglas de papéis nas tabelas: **G** = `ADMIN_GLOBAL`, **E** = `ADMIN_ESTABELECIMENTO`, **R** = `RECEPCIONISTA`, **M** = `MEDICO`, **P** = `PACIENTE_EXTERNO`. "Equipe" = G, E, R e M. "Público" = sem JWT.

## auth.py: autenticação (`/auth`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| POST | `/auth/sms/request` | Público | Pedir código de acesso por WhatsApp (3 pedidos por 15 min) |
| POST | `/auth/sms/verify` | Público | Verificar o código (até 5 tentativas) e receber os tokens do paciente |
| POST | `/auth/login` | Público | Login interno por e-mail e senha |
| POST | `/auth/refresh` | Público (refresh token) | Renovar o par de tokens |

## chat.py: chat público e WhatsApp (`/chat`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| POST | `/chat/sessao` | Público (token opcional) | Criar sessão de chat; limite por IP, valida licença |
| POST | `/chat/encerrar` | Público (token da sessão) | Encerrar a sessão |
| WS | `/chat/ws/{session_token}` | Público (token da sessão) | Chat em tempo real |
| POST | `/chat/webhook/whatsapp` | Segredo `X-Webhook-Token` | Receber mensagens do provedor de WhatsApp |

## acoes.py: ações por link (`/acoes`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/acoes/{token}` | Público (token do link) | Ver o que o link faria, sem executar |
| POST | `/acoes/{token}` | Público (token do link) | Executar a ação do link |

## paciente.py e casos.py (paciente): área do paciente (`/paciente`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/paciente/atendimentos` | P | Minhas consultas, próximas primeiro |
| POST | `/paciente/atendimentos/{atendimento_id}/cancelar` | P | Cancelar uma consulta minha |
| GET | `/paciente/modalidades` | P | Modalidades de caso disponíveis na unidade |
| POST | `/paciente/casos` | P | Abrir um caso (idempotente: devolve o aberto) |
| GET | `/paciente/casos` | P | Meus casos |
| GET | `/paciente/casos/{caso_id}` | P | Detalhe do meu caso |
| POST | `/paciente/casos/{caso_id}/cancelar` | P | Cancelar o caso |
| POST | `/paciente/casos/{caso_id}/consentimento` | P | Aceitar o termo de consentimento |
| POST | `/paciente/casos/{caso_id}/triagem` | P | Triagem de risco antes do pagamento |

## casos.py (equipe): modalidades e casos

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/modalidades` | Equipe | Modalidades da unidade |
| PUT | `/modalidades/{modalidade}` | G, E | Configurar uma modalidade (ativa, preço, prazo, versão do termo) |
| GET | `/casos/{caso_id}` | Equipe | Detalhe do caso |

## agenda.py: agenda (`/agenda`, todo o router exige equipe)

M enxerga só os próprios atendimentos (os de outro profissional respondem 404).

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/agenda/slots/dia/{data}` | Equipe | Slots do dia com atendimentos embutidos |
| GET | `/agenda/disponivel` | Equipe | Buscar horários disponíveis |
| POST | `/agenda/atendimentos` | Equipe | Agendar atendimento |
| PATCH | `/agenda/atendimentos/{atendimento_id}/cancelar` | Equipe | Cancelar atendimento |
| GET | `/agenda/atendimentos/{atendimento_id}` | Equipe | Buscar atendimento |
| GET | `/agenda/atendimentos/cliente/{cliente_id}` | Equipe | Atendimentos de um cliente |

## telemedicina.py: teleconsulta

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/teleconsulta/{token}` | Público (token do link) | Situação da teleconsulta para o paciente |
| POST | `/teleconsulta/{token}/consentimento` | Público (token do link) | Aceitar o termo da teleconsulta |
| POST | `/teleconsulta/{token}/presenca` | Público (token do link) | Sinal de presença do paciente |
| GET | `/teleconsulta/{token}/documentos/{documento_id}.pdf` | Público (token do link) | Baixar receita ou atestado |
| GET | `/profissional/atendimentos/{atendimento_id}/sala` | M | Tela de atendimento do profissional |
| PUT | `/profissional/atendimentos/{atendimento_id}/registro` | M | Salvar as anotações do atendimento |
| POST | `/profissional/atendimentos/{atendimento_id}/documentos` | M | Emitir receita ou atestado |
| GET | `/profissional/atendimentos/{atendimento_id}/documentos/{documento_id}.pdf` | M | PDF do documento emitido |
| POST | `/profissional/atendimentos/{atendimento_id}/enviar-link` | M | Reenviar o link ao paciente |
| PATCH | `/agenda/slots/online` | G, E, M | Marcar horários livres do dia como online |
| GET | `/estabelecimentos/meu/papel-timbrado` | G, E | Configuração do papel timbrado |
| PUT | `/estabelecimentos/meu/papel-timbrado` | G, E | Marca-d'água e rodapé dos documentos |
| POST | `/estabelecimentos/meu/papel-timbrado/logo` | G, E | Enviar logo (PNG ou JPEG, até 2 MB) |
| GET | `/estabelecimentos/meu/papel-timbrado/logo` | G, E | Logo atual |
| DELETE | `/estabelecimentos/meu/papel-timbrado/logo` | G, E | Remover o logo |
| GET | `/estabelecimentos/meu/papel-timbrado/exemplo.pdf` | G, E | Receita de exemplo |
| GET | `/salas/marca` | Público | Marca da sala de vídeo, lida pelo Jitsi |
| GET | `/salas/{sala}/logo.png` | Público | Logo da unidade para a sala |

## painel_profissional.py: painel do médico (`/profissional`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/profissional/painel` | M | Resumo e fila do dia |
| PATCH | `/profissional/atendimentos/{atendimento_id}/status` | M | Iniciar ou concluir o próprio atendimento |
| GET | `/profissional/clientes` | M | Pacientes que já atendeu na unidade |
| GET | `/profissional/unidades` | M | Unidades onde atende |
| POST | `/profissional/selecionar-unidade` | M | Trocar a unidade ativa |

## recepcao.py: painel da recepção (`/recepcao`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/recepcao/painel` | G, E, R | Resumo e fila do dia |
| PATCH | `/recepcao/atendimentos/{atendimento_id}/status` | G, E, R | Check-in e avanço de status |

## fila_espera.py: lista de espera e remarcações

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/fila-espera` | G, E, R | Fila de espera da unidade (há alias oculto em `/admin/fila-espera`) |
| POST | `/fila-espera` | G, E, R | Colocar cliente na fila |
| DELETE | `/fila-espera/{fila_id}` | G, E, R | Tirar da fila |
| GET | `/reagendamentos/pendencias` | G, E, R | Remarcações que precisam de contato |
| POST | `/reagendamentos/{oferta_id}/resolver` | G, E, R | Marcar remarcação como resolvida |

## clientes.py: clientes (`/clientes`)

M não acessa; usa `/profissional/clientes`.

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/clientes/` | G, E, R | Listar clientes |
| GET | `/clientes/{cliente_id}` | G, E, R | Buscar cliente |
| POST | `/clientes/` | G, E, R | Criar cliente |
| PATCH | `/clientes/{cliente_id}` | G, E, R | Atualizar cliente |
| GET | `/clientes/{cliente_id}/convenios` | G, E, R | Carteirinhas do cliente (definido em `router.py`) |
| POST | `/clientes/{cliente_id}/convenios` | G, E, R | Adicionar carteirinha (`router.py`) |
| PATCH | `/clientes/{cliente_id}/convenios/{cc_id}` | G, E, R | Atualizar carteirinha (`router.py`) |

## profissionais.py: profissionais (`/profissionais`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/profissionais/` | Equipe | Listar profissionais |
| GET | `/profissionais/{profissional_id}` | Equipe | Buscar profissional |
| POST | `/profissionais/` | G, E | Criar (respeita a quota de médicos do plano) |
| PATCH | `/profissionais/{profissional_id}` | G, E | Atualizar |
| DELETE | `/profissionais/{profissional_id}` | G, E | Desativar |
| POST | `/profissionais/{profissional_id}/slots` | G, E, R | Gerar slots de agenda |
| GET | `/profissionais/{profissional_id}/tipo-atendimentos` | G, E, R | Tipos vinculados (`router.py`) |
| POST | `/profissionais/{profissional_id}/tipo-atendimentos/{tipo_id}` | G, E | Vincular tipo (`router.py`) |
| DELETE | `/profissionais/{profissional_id}/tipo-atendimentos/{tipo_id}` | G, E | Desvincular tipo (`router.py`) |

## especialidades.py (`/especialidades`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/especialidades/` | Equipe | Listar |
| GET | `/especialidades/{especialidade_id}` | Equipe | Buscar |
| POST | `/especialidades/` | G, E | Criar |
| PATCH | `/especialidades/{especialidade_id}` | G, E | Atualizar |
| DELETE | `/especialidades/{especialidade_id}` | G, E | Desativar |

## convenios.py (`/convenios`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/convenios` | G, E, R | Listar convênios |
| POST | `/convenios` | G, E | Criar |
| PATCH | `/convenios/{convenio_id}` | G, E | Atualizar |
| GET | `/convenios/{convenio_id}/planos` | G, E, R | Listar planos |
| POST | `/convenios/{convenio_id}/planos` | G, E | Criar plano |
| PATCH | `/convenios/{convenio_id}/planos/{plano_id}` | G, E | Atualizar plano |

## tipo_atendimentos.py: catálogo de serviços (`/tipo-atendimentos`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/tipo-atendimentos` | G, E, R | Listar |
| POST | `/tipo-atendimentos` | G, E | Criar |
| PATCH | `/tipo-atendimentos/{tipo_id}` | G, E | Atualizar |
| GET | `/tipo-atendimentos/{tipo_id}/profissionais` | G, E, R | IDs dos profissionais vinculados |

## estabelecimentos.py: unidades

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/estabelecimentos/` | G | Listar todos |
| POST | `/estabelecimentos/` | G | Criar |
| GET | `/estabelecimentos/{estabelecimento_id}` | G | Buscar |
| PATCH | `/estabelecimentos/{estabelecimento_id}` | G | Atualizar |
| DELETE | `/estabelecimentos/{estabelecimento_id}` | G | Desativar |
| POST | `/admin/selecionar-estabelecimento` | G | Token escopado para uma unidade |
| POST | `/admin/modo-global` | G | Voltar ao token global |
| GET | `/estabelecimentos/meu/vocabulario` | Qualquer token válido | Vocabulário (rótulos) da unidade |
| PATCH | `/estabelecimentos/meu/vocabulario` | G, E | Alterar o vocabulário |

## licenca.py: licença

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/licenca/minha` | Equipe | Status da licença da unidade logada |
| PATCH | `/admin/licenca/{estabelecimento_id}` | G | Gerenciar licença manualmente |

## admin_usuarios.py: usuários internos (`/admin/usuarios`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| POST | `/admin/usuarios/` | E | Criar usuário `RECEPCIONISTA` ou `MEDICO` |
| GET | `/admin/usuarios/` | G, E | Listar (da unidade; G vê a plataforma) |
| PATCH | `/admin/usuarios/{usuario_id}` | E | Atualizar nome ou desativar (revoga os tokens) |

## admin_plataforma.py: plataforma (`/admin`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/admin/plataforma/dashboard` | G | KPIs da plataforma |
| GET | `/admin/licencas` | G | Todas as licenças |
| GET | `/admin/usuarios/contagem` | G | Contagem de usuários por papel |
| GET | `/admin/auditoria` | G | Log de auditoria de ações administrativas |
| PUT | `/admin/estabelecimentos/{estabelecimento_id}/whatsapp-instance` | G | Definir ou limpar a instância de WhatsApp da unidade |

## admin_dashboard.py

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/admin/dashboard` | G, E | KPIs do dashboard administrativo |

## billing.py: custo de IA (`/billing`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/billing/config` | G, E | Limites de billing |
| PATCH | `/billing/config` | G | Atualizar limites |
| GET | `/billing/dashboard` | G, E | Dashboard (E vê só a unidade) |
| GET | `/billing/por-estabelecimento` | G | Ranking de custo por unidade |
| GET | `/billing/export` | G, E | Exportar em CSV |

## relatorios.py: relatórios (acesso G, E)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| GET | `/relatorios/ocupacao` | G, E | Ocupação da agenda por profissional |
| GET | `/relatorios/confirmacao` | G, E | Comparecimento, faltas e cancelamentos |
| GET | `/relatorios/sintomas` | G, E | Sintomas mais citados e especialidades procuradas |
| GET | `/relatorios/custo-por-agendamento` | G, E | Custo de IA por agendamento no chat |
| GET | `/relatorios/fila-espera` | G, E | Entradas, conversão e tempo de espera |
| GET | `/admin/avaliacoes` | G, E | Últimas avaliações |
| GET | `/admin/avaliacoes/nps` | G, E | NPS, distribuição e ranking de profissionais |

## rag.py: base de conhecimento (`/rag`)

| Método | Caminho | Acesso | Finalidade |
|---|---|---|---|
| POST | `/rag/documentos` | G, E | Ingerir documento (por unidade) |
| GET | `/rag/health` | G, E | Health check do Qdrant |

## Fora do `/v1`

`GET /health` (liveness), `GET /health/ready` (checa dependências) e `GET /metrics` (token `METRICS_TOKEN` fora do dev) ficam na raiz do backend; veja [Observabilidade](../arquitetura/observabilidade.md).

!!! note "Cobertura do Postman"
    A coleção Postman não cobre tudo, por exemplo não há item para `PUT /admin/estabelecimentos/{id}/whatsapp-instance` (apontado em `docs/deploy-configuracao.md`). A lista autoritativa é o OpenAPI em `/docs`.
