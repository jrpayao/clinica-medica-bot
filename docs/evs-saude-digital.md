# EVS Saúde Digital no MedBot — proposta de implementação (G32)

> Origem: `docs/Projeto_EVS_Saude_Digital.pdf` (proposta de negócio, dezembro de 2026).
> Branch: `feature/evs-saude-digital`, a partir de `fix/hardening-seguranca`.
> Status: proposta. Os requisitos abaixo entram no `SPEC-MEDBOT.md` depois de aprovados.

## 1. O que o documento pede

Uma clínica digital com duas modalidades de atendimento **sem horário marcado**:

| Modalidade | Fluxo | Preço sugerido |
|---|---|---|
| 01 — Assíncrona | questionário adaptativo → IA organiza no prontuário → médico avalia em até 24 h | R$ 99,90 |
| 02 — Chat síncrono | anamnese com IA → médico disponível agora → chat por texto em tempo real | R$ 149,90 |

Regras de segurança do documento:

- A triagem de risco vem **antes do pagamento**.
- Emergência, ideação suicida, psicose, mania ou intoxicação geram orientação imediata (SAMU 192 ou pronto atendimento) e não entram na fila.
- A IA só coleta e organiza. Avaliação, diagnóstico e conduta são do médico.
- Não há garantia de prescrição. O médico pode interromper o fluxo, pedir complemento ou migrar para vídeo ou presencial.
- A assíncrona atende primeiro pacientes já avaliados e estáveis. Primeira avaliação complexa não segue esse fluxo automaticamente.
- Escalas validadas (GAD-7, PHQ-9, ISI, ASRS) servem de apoio, nunca de diagnóstico isolado.
- **Premissa:** nada vai ao ar antes da validação no CRM-DF e da revisão jurídica.

## 2. O que o MedBot já tem e o que falta

| Necessidade do EVS | Já existe no MedBot | Falta |
|---|---|---|
| Cadastro e identificação | cadastro pelo chat, login por código no WhatsApp, CPF mascarado | — |
| Triagem de risco | emergência com SAMU 192 e CVV 188, intoxicação e overdose, bloqueio permanente da sessão | sinais de psicose e mania; item 9 do PHQ-9 como gatilho; triagem **antes** do pagamento |
| Consentimento | termo versionado com data e IP (teleconsulta) | termo próprio de cada modalidade |
| Pagamento | status `AGUARDANDO_PAGAMENTO` e `PAGO` sem uso; campos reservados na licença | cobrança por atendimento (PIX e cartão), confirmação por webhook, reembolso |
| Atendimento sem horário | todo atendimento depende de um slot da agenda | "caso" com modalidade, prazo (SLA) e status próprios |
| Questionário e escalas | — | questionário adaptativo; PHQ-9, GAD-7, ISI e ASRS com pontuação |
| IA organiza no prontuário | resumo da triagem para o médico | anamnese estruturada com lista de lacunas |
| Prontuário e documentos | registro clínico, receita e atestado em PDF com a marca da clínica | pedido de exames; regra para controlados |
| Fila do médico | agenda do dia com resumo da triagem | fila de casos por prazo; pedir complemento; interromper ou encaminhar |
| Chat médico ↔ paciente | WebSocket só entre paciente e robô | chat humano em tempo real, gravado no prontuário |
| Migrar para vídeo | teleconsulta com Jitsi próprio | botão "migrar para vídeo" a partir do caso |
| Disponibilidade imediata | agenda por slots | médico "online agora" e roteamento |
| Administração | profissionais, auditoria, dashboards, várias clínicas | validação de CRM, repasses, indicadores por modalidade |
| Assinatura digital | sem assinatura (receita vale impressa) | ICP-Brasil; obrigatória para controlados e documentos 100% digitais |

O EVS entra como **uma unidade (estabelecimento) do MedBot**: reaproveita multiunidade, papéis, marca nos documentos, auditoria e billing de IA. As modalidades ficam **desligadas por padrão** e só são ligadas por unidade, para respeitar a premissa de validação no CRM-DF.

## 3. Requisitos (formato GEARS, para o SPEC)

