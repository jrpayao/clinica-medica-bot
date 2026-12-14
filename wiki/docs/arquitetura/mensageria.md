# WhatsApp e notificações

Esta página descreve como o MedBot conversa com o paciente fora do portal: a camada de provedores de WhatsApp, o webhook e sua segurança, o código de login por WhatsApp, as perguntas iniciadas pelo sistema (fila de espera, reagendamento, avaliação) e os lembretes. É para quem integra um provedor, configura a instância de uma unidade ou depura envios.

## Provedores

O contrato é o protocolo `WhatsAppProvider` (`backend/app/services/whatsapp/provider.py`) com dois métodos: `enviar_mensagem(telefone, mensagem, instancia)` e `extrair_mensagem(payload)`. A fábrica (`factory.py`) escolhe a implementação por `WHATSAPP_PROVIDER`. Valor desconhecido levanta erro e **derruba o startup** da API, para que ninguém envie mensagem por um canal que o operador não escolheu.

| Provedor | Estado no código |
|---|---|
| `evolution` | Implementado (`evolution.py`): envio por `POST /message/sendText/<instancia>` com a chave da Evolution API; recebe o evento `messages.upsert`, ignora mensagens do próprio bot e lê texto simples ou estendido |
| `uazapi` | Stub: registra aviso e devolve falha, sem enviar nem receber |
| `zapi`, `meta` | Não existem no código |

!!! warning "Divergência"
    `CLAUDE.md` e a ADR-027 em `docs/decisoes-tecnicas.md` listam `evolution | uazapi | zapi | meta` como provedores suportados. O código aceita só `evolution` e `uazapi`, e este último é um esqueleto não funcional. Na prática, só a Evolution API funciona.

!!! warning "Divergência"
    Os lembretes D-1 e H-2 (`backend/app/workers/lembretes.py`) enviam por `whatsapp_service.enviar_mensagem_whatsapp`, que chama a Evolution API diretamente, sem passar pela fábrica de provedores. Os demais fluxos usam `mensageria.enviar_whatsapp`, que respeita `WHATSAPP_PROVIDER`. Trocar de provedor exigiria ajustar também os lembretes.

## Camada de mensageria

`backend/app/services/mensageria.py` concentra o que todos os fluxos iniciados pelo sistema usam:

- **Telefone padronizado.** `normalizar_telefone` deixa só dígitos com código do país (55). `chave_telefone` ignora o nono dígito, porque o WhatsApp entrega alguns números sem ele. Logs usam `mascarar_telefone`.
- **Instância da unidade.** `instancia_da_unidade` devolve a `whatsapp_instance` da unidade; sem configuração, usa `WHATSAPP_INSTANCE` (global) e registra aviso.
- **Pendência por número.** `registrar_pendencia`, `obter_pendencia` e `limpar_pendencia` guardam no Redis (`wa:pendente:<unidade>:<chave do telefone>`, com validade) a pergunta que o sistema fez. Há uma por par unidade e número; a mais recente substitui a anterior.
- **Aviso à recepção.** `notificar_recepcao` envia e-mail (SendGrid) para o e-mail da unidade ou, na falta, do responsável. Sem destinatário ou sem `SENDGRID_API_KEY`, só registra aviso.

## Webhook: segurança e fluxo

`POST /v1/chat/webhook/whatsapp` (`backend/app/api/v1/endpoints/chat.py`):

