# Autenticação e papéis

Esta página descreve como equipe e pacientes entram no MedBot, como o token é validado e revogado, e quem pode o quê em cada área da API. É para quem mexe em endpoints ou integra um cliente.

## Tokens

O JWT usa HS256 com `SECRET_KEY` (`backend/app/core/security.py`). O access token vale 15 minutos e o refresh token 7 dias (padrões de `backend/app/core/config.py`, configuráveis). Cada token carrega `sub`, `role`, `type` (`access` ou `refresh`), `tv` e, quando existe, `estabelecimento_id`; o token da equipe traz ainda `email`, `nome` e `profissional_id` (médico). Com `DEBUG=false` a API recusa subir com a chave padrão ou com menos de 32 caracteres. Trocar a chave invalida todos os tokens.

`get_current_user` rejeita token inválido, token que não seja do tipo `access` e token revogado (401).

## Login da equipe

`POST /v1/auth/login` recebe e-mail e senha (hash bcrypt). Só entra usuário ativo; falha devolve sempre a mesma mensagem ("Email ou senha incorretos"). `ADMIN_GLOBAL` não tem unidade no token base: escolhe uma com `POST /v1/admin/selecionar-estabelecimento` e volta ao modo global com `POST /v1/admin/modo-global`. Acessos de `ADMIN_GLOBAL` a uma clínica por cabeçalho podem ser auditados (`registrar_acesso_clinica`).

## Versão do token (`tv`) e revogação

```mermaid
sequenceDiagram
    participant C as Cliente
    participant A as API
    participant R as Redis
    C->>A: login
    A->>R: lê auth:tv:{sub}
    A-->>C: access + refresh com tv=N
    C->>A: chamada com access
    A->>R: lê auth:tv:{sub}
    alt tv do token = versão atual
        A-->>C: 200
    else versão mudou
        A-->>C: 401 Sessão encerrada
    end
    Note over A,R: desativar o usuário faz INCR em auth:tv:{sub}
```

- A chave é `auth:tv:<sub>` (`backend/app/services/sessao_token.py`). Token sem `tv` conta como versão 0.
- `PATCH /v1/admin/usuarios/{id}` com `ativo=false` chama `invalidar_tokens`: access e refresh emitidos antes deixam de valer na próxima chamada.
- O refresh (`POST /v1/auth/refresh`) confere também o banco: o dono precisa existir, estar ativo, manter o mesmo papel e a mesma unidade. Paciente desativado ou de outra unidade é recusado.
- Se o Redis estiver indisponível, a checagem de versão é ignorada (fail-open, com log de aviso) para não derrubar a plataforma. Por isso o Redis de produção precisa de persistência (AOF); sem ela, um reinício zera os contadores.

## Login do paciente por código no WhatsApp

Fluxo em `backend/app/services/auth_service.py`, rotas `POST /v1/auth/sms/request` e `POST /v1/auth/sms/verify` (o nome "sms" ficou, mas o canal é o WhatsApp).

```mermaid
flowchart TD
    A[Paciente informa CPF e unidade] --> B{Mais de 3 pedidos em 15 min?}
    B -- sim --> X[429]
    B -- não --> C[Gera código de 6 dígitos]
    C --> D{CPF ativo na unidade e telefone válido?}
    D -- sim --> E[Grava HMAC do código no Redis, TTL 5 min]
    D -- não --> F[Grava HMAC em chave isca, mesma resposta]
    E --> G[Envia por WhatsApp depois da resposta]
    F --> H[Não envia nada]
    G --> I[Resposta padrão: se o CPF estiver cadastrado, enviamos um código]
    H --> I
    I --> J[POST verify com código]
    J --> K{Código correto em até 5 tentativas?}
    K -- não --> Y[401 mensagem única]
    K -- sim --> L[Consome o código de forma atômica e emite tokens]
```

| Controle | Valor |
|---|---|
| Código | 6 dígitos, `secrets.randbelow` |
| Armazenamento | HMAC-SHA256 (chave do servidor + unidade + CPF + código); o Redis nunca guarda o código em claro |
| Validade (TTL) | 5 minutos |
| Tentativas de verificação | 5; ao estourar, o código é apagado |
| Limite de pedidos | 3 por CPF e unidade a cada 15 minutos, contados também para CPF desconhecido |
| Isca (decoy) | CPF desconhecido percorre o mesmo trabalho (hash e escrita no Redis) numa chave `login:isca:*`, e o envio sai da requisição; a resposta e o tempo não revelam o cadastro |
| Consumo | `GETDEL` atômico: de duas verificações simultâneas com o código certo, só uma vence |
| Erros | CPF desconhecido, código expirado e código errado têm a mesma resposta (401) |
| Cadastro | Não cria cliente: o paciente nasce pelo chat ou pela recepção |

O código é enviado pela instância de WhatsApp da unidade e nunca aparece na resposta da API nem no log.

## `sub` opaco do paciente

O token do paciente identifica o dono por `sub = "cliente:<id>"`, nunca pelo CPF. `get_cliente_atual` (`backend/app/api/v1/dependencies.py`) é o único ponto que decodifica isso: exige papel `PACIENTE_EXTERNO`, busca o cliente pelo id **e** pela unidade do token e exige `ativo`. Formato antigo (com CPF) é tratado como inválido. Paciente desativado perde o acesso na hora.

