# Isolamento entre unidades e integridade de dados

Esta página explica como o MedBot impede que uma unidade (estabelecimento) enxergue ou altere dados de outra, como o paciente vê só o que é seu e como o sistema evita duas pessoas ficarem com o mesmo horário. É para quem escreve endpoints e serviços novos.

## Isolamento por `estabelecimento_id`

O MedBot é multiunidade com isolamento por linha (row-level): quase toda tabela de domínio tem `estabelecimento_id`.

1. O endpoint recebe a unidade pela dependency `require_estabelecimento` (`backend/app/api/v1/dependencies.py`). A unidade vem do **token**, nunca do corpo da requisição.
2. `ADMIN_GLOBAL` não tem unidade própria: usa um token escopado (`POST /v1/admin/selecionar-estabelecimento`) ou o cabeçalho `X-Estabelecimento-ID`. Sem nenhum dos dois, responde 400. Outro papel sem unidade no token recebe 403.
3. O serviço filtra toda consulta por essa unidade. Um id que existe, mas é de outra unidade, volta como "não encontrado" (**404**), idêntico a um id inexistente. Assim a API não revela que o registro existe.

```mermaid
flowchart LR
    T[Token JWT] --> D[require_estabelecimento]
    D --> E[Endpoint]
    E --> S["Serviço: WHERE id = :id AND estabelecimento_id = :unidade"]
    S -->|achou| OK[200]
    S -->|outra unidade ou inexistente| NF[404]
```

Exemplos no código: `atualizar_usuario` busca o usuário por `id` e `estabelecimento_id` e responde 404 se não bater; `get_cliente_atual` exige que o cliente do token pertença à unidade do token; convênios, planos, carteirinhas, catálogo, profissionais e a ingestão do RAG passaram a filtrar por unidade na task T164 (o teste "unidade A × id da unidade B" a protege). Os casos (G32) seguem a mesma regra.

!!! note "Licença"
    Os routers de domínio também exigem licença válida da unidade (`verificar_licenca_ativa`): sem licença ou expirada, 402; suspensa, 403. A licença válida fica em cache no Redis por TTL; suspender apaga a chave.

## O paciente só vê o que é dele

- O token do paciente identifica o cliente por `sub = cliente:<id>` e carrega a unidade. Toda rota de `/v1/paciente/*` parte de `get_cliente_atual`, que exige cliente ativo e da mesma unidade do token.
- Nas rotas de atendimento e de casos, o registro é buscado também por `cliente_id`; o de outro paciente responde como inexistente.
- `PACIENTE_EXTERNO` não passa em `require_staff`, então não alcança agenda, clientes ou qualquer rota da equipe.
- No chat público, o contato de um paciente existente não é alterado sem verificação e o chat não revela dados do titular do CPF (T167). O link com dados vai só ao contato cadastrado.
- `MEDICO` também é restrito: enxerga apenas o próprio profissional (`profissional_do_token`). Atendimento de outro médico responde 404.

## Reserva atômica de horário

Duas pessoas podem pedir o mesmo horário no mesmo instante (portal, WhatsApp, recepção, fila de espera). Ler o status e depois gravar deixa uma janela em que as duas passam. A solução tem duas barreiras:

1. **`tomar_slot`** (`backend/app/services/slot_reserva.py`): um único `UPDATE ... WHERE id = :id AND status = :de` com `RETURNING`. O banco serializa; só quem recebe a linha de volta fica com o horário (`True`), os outros recebem `False`. Aceita filtro por unidade. É usado por `agenda_service`, `fila_espera_service` e `reagendamento_service`.
2. **Índice único parcial** `uq_atendimentos_slot_ativo` em `atendimentos(slot_id)` com a condição `status <> 'CANCELADA'` (migração G31 `9c4e7a1d5b82`). Cancelado libera o horário; os demais status, inclusive realizada e falta, continuam ocupando. É o cinto e suspensório caso uma rota esqueça de usar `tomar_slot`.

## CPF único por unidade

O índice único `uq_clientes_cpf_estabelecimento` em `clientes(cpf, estabelecimento_id)` (mesma migração) impede dois cadastros do mesmo CPF na mesma unidade. O mesmo CPF pode existir em unidades diferentes, e o login do paciente por código sempre inclui a unidade na chave. Os casos (G32) têm um índice parcial próprio, `uq_casos_aberto_por_paciente_modalidade`, que garante um único caso aberto por paciente e modalidade; a criação é idempotente e trata a corrida devolvendo o caso já aberto.

## Proxy confiável e IP do cliente

`ip_do_cliente` (`backend/app/core/ip.py`) decide qual IP usar para limites de taxa (por exemplo 20 sessões de chat por hora por IP), auditoria e registro de consentimento.

| `TRUSTED_PROXY` | Comportamento |
|---|---|
| `false` (padrão) | Usa `request.client.host` e ignora `X-Forwarded-For`, que qualquer um poderia forjar. Atrás do CapRover, todo visitante teria o IP do proxy e o limite de sessões valeria para a plataforma inteira. |
| `true` | Usa o **último** valor de `X-Forwarded-For`, o que o próprio proxy acrescentou. |

Em produção use `true`, com um único proxy confiável e a porta da API não exposta diretamente. Se entrar Cloudflare ou um segundo proxy, revise. Detalhes em `docs/deploy-configuracao.md`.
