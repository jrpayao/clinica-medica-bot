# Segurança: visão geral

Esta página resume o modelo de segurança do MedBot e o pacote de endurecimento do grupo G31 (tasks T163 a T173 em `TASK.md`). Serve para quem mantém o código, para quem faz o deploy e para quem precisa avaliar o sistema de fora. Os detalhes estão nas páginas seguintes da seção.

## Modelo em uma tela

| Camada | Como funciona | Página |
|---|---|---|
| Identidade | Equipe entra com e-mail e senha (JWT). Paciente entra com código enviado por WhatsApp. Ambos recebem access e refresh token. | [Autenticação e papéis](autenticacao.md) |
| Revogação | Cada token leva a versão `tv`; o Redis guarda a versão vigente por dono. Desativar o dono invalida tudo na hora. | [Autenticação e papéis](autenticacao.md) |
| Papéis | `require_role(...)` em cada endpoint; o paciente só alcança `/v1/paciente/*`. | [Autenticação e papéis](autenticacao.md) |
| Isolamento | Toda leitura e escrita filtra por `estabelecimento_id` do token; id de outra unidade responde 404. | [Isolamento entre unidades](isolamento.md) |
| Concorrência | Horário é tomado por UPDATE condicional, com índice único parcial como segunda barreira. | [Isolamento entre unidades](isolamento.md) |
| Segurança do paciente | Detecção determinística de emergência antes de qualquer chamada à IA; sessão bloqueada para agendamento. | [Emergência](emergencia.md) |
| Dados pessoais | CPF mascarado, mascarador recursivo nos logs, consentimento registrado. | [LGPD](lgpd.md) |
| Licença | Routers de domínio exigem licença válida (402 expirada, 403 suspensa). | `backend/app/api/v1/dependencies.py` |

## O que o G31 entregou

Origem: revisão completa de backend, frontends e infraestrutura, com falhas conferidas no código. É pré-requisito do deploy (G9). Todas as 11 tasks estão concluídas.

| Task | Entrega |
|---|---|
| T163 | `require_role` em toda a agenda e em clientes; área própria do paciente em `/v1/paciente/*`, amarrada ao `cliente_id` do token. |
| T164 | Convênios, planos, carteirinhas, catálogo, profissionais e ingestão do RAG filtrados pela unidade em toda leitura e alteração por id. |
| T165 | Emergência com normalização de acentos e caixa, termos ampliados e bloqueio da sessão. |
| T166 | Reserva atômica de horário e índice único parcial em `atendimentos(slot_id)`. |
| T167 | Chat público sem sequestro de cadastro; limites de mensagens por sessão, de tamanho e de criação de sessão por IP. |
| T168 | Login do paciente por código no WhatsApp; `sub` sem CPF; refresh revogável. |
| T169 | Webhook do WhatsApp com segredo obrigatório, deduplicação e instância mapeada para a unidade. |
| T170 | Lembretes idempotentes, quotas do plano e limites de billing só pela plataforma. |
| T171 | Mascarador de dados pessoais nos logs, link da teleconsulta com validade, `/health/ready` com dependências, recusa de `SECRET_KEY` padrão fora do dev, ação por link sem cancelar via GET. |
| T172 | Portal do paciente: mensagens sem HTML injetável, sessão vencida tratada, reconexão do chat. |
| T173 | Painel administrativo: renovação de sessão, tratamento de 401, rotas por perfil. |

A configuração obrigatória de produção (por exemplo `DEBUG=false`, `SECRET_KEY` forte, `TRUSTED_PROXY`, `WHATSAPP_WEBHOOK_TOKEN`, Redis com persistência) está em `docs/deploy-configuracao.md` e é resumida em [Deploy e produção](../operacao/deploy.md).

## Regras da Constituição que sustentam a segurança

Resumo de `CONSTITUTION.md` e `CLAUDE.md`: JWT com RBAC em rotas protegidas, CPF mascarado em logs e respostas, emergência bloqueia agendamento (SAMU 192), toda chamada de LLM passa pelo `billing_service`, credenciais só por variáveis de ambiente.

## Lacunas conhecidas

- O login interno (`POST /v1/auth/login`) não tem limite de tentativas nem bloqueio de conta no código lido; o limite existe só para o código do paciente.
- A checagem de revogação de token é fail-open: com o Redis fora do ar, ela é ignorada (com log) e o token segue valendo até expirar (15 minutos o access, 7 dias o refresh; o refresh ainda confere o banco).
- Não há endpoint de troca ou redefinição de senha; a revogação por troca de senha descrita em `backend/app/services/sessao_token.py` ainda não tem quem a acione.
- O pacote LGPD (pedidos de exportação e eliminação, retenção) não existe. Ver [LGPD](lgpd.md).
