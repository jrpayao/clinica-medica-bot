# Decisões técnicas (ADRs)

Índice das decisões de arquitetura registradas em `docs/decisoes-tecnicas.md`: uma linha por decisão, com o resumo e a situação atual conferida contra o código. É para quem precisa saber **por que** o sistema é assim antes de mudá-lo. O texto completo de cada ADR (contexto, alternativas e trade-offs) está no arquivo original: [decisoes-tecnicas.md no GitHub](https://github.com/jrpayao/clinica-medica-bot/blob/main/docs/decisoes-tecnicas.md).

Regra do arquivo: ADRs são imutáveis depois de registradas; uma mudança de rumo vira uma ADR nova. Por isso algumas entradas antigas descrevem um estado que o código já superou; a coluna "Situação" diz qual.

## Legenda de situação

| Situação | Significado |
|---|---|
| Vigente | a decisão continua valendo e é o que o código faz |
| Superada | o código seguiu outro caminho depois; a ADR vale como histórico |
| Executada | era uma ação pontual, já feita |
| Registro | documenta um episódio ou um processo, não uma regra técnica |
| Backlog | mapeada, não iniciada |

## Índice

| ADR | Título | Decisão em uma linha | Situação |
|---|---|---|---|
| 001 | FastAPI em vez de Django REST | backend em FastAPI 0.135 (WebSocket nativo, async, Pydantic v2) | Vigente |
| 002 | Dois frontends Angular separados | portal e painel são apps distintos, com deploy e superfície de ataque independentes | Vigente |
| 003 | OpenRouter como gateway de LLM | modelos acessados via OpenRouter com LangChain, troca de modelo sem mudar código | Vigente (produção) |
| 004 | Qdrant standalone para RAG | vetores dos protocolos em Qdrant próprio, não pgvector | Vigente |
| 005 | Evolution API para WhatsApp | WhatsApp self-hosted, sem custo por mensagem | Vigente |
| 006 | uv como gerenciador Python | `uv` com lockfile, nunca `pip` | Vigente |
| 007 | Estratégia de deploy em fases | Railway (demo), Hostinger KVM 4 com CapRover (MVP), mesmo VPS para multi-bot | Vigente; implantação pendente (G9) |
| 008 | Gestão de segredos por fase | variáveis do Railway nas fases 1 e 2 e do CapRover na fase 3; sem Vault no MVP | Vigente |
| 009 | Ollama local no desenvolvimento | em dev o LLM é o Ollama (`llama3.1:8b`, `nomic-embed-text`); produção segue no OpenRouter | Vigente |
| 010 | Modelo médico no Ollama | `cniongolo/biomistral:latest` para triagem e RAG, `llama3.1:8b` para o resto | Vigente |
| 011 | Máquina de estados como campo livre no Redis | MVP usa uma `etapa` livre na sessão, sem validar transições | Superada: existe `backend/app/services/ia/state_machine.py`, usado pelo chat |
| 012 | Classificação de intenção na etapa da sessão | sem classificador separado no MVP; o roteador de modelos usa a etapa | Superada em parte: o módulo `intent_classifier.py` foi criado depois |
| 013 | `temperature=0.3` fixa em todos os modelos | um valor conservador único, sem parâmetros por modelo | Superada: `prompts.py` define parâmetros por modelo (0,6 no `llama3.1:8b`; 0,2, `top_p` e `repeat_penalty` no BioMistral) e 0,3 como padrão |
| 014 | Scaffold do admin sem telas de feature | T40 concluída como estrutura; telas T41 a T46 incrementais | Superada: telas entregues (G8 100%) |
| 015 | Multi-tenancy por `hospital_id` | row-level com coluna `hospital_id` e papel `ADMIN_HOSPITAL` | Superada pela ADR-015 seguinte (mesmo número, ver nota) |
| 015 | Multi-tenancy com `EstabelecimentoSaude` | row-level por `estabelecimento_id`; papéis `ADMIN_GLOBAL` e `ADMIN_ESTABELECIMENTO`; tipo do estabelecimento em enum | Vigente |
| 016 | Tabela `licencas` separada | licença em tabela própria, 1:1 com o estabelecimento | Vigente |
| 017 | Licença por Dependency, não middleware | `verificar_licenca_ativa` aplicada nos routers de domínio; 402 e 403 distintos | Vigente |
| 018 | Quotas de plano em `config.py` | `PLANO_QUOTAS` no código, não no banco | Vigente |
| 019 | `/simplify` nos frontends | passada de qualidade nos dois frontends antes do deploy | Executada |
| 020 | Fluxo guiado de agendamento | chat em etapas, uma pergunta por vez, convênios por unidade, slot reservado até a confirmação | Vigente |
| 021 | Histórico clínico no chat | até 3 sessões anteriores do paciente entram no contexto da conversa | Vigente |
| 022 | Fila de espera inteligente | sem horário, o paciente entra na fila e é avisado por WhatsApp quando abre vaga | Vigente |
| 023 | Resumo de triagem para o médico | resumo estruturado, sem termos de diagnóstico, enviado antes da consulta | Vigente (ver ADR-038 para desvios) |
| 024 | Relatórios de saúde da unidade | endpoints agregados em `/v1/relatorios/` e tela no painel | Vigente (gráficos em HTML/CSS, ver ADR-038) |
| 025 | Reagendamento automático por WhatsApp | consulta cancelada pelo lado da unidade gera oferta de 3 horários, respondida com "1", "2" ou "3" | Vigente (ver ADR-038) |
| 026 | Avaliação pós-consulta (NPS) | pedido de nota 1 a 5 por WhatsApp após a consulta realizada | Vigente (ver ADR-038) |
| 027 | Abstração de provedor de WhatsApp | protocolo `WhatsAppProvider` com `evolution`, `uazapi`, `zapi` e `meta`, escolhido por `WHATSAPP_PROVIDER` | Vigente |
| 028 | N3 Diferenciais Enterprise | FHIR/HL7, telemedicina nativa e painel de saúde pública mapeados | Backlog (a telemedicina foi feita por outro caminho, ADR-039) |
| 029 | Plataforma multi-bot | monorepo com núcleo reutilizável, só após 3 clientes pagantes | Backlog |
| 030 | Bugs corrigidos em demonstração | quatro correções de hotfix durante uma demo ao vivo | Registro |
| 031 | Prompt do sistema em inglês | prompt em inglês com regra "uma pergunta por vez" e resposta no idioma do paciente | Vigente |
| 032 | `estabelecimento_id` via sessão Redis | o `POST /chat/sessao` autenticado guarda a unidade na sessão; o WebSocket a lê de lá | Vigente |
| 033 | Especialidade por texto livre com sinônimos | mapa de sinônimos no backend normaliza a especialidade citada | Vigente |
| 034 | `SUGERINDO_ESPECIALIDADE` sem LLM | a apresentação de horários é determinística, sem chamada de modelo | Vigente |
| 035 | Especialidades carregadas do banco por sessão | a lista vem da unidade ao criar a sessão, não de uma lista fixa | Vigente |
| 036 | Fluxo pós-slot (contato e confirmação) | estados `COLETANDO_CONTATO` e `CONFIRMANDO` com handlers dedicados, sem LLM | Superada em parte: o CPF placeholder citado não existe mais no código |
| 037 | Violação do SDD em depuração de demo | registro retroativo das mudanças feitas sem spec; exige spec aprovada antes de mexer no `chat_service.py` | Registro |
| 040 | Cache e observabilidade sem RabbitMQ | sem cache de respostas da IA; economia de tokens limitando o histórico; Redis só para checagem de licença | Vigente |
| 038 | G15: diferenciais com desvios | reagendamento na hora, gráficos em HTML/CSS, origem do cancelamento, NPS 1 a 5 | Vigente |
| 039 | Telemedicina com Jitsi Meet | estado derivado do atendimento, token no link, Jitsi próprio com identidade da marca e logo por unidade | Vigente |

!!! note "Duas ADR-015 e numeração fora de ordem"
    O arquivo tem **duas** seções `ADR-015` (a primeira, com `hospital_id`, foi substituída pela segunda, com `estabelecimento_id`) e a ADR-040 aparece antes da ADR-038. Para citar sem ambiguidade, diga "ADR-015 (EstabelecimentoSaude)". Não há ADR-041 em diante.

## Como usar

- Antes de mudar uma regra, procure a ADR correspondente e confira se ela é vigente ou superada.
- Decisão nova, não prevista no `PLAN.md`: acrescente uma `ADR-NNN` ao final do arquivo original (nunca edite uma antiga) com data, contexto, decisão, justificativa, alternativas, trade-offs e aprovação. O processo completo está em [Desenvolvimento](index.md).
- A decisão de produto e a regra de segurança de cada área estão nas páginas de [Arquitetura](../arquitetura/index.md) e [Segurança](../seguranca/index.md).