## Papéis

Constantes em `backend/app/api/v1/dependencies.py` e enum `UsuarioRole` em `backend/app/models/usuario.py`.

| Constante / valor | Quem é | O que pode |
|---|---|---|
| `ADMIN_GLOBAL` | Operador da plataforma, sem unidade própria | Tudo de plataforma: estabelecimentos, licenças, auditoria, contagem de usuários, instância de WhatsApp, limites de billing. Nas áreas de unidade, age com token escopado (`selecionar-estabelecimento`) ou com o cabeçalho `X-Estabelecimento-ID`. |
| `ADMIN_ESTABELECIMENTO` | Gestor de uma unidade | Gestão da unidade: usuários internos (cria `RECEPCIONISTA` e `MEDICO`), profissionais, especialidades, convênios, catálogo, modalidades de casos, papel timbrado, RAG, relatórios, billing da própria unidade. Não edita outros administradores. |
| `RECEPCIONISTA` | Recepção da unidade | Clientes, agenda, painel da recepção (check-in e status), lista de espera e remarcações, leitura de convênios e catálogo, geração de slots. |
| `MEDICO` | Profissional de saúde | Só a própria agenda: painel do profissional, atendimentos próprios, pacientes que já atendeu, teleconsulta (sala, registro, documentos), marcar horários online. Sem vínculo com um profissional, recebe 403. Atendimento de outro profissional se comporta como inexistente (404). |
| `ROLE_PACIENTE` = `PACIENTE_EXTERNO` | Paciente autenticado por código | Apenas `/v1/paciente/*`: os próprios atendimentos e casos. |

Agrupamentos prontos: `ROLES_EQUIPE` (os quatro papéis da equipe), `ROLES_EQUIPE_SEM_MEDICO` (sem `MEDICO`), `require_staff` e `require_staff_sem_medico`. O `PACIENTE_EXTERNO` fica de fora de `require_staff` de propósito.

!!! warning "Divergência"
    `CONSTITUTION.md` fala em 4 roles (`PACIENTE_EXTERNO`, `RECEPCIONISTA`, `MEDICO`, `ADMIN`). O código tem 5 valores: dois administradores (`ADMIN_GLOBAL` e `ADMIN_ESTABELECIMENTO`) e o paciente. Vale o código. O comentário de `ROLES_EQUIPE` ainda diz "login por SMS"; o canal é o WhatsApp.

## Matriz papel por área

Construída a partir dos `require_role`, `require_staff` e `get_cliente_atual` de cada endpoint. "Sim" é acesso à área; "Próprio" é restrito aos dados do próprio profissional ou paciente; "Leitura" é só consulta. A tabela completa por rota está em [API](../api/index.md).

| Área | ADMIN_GLOBAL | ADMIN_ESTABELECIMENTO | RECEPCIONISTA | MEDICO | PACIENTE_EXTERNO |
|---|---|---|---|---|---|
| Estabelecimentos (CRUD), licenças, auditoria, WhatsApp da unidade | Sim | Não | Não | Não | Não |
| Minha licença (`/licenca/minha`) | Sim | Sim | Sim | Sim | Não |
| Usuários internos (criar, editar) | Não (só lista) | Sim | Não | Não | Não |
| Dashboard admin, relatórios, avaliações, RAG | Sim | Sim | Não | Não | Não |
| Billing: dashboard e exportação | Sim | Sim (da unidade) | Não | Não | Não |
| Billing: alterar limites e ranking por unidade | Sim | Não | Não | Não | Não |
| Profissionais e especialidades: leitura | Sim | Sim | Sim | Sim | Não |
| Profissionais e especialidades: escrita | Sim | Sim | Não | Não | Não |
| Gerar slots de agenda | Sim | Sim | Sim | Não | Não |
| Convênios, catálogo, carteirinhas: leitura | Sim | Sim | Sim | Não | Não |
| Convênios e catálogo: escrita | Sim | Sim | Não | Não | Não |
| Carteirinhas: escrita | Sim | Sim | Sim | Não | Não |
| Clientes (cadastro) | Sim | Sim | Sim | Não | Não |
| Agenda (`/agenda/*`) | Sim | Sim | Sim | Próprio | Não |
| Painel da recepção, lista de espera, remarcações | Sim | Sim | Sim | Não | Não |
| Painel do profissional e teleconsulta (profissional) | Não | Não | Não | Próprio | Não |
| Marcar horários online | Sim | Sim | Não | Sim | Não |
| Papel timbrado | Sim | Sim | Não | Não | Não |
| Modalidades de casos: leitura | Sim | Sim | Sim | Sim | Não |
| Modalidades de casos: configurar | Sim | Sim | Não | Não | Não |
| Detalhe de caso (equipe) | Sim | Sim | Sim | Sim | Não |
| Vocabulário da unidade: leitura | Sim | Sim | Sim | Sim | Sim (qualquer token válido) |
| Vocabulário: alteração | Sim | Sim | Não | Não | Não |
| `/paciente/*` (atendimentos e casos) | Não | Não | Não | Não | Próprio |

Endpoints sem JWT: login, renovação, chat (sessão, encerramento, WebSocket), webhook do WhatsApp (protegido por segredo), ações por link tokenizado e a página pública da teleconsulta (acesso pelo token do link). Os routers de domínio ainda passam por `verificar_licenca_ativa`.
