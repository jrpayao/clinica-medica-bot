# LGPD e dados pessoais

Esta página lista os dados pessoais que o MedBot trata, como o código os protege hoje (máscara de CPF, mascarador de logs, consentimento) e o que ainda falta para uma conformidade completa com a LGPD. É para quem mantém o backend, para o encarregado de dados da unidade e para a revisão jurídica.

!!! warning "Não é parecer jurídico"
    A página descreve o comportamento do código. A adequação à LGPD depende de decisões jurídicas e operacionais (base legal, política de retenção, encarregado) que não estão no repositório.

## Dados tratados

| Dado | Onde fica | Observação |
|---|---|---|
| CPF, nome, data de nascimento, telefone, e-mail | `clientes` (`backend/app/models/cliente.py`) | CPF em 11 dígitos, único por unidade; armazenado em texto, sem criptografia de coluna. |
| Convênio, carteirinha, nome do titular | `clientes` e tabela de carteirinhas | Dado de saúde suplementar. |
| Queixa, sintomas, atendimentos, registro clínico | atendimentos, `RegistroClinico`, casos | Dado sensível de saúde. |
| Conversas do chat | Redis (sessão) e tabelas `sessao_chat` e `sessao_historico` (`backend/app/models/`) | Podem conter queixas livres. |
| Documentos da teleconsulta (receita, atestado) | `DocumentoClinico` (conteúdo em JSON, PDF gerado na hora), baixáveis por link com validade (`TELECONSULTA_DOCUMENTOS_DIAS`) | Acesso pelo token do link. |
| Senha dos usuários | `usuarios.senha_hash` | Só hash bcrypt. |
| Código de login do paciente | Redis, só HMAC, TTL de 5 minutos | Nunca em claro. |
| IP | `consentimento_ip` e logs de auditoria | Via `ip_do_cliente`. |

## CPF mascarado

O CPF nunca sai completo nas respostas da API: o schema de saída `ClienteOut` o devolve como `123.***.***-01` (`backend/app/schemas/cliente.py`), e a agenda e a lista de espera usam o mesmo formato (`cliente_cpf_mascarado`). O CPF também não é usado como identificador no token (o `sub` do paciente é `cliente:<id>`) e o chat não revela dados do titular de um CPF informado.

## Mascarador de logs

Os logs usam structlog (`backend/app/core/logging.py`). O processador `mascarar_dados_pessoais` roda antes do renderizador e:

- aplica `mascarar` (`backend/app/core/erros.py`) a todo texto: CPF, e-mail, telefone (inclusive internacional), JWT, pares `token=`/`senha=`, o código do link `/teleconsulta/<token>` e os parâmetros de erros SQL;
- desce **recursivamente** em dicionários, listas, tuplas e conjuntos (com guarda contra ciclos e profundidade máxima de 10) e converte exceções em texto mascarado;
- mascara também as chaves;
- nunca levanta: se algo der errado, os valores saem como `[oculto]`;
- precisa rodar depois de `format_exc_info`, para mascarar o traceback.

O mesmo mascarador alimenta o envio de erros ao GlitchTip (`SENTRY_DSN`): `limpar_evento` aplica a máscara a todo o evento, descarta corpo de requisição e cookies, remove cabeçalhos sensíveis (`authorization`, `cookie`, chaves de API), e o SDK roda sem variáveis locais e sem identificação do usuário (`send_default_pii=False`).

Regra de código: não registrar telefone, CPF ou texto de mensagem em claro; o código do login nem entra no log (`login_codigo_envio_falhou` registra só o tipo do erro).

## Registros de consentimento

| Fluxo | Onde | O que grava |
|---|---|---|
| Teleconsulta | `POST /v1/teleconsulta/{token}/consentimento` | `termo_versao`, `consentimento_em`, `consentimento_ip` em `teleconsultas`. A presença do paciente só é aceita depois do consentimento. |
| Casos (G32) | `POST /v1/paciente/casos/{id}/consentimento` | `consentimento_termo_versao` (a versão do termo da modalidade na unidade), `consentimento_em`, `consentimento_ip` em `casos`. Só vale em triagem aprovada e uma única vez por caso. Sem ele, o caso não segue ao pagamento. |

A versão do termo é configurada por modalidade e unidade (`PUT /v1/modalidades/{modalidade}`), o que permite saber qual texto cada paciente aceitou.

## Outras proteções que ajudam

- Link da teleconsulta com validade e acesso aos documentos por tempo limitado.
- Ações por link tokenizado: o GET só mostra o que o link faria; a execução exige POST.
- Isolamento entre unidades e paciente restrito aos próprios dados (ver [Isolamento](isolamento.md)).
- `ADMIN_GLOBAL` que acessa uma clínica por cabeçalho gera evento de auditoria (`ACESSO_CLINICA`).

## O que está pendente

Nenhum item abaixo existe no código nem em `TASK.md` ou nos documentos de `docs/` com um número de task; é uma lacuna aberta, a planejar antes do go-live.

- **Pedidos do titular**: não há endpoint nem rotina para exportar os dados de um paciente, corrigir, anonimizar ou eliminar a pedido. Desativar um cliente (`ativo = false`) apenas bloqueia o acesso; os dados permanecem.
- **Retenção**: não há política nem job de expurgo (conversas do chat, registros clínicos, casos, logs de auditoria).
- **Criptografia de campos sensíveis**: CPF e dados clínicos ficam em texto no PostgreSQL; a proteção depende do acesso ao banco e do disco do servidor.
- **Auditoria de acesso a dado clínico**: o tipo de auditoria cobre acesso de `ADMIN_GLOBAL` e alterações administrativas. O acesso de profissionais ao caso é um requisito listado na T179 (fila de casos do médico), ainda não implementada.
- **Encarregado, política de privacidade e termos**: texto jurídico dos termos de consentimento e revisão pelo jurídico são premissa do G32 (`TASK.md`).