1. **Autenticação.** O provedor envia o segredo compartilhado no header `X-Webhook-Token`; a API compara em tempo constante com `WHATSAPP_WEBHOOK_TOKEN`. Sem segredo configurado, só aceita em `DEBUG`; em produção, tudo é rejeitado (401).
2. **Unidade pela instância.** O campo `instance` do payload é cruzado com `estabelecimentos.whatsapp_instance` (apenas unidades ativas). Instância desconhecida é ignorada.
3. **Licença e plano.** A unidade precisa de licença válida e de plano com WhatsApp (`pro` ou `enterprise`); senão a mensagem é descartada com resposta 200, para o provedor não reenviar.
4. **Deduplicação.** A chave `wa:msg:<unidade>:<id da mensagem>` (24 h, `SET NX`) descarta reenvios. Se o processamento falhar antes de responder, a chave é liberada para o provedor tentar de novo; se a resposta já saiu, a chave fica, para não responder duas vezes.
5. **Pergunta em aberto.** Se há pendência para o número, a mensagem é a resposta a ela (`whatsapp_respostas.py`). Emergência tem prioridade: derruba a oferta, devolve o horário à agenda e bloqueia o agendamento da conversa.
6. **Chat.** Sem pendência, segue para o `ChatService` ([IA, chat e triagem](ia.md)). A conversa é uma por par (unidade, telefone) na chave `chat:whatsapp:<unidade>:<telefone>`, com 30 minutos de validade. O mesmo número pode falar com unidades diferentes.
7. **Resposta** enviada pela instância da unidade.

A ligação instância e unidade é feita por `PUT /v1/admin/estabelecimentos/{id}/whatsapp-instance` (só `ADMIN_GLOBAL`; devolve 409 se a instância já pertence a outra unidade).

## Código de login do paciente

O paciente entra no portal com CPF e um código de 6 dígitos enviado por WhatsApp (`backend/app/services/auth_service.py`, rotas `/v1/auth/sms/request` e `/v1/auth/sms/verify`).

- O código vale 5 minutos e é guardado no Redis só como hash (HMAC com unidade e CPF), nunca em claro.
- A resposta do pedido é idêntica para CPF cadastrado ou não, e o envio roda em segundo plano, para que nem o conteúdo nem o tempo de resposta revelem se o CPF existe. Para CPF desconhecido grava-se uma "isca" com o mesmo custo.
- Limite de 3 pedidos por CPF e unidade por janela de 15 minutos, contados também para CPF desconhecido; no máximo 5 tentativas de verificação por código.
- A verificação consome o código de forma atômica (`GETDEL`) e emite o par de tokens com `role=PACIENTE_EXTERNO`, a unidade do cadastro e a versão de token.
- Quem não tem cadastro não é criado aqui: o paciente nasce pelo chat ou pela recepção.

O nome das rotas diz "sms" por herança; o canal real é o WhatsApp da unidade. Detalhes de segurança em [Autenticação e papéis](../seguranca/autenticacao.md).

## Mensagens iniciadas pelo sistema

| Fluxo | Quando | Resposta do paciente |
|---|---|---|
| Fila de espera (`fila_espera_service.py`) | A cada 5 min o job oferece horário livre a quem aguarda; o horário fica `RESERVADO` por 30 min | `1` confirma, `2` continua aguardando, `0` sai da lista. Duas ofertas sem resposta tiram a pessoa da fila |
| Reagendamento (`reagendamento_service.py`) | Cancelamento por médico ou pela unidade oferece até 3 horários; resposta em 30 min | Número do horário, ou `0` para recusar. Sem resposta, recusa, falta de horário ou de contato viram pendência da recepção |
| Avaliação (`avaliacao_service.py`) | Entre 24 h e 72 h após o atendimento realizado | Nota de 1 a 5 e comentário opcional (1 h). Nota abaixo de 3 avisa a recepção por e-mail |
| Resumo ao profissional (`workers/resumo_medico.py`) | 30 min antes do atendimento com triagem | Nenhuma (WhatsApp e e-mail ao profissional) |
| Link da teleconsulta | Ao agendar online ou ao reenviar | Nenhuma ([Telemedicina](telemedicina.md)) |

## Lembretes de consulta

Os jobs D-1 e H-2 enviam por WhatsApp e por e-mail (SendGrid); falha em um canal não impede o outro. Janelas, marcadores e idempotência em [Tarefas agendadas](workers.md).

!!! note "Variáveis"
    `WHATSAPP_PROVIDER`, `EVOLUTION_API_URL`, `EVOLUTION_API_KEY`, `WHATSAPP_INSTANCE` e `WHATSAPP_WEBHOOK_TOKEN` (WhatsApp); `SENDGRID_API_KEY` e `SENDGRID_FROM_EMAIL` (e-mail). Valores ficam no `.env`; veja `docs/deploy-configuracao.md`.
