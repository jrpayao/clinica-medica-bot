# MedBot — Documentação

O MedBot é uma plataforma de atendimento e agendamento médico com inteligência artificial. O paciente conversa com um assistente, recebe triagem e agenda a consulta, presencial ou por vídeo. A clínica cuida de agenda, recepção, prontuário, receitas e indicadores num só lugar. Um único servidor atende várias clínicas, e os dados de cada uma ficam separados.

Esta wiki descreve o sistema como ele está no código. Quando um documento antigo diverge do código, vale o código, e a divergência aparece marcada na página.

## Por onde começar

| Você quer… | Vá para |
|---|---|
| Entender o produto e quem usa | [Produto](produto/index.md) |
| Ver como as peças se encaixam | [Arquitetura](arquitetura/index.md) |
| Saber como os dados e os pacientes são protegidos | [Segurança](seguranca/index.md) |
| Integrar ou consultar endpoints | [API](api/index.md) |
| Trabalhar no portal ou no painel | [Frontends](frontends/index.md) |
| Rodar localmente, testar ou fazer deploy | [Operação](operacao/index.md) |
| Contribuir com código | [Desenvolvimento](desenvolvimento/index.md) |

## Documentos de referência no repositório

| Documento | Conteúdo |
|---|---|
| `CONSTITUTION.md` | Regras inegociáveis do projeto e stack fixada |
| `SPEC-MEDBOT.md` | Requisitos funcionais (formato GEARS) |
| `PLAN.md` | Plano técnico original |
| `TASK.md` | Tarefas por grupo e progresso |
| `docs/decisoes-tecnicas.md` | Decisões técnicas (ADRs) |
| `docs/deploy-configuracao.md` | Configuração obrigatória de produção |
| `docs/evs-saude-digital.md` | Proposta EVS Saúde Digital (G32) |

## Como editar esta wiki

Os arquivos ficam em `wiki/docs/`, e o menu fica em `wiki/mkdocs.yml`. Para ver localmente:

```bash
cd wiki
uvx --with mkdocs-material mkdocs serve
# abre em http://127.0.0.1:8000
```

A wiki muda junto com o código: qualquer alteração de comportamento deve atualizar a página correspondente no mesmo pull request.
