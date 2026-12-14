# Multiunidade e licenças

Esta página descreve como o MedBot atende várias clínicas na mesma instalação: o que é uma unidade, como o escopo viaja no token, como funcionam licença e cotas e quais cadastros cada unidade configura por conta própria (vocabulário, convênios, catálogo). É para quem desenvolve funcionalidades que precisam respeitar o isolamento e para quem administra a plataforma.

## Unidades, redes e escopo

Cada clínica é um `EstabelecimentoSaude` (tabela `estabelecimentos`, ver [Modelo de dados](dados.md)). Pacientes, agenda, atendimentos, convênios, especialidades, sessões de chat, casos e consumo de IA carregam `estabelecimento_id`. Médicos podem atender em várias unidades pela junção `profissional_estabelecimentos`.

- **Escopo no token.** O JWT da equipe carrega `estabelecimento_id`. A dependência `get_estabelecimento_id` (`backend/app/api/v1/dependencies.py`) lê a unidade do token e é com ela que os services filtram. O paciente também tem a unidade no token, então um cliente de outra unidade se comporta como inexistente. No chat anônimo a unidade vem do corpo da criação de sessão e fica guardada na sessão do Redis.
- **`ADMIN_GLOBAL`.** É a equipe da plataforma: o usuário não tem unidade. Para operar dentro de uma clínica, chama `POST /v1/admin/selecionar-estabelecimento` e recebe um token escopado (`role=ADMIN_GLOBAL` mais `estabelecimento_id`); a entrada fica registrada na auditoria (`ACESSO_CLINICA`). `POST /v1/admin/modo-global` devolve o token sem unidade. Sem token escopado, o painel pode mandar o header `X-Estabelecimento-ID`. Rotas "opcionais" aceitam o modo "todas as unidades" (sem filtro).
- **Demais papéis.** `ADMIN_ESTABELECIMENTO`, `RECEPCIONISTA` e `MEDICO` ficam presos à unidade do próprio cadastro. Regras completas em [Isolamento entre unidades](../seguranca/isolamento.md) e [Autenticação e papéis](../seguranca/autenticacao.md).
- **Isolamento no RAG e no cache.** Cada ponto do Qdrant leva a unidade e a busca filtra por ela; chaves de Redis de pendência de WhatsApp incluem a unidade.
- **Fuso por unidade.** `estabelecimentos.timezone` define o relógio da unidade (`backend/app/core/tempo.py`); lembretes, janelas de cobrança e disponibilidade usam esse fuso. `APP_TIMEZONE` é só o padrão.
- **WhatsApp por unidade.** `estabelecimentos.whatsapp_instance` (única) liga o webhook e os envios à unidade. O `ADMIN_GLOBAL` define a instância em `PUT /v1/admin/estabelecimentos/{id}/whatsapp-instance`.

!!! warning "Divergência"
    A tabela `redes_estabelecimentos` e a coluna `rede_id` existem, mas nenhum endpoint ou service as usa. O compartilhamento de recursos entre unidades de uma rede, descrito nos comentários dos models, ainda não está implementado.

## Licenças e cotas

A licença (`backend/app/models/licenca.py`, `backend/app/services/licenca_service.py`) é 1 para 1 com a unidade e nasce em `TRIAL` junto com o estabelecimento.

```mermaid
stateDiagram-v2
    [*] --> TRIAL: unidade criada (14 dias)
    TRIAL --> ATIVA: ativação pelo ADMIN_GLOBAL
    TRIAL --> EXPIRADA: trial vencido
    ATIVA --> EXPIRADA: validade vencida
    ATIVA --> ATIVA: renovação estende a partir do vencimento
    TRIAL --> SUSPENSA: bloqueio manual
    ATIVA --> SUSPENSA: bloqueio manual
    SUSPENSA --> ATIVA: reativação
```

