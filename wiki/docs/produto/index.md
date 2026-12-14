# Produto: o que é o MedBot

Esta página apresenta o MedBot, quem o usa e o que ele entrega. Serve a pessoas de produto, parceiros técnicos e a quem chega ao projeto e precisa do quadro geral antes de entrar no código.

O MedBot é um sistema de agendamento médico com IA. O paciente conversa com um assistente no portal web ou no WhatsApp, descreve o que sente, recebe a sugestão de especialidade e escolhe um horário livre. A clínica recebe a agenda organizada, o resumo da triagem e os painéis de gestão. O sistema atende várias unidades (clínicas) na mesma instalação, cada uma isolada das outras.

## Quem usa

| Perfil | Papel no sistema | Onde atua |
|---|---|---|
| Paciente | Agenda, remarca, cancela e entra na teleconsulta (papel `PACIENTE` do token) | Portal (`frontend-portal`) e WhatsApp |
| Recepcionista | Faz check-in, acompanha a fila do dia, trata a lista de espera (`RECEPCIONISTA`) | Painel administrativo (`frontend-admin`) |
| Médico | Vê a própria agenda e o resumo da triagem, atende, registra e emite documentos (`MEDICO`) | Painel administrativo |
| Gestor da unidade | Configura a clínica, usuários, catálogo, convênios e lê relatórios (`ADMIN_ESTABELECIMENTO`) | Painel administrativo |
| Administrador da plataforma | Cria unidades, controla licenças, auditoria e custo de IA (`ADMIN_GLOBAL`) | Painel administrativo, modo global |

Os papéis de equipe vêm de `backend/app/models/usuario.py`. O detalhe de autenticação está em [Autenticação e papéis](../seguranca/autenticacao.md).

## Proposta de valor

- **Agendar sem fricção:** o paciente resolve tudo conversando, sem telas de busca.
- **Triagem que chega ao médico:** o relato vira um resumo (até 200 palavras, sem diagnóstico) que o profissional lê antes da consulta.
- **Segurança do paciente em primeiro lugar:** sinais de emergência encerram o agendamento e orientam SAMU 192, com bloqueio da sessão. Ver [Emergência](../seguranca/emergencia.md).
- **Menos faltas:** lembretes por WhatsApp e e-mail, lista de espera e reagendamento automático.
- **Atendimento online:** teleconsulta em Jitsi próprio, com a marca da unidade.
- **Controle de custo de IA:** toda chamada ao modelo passa pelo `billing_service`, com limites e alertas.
- **Plataforma multiunidade:** uma instalação serve várias clínicas, cada uma com licença, marca e dados próprios.

## Capacidades principais

| Capacidade | Resumo |
|---|---|
| Chat de agendamento | Triagem, especialidade, convênio, horários e confirmação por WebSocket (portal) ou WhatsApp |
| Agenda e recepção | Calendário, check-in, fila do dia e histórico de status |
| Lembretes e confirmação | D-1 e H-2, link tokenizado de confirmar ou cancelar |
| Lista de espera e reagendamento | Oferta automática de horários liberados |
| Teleconsulta e prontuário | Sala de vídeo, registro do atendimento, receita e atestado em PDF |
| Avaliação e NPS | Nota 24 horas após o atendimento |
| Relatórios e dashboards | Ocupação, comparecimento, custo de IA, NPS |
| Plataforma | Unidades, licenças, usuários, auditoria, billing de IA |
| Casos EVS (G32, em construção) | Avaliação sem horário marcado, com triagem de risco antes do pagamento |

## Para continuar

- [Jornadas por perfil](jornadas.md): o passo a passo de cada perfil, com diagramas.
- [Funcionalidades](funcionalidades.md): catálogo por área, com o local do código.
- [EVS Saúde Digital (G32)](evs-saude-digital.md): a iniciativa em andamento.
- [Histórico de entregas](historico.md): o que cada grupo de trabalho (G0 a G32) entregou.
