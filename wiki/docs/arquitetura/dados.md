# Modelo de dados

Esta página lista todas as tabelas do MedBot (`backend/app/models/`), o papel de cada uma, as relações principais e as restrições que garantem integridade, além do fluxo de migrações com Alembic. É para quem vai alterar o esquema ou escrever consultas e relatórios.

## Visão geral

Toda tabela de domínio carrega `estabelecimento_id` (a unidade, ou tenant), que é a base do isolamento entre clínicas. `Profissional` e `Convenio` seguem a mesma ideia por caminhos diferentes: o profissional se liga à unidade por tabela de junção, o convênio tem `estabelecimento_id` próprio. Datas e horas de agenda ficam como `DATE` e `TIME` locais da unidade; carimbos de auditoria usam `timestamptz`.

```mermaid
erDiagram
    ESTABELECIMENTO ||--o{ USUARIO : "equipe"
    ESTABELECIMENTO ||--|| LICENCA : "1 por unidade"
    ESTABELECIMENTO ||--o{ CLIENTE : "pacientes"
    ESTABELECIMENTO ||--o{ SLOT : "agenda"
    ESTABELECIMENTO ||--o{ ATENDIMENTO : ""
    ESTABELECIMENTO ||--o{ SESSAO_CHAT : ""
    ESTABELECIMENTO ||--o{ CASO : ""
    ESTABELECIMENTO }o--o{ PROFISSIONAL : "profissional_estabelecimentos"
    USUARIO }o--o| PROFISSIONAL : "papel MEDICO"
    PROFISSIONAL ||--o{ SLOT : "horarios"
    SLOT ||--o{ ATENDIMENTO : "no maximo 1 ativo"
    CLIENTE ||--o{ ATENDIMENTO : ""
    PROFISSIONAL ||--o{ ATENDIMENTO : ""
    ATENDIMENTO ||--o| TELECONSULTA : "se ONLINE"
    ATENDIMENTO ||--o| REGISTRO_CLINICO : ""
    ATENDIMENTO ||--o{ DOCUMENTO_CLINICO : "receita, atestado"
    CLIENTE ||--o{ CASO : ""
    CLIENTE ||--o{ SESSAO_CHAT : "quando identificado"
    SESSAO_CHAT ||--o{ TOKEN_USAGE : "billing de IA"
```

## Tabelas por área

### Plataforma e unidades

| Tabela | Model | Finalidade e relações |
|---|---|---|
| `estabelecimentos` | `EstabelecimentoSaude` | Tenant raiz. CNPJ e `slug` únicos; tipo; plano; rótulos de vocabulário (`label_*`); fuso (`timezone`); `whatsapp_instance` única; dados do responsável; `rede_id` opcional |
| `redes_estabelecimentos` | `RedeEstabelecimentos` | Agrupa unidades de uma mesma organização (CNPJ da holding opcional e único) |
| `licencas` | `Licenca` | Assinatura da unidade, 1 para 1 (`estabelecimento_id` único): plano, status, validade, suspensão, campos reservados para gateway de pagamento |
| `usuarios` | `Usuario` | Equipe interna. E-mail único, `senha_hash`, papel, `profissional_id` (para `MEDICO`) e `estabelecimento_id` (nulo só para `ADMIN_GLOBAL`) |
| `configuracoes_plataforma` | `ConfigPlataforma` | Chave e valor JSONB para ajustes globais (hoje, limites de billing) |
| `auditoria_acoes` | `AuditoriaAcao` | Trilha de ações administrativas: quem, qual ação, unidade, entidade, detalhes e IP |

### Cadastros