- O SISTEMA DEVE permitir que cada unidade ligue ou desligue as modalidades ASSÍNCRONA e CHAT, com preço e prazo próprios. Por padrão, as duas ficam desligadas.
- QUANDO o paciente iniciar um caso, O SISTEMA DEVE aplicar a triagem de risco ANTES de oferecer o pagamento.
- QUANDO a triagem detectar emergência, ideação suicida, psicose, mania ou intoxicação, ENTÃO O SISTEMA DEVE exibir a orientação imediata (SAMU 192, CVV 188 quando couber, pronto atendimento), NÃO DEVE cobrar e NÃO DEVE colocar o caso na fila.
- QUANDO o item 9 do PHQ-9 for maior que zero, ENTÃO O SISTEMA DEVE tratar o caso como risco e alertar o médico responsável, mesmo que o restante do questionário não indique gravidade.
- O SISTEMA DEVE calcular as escalas (PHQ-9, GAD-7, ISI, ASRS) por regra fixa, sem IA, e exibi-las ao médico como apoio, com a faixa de gravidade.
- QUANDO a modalidade for ASSÍNCRONA e o paciente não tiver atendimento anterior concluído na unidade, ENTÃO O SISTEMA DEVE marcar o caso como "primeira avaliação" e permitir que o médico o converta para chat, vídeo ou presencial.
- O SISTEMA DEVE gerar, com IA e via `billing_service`, um resumo estruturado da anamnese com as informações ausentes. O resumo não contém diagnóstico nem conduta.
- O SISTEMA DEVE cobrar só depois do consentimento, e no CHAT só depois de confirmar que há médico disponível.
- QUANDO o pagamento for confirmado pelo gateway, ENTÃO O SISTEMA DEVE liberar o caso para a fila. Nenhum caso não pago entra na fila.
- O médico DEVE poder: pedir complemento ao paciente, migrar para vídeo ou presencial, encerrar sem conduta por falta de segurança (com motivo registrado), e concluir com avaliação, conduta e documentos.
- QUANDO o caso for encerrado sem conduta por decisão do médico, ENTÃO O SISTEMA DEVE seguir a política de reembolso da unidade.
- O SISTEMA DEVE gravar no prontuário toda mensagem do chat médico ↔ paciente e registrar em auditoria quem acessou o caso.
- O SISTEMA NÃO DEVE emitir receita de medicamento controlado sem assinatura digital qualificada.
- O SISTEMA DEVE alertar o médico e o gestor quando um caso assíncrono se aproximar do prazo sem avaliação.

## 4. Fatias de entrega

Cada fatia é utilizável sozinha e segue o fluxo do projeto: testes antes do código, revisão por task.

1. **Base do caso (T174–T176):** modalidades por unidade, entidade "caso", triagem ampliada e escalas com pontuação. Sem pagamento ainda.
2. **Assíncrona de ponta a ponta (T177–T179):** questionário no portal, resumo com lacunas, fila do médico, complemento e conclusão. Pagamento confirmado manualmente pela recepção, para permitir o piloto supervisionado.
3. **Pagamento (T180):** gateway real com PIX e cartão, webhook e reembolso. Depende da escolha do gateway.
4. **Chat síncrono (T181–T182):** disponibilidade do médico, roteamento, chat em tempo real e migração para vídeo.
5. **Documentos e portal (T183–T184):** pedido de exames, regra de controlados, área "meus atendimentos".
6. **Administração (T185):** validação de CRM, repasses e indicadores por modalidade.
7. **Assinatura ICP-Brasil (T186):** depende da escolha do provedor.

## 5. Decisões em aberto

| Decisão | Recomendação | Por quê |
|---|---|---|
| Gateway de pagamento | Asaas ou Mercado Pago | PIX e cartão com webhook, conta PJ simples, split para repasse a médicos |
| Provedor de assinatura ICP-Brasil | escolher na fatia 7 | só é obrigatório para controlados e documentos 100% digitais |
| Licença da escala ISI | confirmar antes de usar | PHQ-9 e GAD-7 são de uso livre; a ISI tem direitos autorais e pode exigir licença |
| Marca EVS | unidade do MedBot com a marca própria | evita outro deploy e reaproveita tudo |
| Validação CRM-DF e jurídica | fora do código; modalidades desligadas até lá | premissa do próprio documento |

## 6. Fora do escopo desta branch

Parecer jurídico, contratos, política comercial final e cadastro de CNPJ. Os preços do documento entram só como valores padrão configuráveis.