| Ponto | Comportamento |
|---|---|
| Validade | `verificar_validade` faz checagem preguiçosa: `TRIAL` ou `ATIVA` vencida vira `EXPIRADA` na leitura, sem gravar |
| Bloqueio | `verificar_licenca_ativa` devolve 402 (sem licença ou expirada) e 403 (suspensa, com o motivo). Aplicada a todos os routers de domínio ([Backend](backend.md)) |
| Cache | Licença válida fica no Redis por 60 s (`TTL_LICENCA`) em `cache:licenca:<unidade>`. Só licença válida é cacheada, então quem regulariza é liberado na hora. Toda alteração apaga a chave antes e depois do commit, para fechar a janela de leitura de valor antigo |
| Ativação | `ativar_plano` define plano, modalidade (mensal ou anual) e validade (30 dias por mês); sincroniza `estabelecimentos.plano`. Renovar com licença vigente estende a partir do vencimento |
| Endpoints | `GET /v1/licenca/minha` (status, dias restantes e uso das cotas) e `PATCH /v1/admin/licenca/{id}` (apenas `ADMIN_GLOBAL`) |

Cotas por plano (`PLANO_QUOTAS` em `backend/app/core/config.py`):

| Plano | Médicos | Consultas por mês | WhatsApp |
|---|---|---|---|
| `basico` | 1 | 100 | Não |
| `pro` | 10 | 1000 | Sim |
| `enterprise` | ilimitado | ilimitado | Sim |

- **Médicos:** `require_quota_medico` é dependência da criação de profissional; conta vínculos ativos em `profissional_estabelecimentos`.
- **Consultas:** `garantir_quota_de_consultas` roda na criação de atendimento por qualquer canal (`AgendaService`, e portanto portal, WhatsApp, recepção e fila de espera). Conta atendimentos não cancelados desde a meia-noite do dia 1 no fuso da unidade. Estourou, o chat avisa o paciente e a API devolve 402.
- **WhatsApp:** o webhook descarta mensagem de unidade sem licença válida ou cujo plano não inclui WhatsApp (responde 200 para o provedor não reenviar).

## Vocabulário por unidade

Cada unidade nomeia os conceitos do seu negócio: `label_profissional`, `label_atendimento`, `label_cliente` e `label_especialidade` (padrões: Médico, Consulta, Paciente, Especialidade), gravados em `estabelecimentos` com até 50 caracteres cada. `GET` e `PATCH /v1/estabelecimentos/meu/vocabulario` leem e alteram (alteração só por `ADMIN_GLOBAL` ou `ADMIN_ESTABELECIMENTO`). O painel admin aplica esses rótulos nas telas; é uma camada de apresentação, sem efeito nas regras de negócio.

## Convênios e catálogo

| Cadastro | Estrutura | Endpoints e permissões |
|---|---|---|
| Convênios | `convenios` (nome, código ANS, CNPJ, contato) por unidade; `convenio_planos` por convênio | `/v1/convenios` e `/v1/convenios/{id}/planos`. Leitura para administradores e recepção; escrita só administradores |
| Carteirinhas | `cliente_convenios`: um paciente pode ter várias, uma principal, com plano, titular e validade | `/v1/clientes/{id}/convenios`; recepção também pode gerir |
| Catálogo de serviços | `tipo_atendimentos` (nome, duração, preço) por unidade e `profissional_tipo_atendimentos` (quem oferece o quê) | `/v1/tipo-atendimentos` e `/v1/profissionais/{id}/tipo-atendimentos/{tipo_id}` |

`ConvenioService` exige a unidade em todo acesso por id; recurso de outra unidade devolve "não encontrado". O chat carrega os convênios e planos da unidade ao criar a sessão e os oferece no passo `COLETANDO_CONVENIO` ([IA, chat e triagem](ia.md)). O atendimento guarda a carteirinha usada (`cliente_convenio_id`) e o número de autorização.

## Modalidades de caso por unidade

Para os casos pagos sem horário (G32), cada unidade liga e configura as modalidades `ASSINCRONA` e `CHAT` (preço em centavos, prazo em horas e versão do termo) em `modalidades_unidade`, pela API `/v1/modalidades`. Sem linha, a modalidade está desligada.