| Tabela | Model | Finalidade e relações |
|---|---|---|
| `especialidades` | `Especialidade` | Especialidades da unidade (cor e ícone) |
| `profissionais` | `Profissional` | Profissional de saúde: registro profissional único, especialidade, duração padrão da consulta |
| `profissional_estabelecimentos` | `ProfissionalEstabelecimento` | Junção N para N entre profissional e unidade, com duração por unidade. Única por par |
| `clientes` | `Cliente` | Paciente da unidade. CPF único dentro da unidade; convênio legado em texto e `convenio_id` |
| `convenios` | `Convenio` | Convênios aceitos pela unidade |
| `convenio_planos` | `ConvenioPlano` | Planos de um convênio |
| `cliente_convenios` | `ClienteConvenio` | Carteirinhas do paciente (várias; uma principal) |
| `tipo_atendimentos` | `TipoAtendimento` | Catálogo de serviços da unidade: duração e preço |
| `profissional_tipo_atendimentos` | tabela de associação | Quais serviços cada profissional oferece |

### Agenda e atendimento

| Tabela | Model | Finalidade e relações |
|---|---|---|
| `slots` | `Slot` | Horário de um profissional: data, início, fim, status (`DISPONIVEL`, `BLOQUEADO`, `AGENDADO`, `ENCAIXE`, `RESERVADO`), `reservado_em`, `aceita_online` |
| `atendimentos` | `Atendimento` | O agendamento: slot, cliente, profissional, especialidade, tipo, status (fluxo de `AGENDADA` a `REALIZADA`, `FALTA`, `CANCELADA`), urgência, canal de origem, modalidade (`PRESENCIAL` ou `ONLINE`), motivo de cancelamento, resumo de triagem (JSONB), carteirinha e marcadores de envio (`lembrete_d1_enviado_em`, `lembrete_h2_enviado_em`, `resumo_enviado_em`, `avaliacao_solicitada_em`) |
| `atendimento_status_historico` | `AtendimentoStatusHistorico` | Trilha de transições de status, com usuário e observação |
| `fila_espera` | `FilaEspera` | Lista de espera: cliente, especialidade, status, horário ofertado e tentativas |
| `reagendamento_ofertas` | `ReagendamentoOferta` | Horários oferecidos após cancelamento pela unidade ou pelo médico; status de `PENDENTE` a `RESOLVIDA` |
| `avaliacoes` | `Avaliacao` | Nota de 1 a 5 e comentário, uma por atendimento |

### Chat, IA e billing

| Tabela | Model | Finalidade e relações |
|---|---|---|
| `sessoes_chat` | `SessaoChat` | Registro da conversa: token único, canal (`PORTAL` ou `WHATSAPP`), status, modelo usado. O conteúdo da conversa vive no Redis, não aqui |
| `sessoes_historico` | `SessaoHistorico` | Resumo clínico de triagens anteriores do cliente (sintomas, especialidade sugerida, urgência) |
| `token_usage` | `TokenUsage` | Uma linha por chamada de LLM: modelo, função, tokens, custo em dólares, unidade |

### Telemedicina e clínico

| Tabela | Model | Finalidade e relações |
|---|---|---|
| `teleconsultas` | `Teleconsulta` | Sala de vídeo de um atendimento online (1 para 1): `sala` e `token_paciente` únicos, consentimento (versão do termo, data, IP), presença do paciente |
| `registros_clinicos` | `RegistroClinico` | Queixa, evolução e conduta do profissional; um por atendimento |
| `documentos_clinicos` | `DocumentoClinico` | Receita ou atestado emitido; conteúdo em JSONB e `codigo` único |
| `papeis_timbrados` | `PapelTimbrado` | Logo, marca-d'água e rodapé da unidade (uma linha por unidade; a chave primária é o `estabelecimento_id`) |

### Casos (avaliação sem horário, G32)

| Tabela | Model | Finalidade e relações |
|---|---|---|
| `modalidades_unidade` | `ModalidadeUnidade` | Configuração de cada modalidade (`ASSINCRONA`, `CHAT`) por unidade: ativa, preço em centavos, prazo em horas, versão do termo. Sem linha significa desligada |
| `casos` | `Caso` | Avaliação clínica paga sem slot. Guarda cópia do preço e do prazo, status, consentimento, categoria de risco e alerta |
| `caso_status_historico` | `CasoStatusHistorico` | Trilha de transições do caso |

## Restrições e índices importantes

| Nome | Onde | Garante |
|---|---|---|
| `uq_atendimentos_slot_ativo` | `atendimentos(slot_id)` único, parcial (`status <> 'CANCELADA'`) | Um horário nunca tem dois atendimentos ativos, mesmo sob corrida (reserva atômica) |
| `uq_casos_aberto_por_paciente_modalidade` | `casos(cliente_id, estabelecimento_id, modalidade)` único, parcial (status fora de `CONCLUIDO`, `ENCERRADO_SEM_CONDUTA`, `CONVERTIDO`, `BLOQUEADO_RISCO`, `CANCELADO`) | No máximo um caso aberto por paciente, unidade e modalidade |
| `uq_clientes_cpf_estabelecimento` | `clientes(cpf, estabelecimento_id)` único | O mesmo CPF pode existir em unidades diferentes, nunca duas vezes na mesma |
| `uq_profissional_estabelecimento` | `profissional_estabelecimentos` | Um vínculo por par |
| `uq_modalidade_unidade` | `modalidades_unidade(estabelecimento_id, modalidade)` | Uma configuração por modalidade e unidade |
| `ix_slots_estabelecimento_data_status` | `slots` | Consulta da agenda do dia por unidade |
| `ix_casos_estabelecimento_status` | `casos` | Fila de casos por unidade e status |
| `ck_avaliacoes_nota` | `avaliacoes` | Nota entre 1 e 5 |
| `ck_modalidade_preco_positivo`, `ck_modalidade_prazo_positivo` | `modalidades_unidade` | Preço e prazo maiores que zero |
| Únicos de identidade | `estabelecimentos.cnpj`, `.slug`, `.whatsapp_instance`; `usuarios.email`; `profissionais.registro_profissional`; `sessoes_chat.session_token`; `teleconsultas.sala` e `.token_paciente`; `documentos_clinicos.codigo` | Identificadores que não podem repetir |

O banco é a última barreira contra corrida: a tomada de horário usa um `UPDATE` condicional (`backend/app/services/slot_reserva.py`) e o índice parcial acima. As duas regras de índice parcial foram criadas pelas migrações G31 e G32 (`9c4e7a1d5b82_g31_reserva_atomica_e_indices.py` e `a175c0de7e5a_g32_t175_triagem_de_risco.py`).

!!! warning "Divergência"
    `RedeEstabelecimentos` e `estabelecimentos.rede_id` existem no modelo e nas migrações, mas nenhum endpoint ou service os usa hoje. O agrupamento de unidades em rede é só esquema.

## Migrações com Alembic

- Configuração em `backend/alembic.ini` e `backend/alembic/env.py`. O `env.py` usa `DATABASE_URL` da aplicação e `Base.metadata`; importar `app.models.*` carrega `app/models/__init__.py`, que registra todos os models.
- As revisões ficam em `backend/alembic/versions/`, uma por entrega (por exemplo `..._g29_telemedicina.py`, `..._g32_t174_modalidades_e_casos.py`), encadeadas por `down_revision`.
- O Dockerfile da API copia `alembic/` e `alembic.ini` para a imagem, então a migração pode rodar dentro do contêiner.

Fluxo para alterar o esquema (a partir de `backend/`):

```bash
# 1. editar o model em app/models/
uv run alembic revision --autogenerate -m "descricao curta"
# 2. revisar o arquivo gerado (índices parciais e enums pedem ajuste manual)
uv run alembic upgrade head
uv run pytest tests/ -q
```

Conferir sempre a revisão gerada: índices parciais (`postgresql_where`) e tipos `ENUM` compartilhados (`create_type=False`) não saem sempre corretos do autogenerate.
