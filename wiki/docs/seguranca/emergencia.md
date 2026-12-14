# Emergência e segurança do paciente

Esta página descreve como o MedBot reconhece mensagens de risco no chat e a triagem de risco dos casos do G32 antes do pagamento, e o que acontece depois. É para quem mantém a triagem, para a equipe clínica que valida o texto e para quem precisa entender os limites do sistema.

!!! danger "Rede de segurança, não diagnóstico"
    A detecção é uma **rede de segurança** por padrões de texto. Ela não diagnostica, não substitui avaliação profissional e pode errar nos dois sentidos (deixar passar uma frase não prevista ou disparar em excesso). A decisão é determinística e auditável, sem IA. Falsos positivos têm saída para falar com a recepção; falsos negativos não têm remédio no sistema, por isso a lista de padrões deve ser revisada por quem responde clinicamente.

## Detecção (`backend/app/services/ia/triagem.py`)

`classificar_emergencia(texto)` devolve a categoria ou `None`. Não usa LLM.

1. **Normalização**: minúsculas, remoção de acentos e espaços colapsados, para que "Dor no peito" e "dor no peíto" casem igual.
2. **Padrões**: uma lista única de expressões regulares, por categoria.
3. **Precedência**: `SAUDE_MENTAL`, depois `PSICOSE`, `MANIA` e por fim `CLINICA`.

| Categoria | Exemplos de sinais | Orientação |
|---|---|---|
| `CLINICA` | dor no peito, falta de ar, convulsão, perda de consciência, AVC, hemorragia, anafilaxia, queimadura grave, envenenamento ou overdose | SAMU 192 ou UPA |
| `SAUDE_MENTAL` | ideação suicida (querer morrer, tirar a própria vida, "não aguento mais viver") | SAMU 192 e CVV 188 |
| `PSICOSE` | ouvir vozes, alucinações, perseguição forte | Pronto atendimento, UPA ou CAPS; SAMU 192 se houver risco; CVV 188 |
| `MANIA` | dias sem dormir com muita energia, pensamentos muito acelerados, gasto impulsivo junto com dias sem dormir | Pronto atendimento, UPA ou CAPS; SAMU 192 se houver risco; CVV 188 |

### Negação estreita

- **Clínica**: "não tenho falta de ar" e "sem dor no peito" não contam, mas só quando o negador vem logo antes do sintoma, na mesma oração. Vírgula, ponto e conjunções como "e", "mas" e "com" encerram a negação ("não sinto nada e desmaiei" dispara). Basta um sintoma não negado na mensagem.
- **Psicose e mania**: aceitam apenas a negação estreita ("não ouço vozes"). Os padrões são específicos de propósito: "vozes" sozinho, "perseguindo o sonho" e "não durmo direito" não disparam.
- **Ideação suicida**: **nunca é negada**. "Não quero me matar" ainda dispara, porque o custo de errar é muito maior que o de perguntar a mais. Expressões idiomáticas como "morrer de rir" ou "morrer de vergonha" são excluídas explicitamente.

## Mensagens

| Situação | Texto (trecho) |
|---|---|
| Clínica | "Ligue IMEDIATAMENTE para o SAMU: 192", ou UPA/pronto-socorro; "NÃO é possível agendar consulta" |
| Saúde mental | SAMU 192 e CVV 188 (24 horas, gratuito); tom acolhedor |
| Psicose e mania | Avaliação presencial o quanto antes; UPA ou CAPS; SAMU 192 se houver risco; CVV 188 |

Toda mensagem do chat acrescenta "Se isso foi um engano", seguido do contato da unidade (ou "fale com a recepção da clínica"), para que o paciente tenha uma saída para falar com um humano.

## No chat: bloqueio permanente da sessão

`backend/app/services/ia/chat_service.py` verifica a emergência **antes** de qualquer chamada ao LLM. Se detecta, grava `emergencia_bloqueada` na sessão e responde com a orientação. Depois disso, qualquer mensagem da sessão volta a receber a orientação e nenhum caminho de agendamento executa (`_bloqueio_emergencia` é uma defesa em profundidade). A sessão só termina quando é encerrada. Se a mensagem de emergência não conseguir o lock da sessão, o bloqueio é gravado numa chave própria no Redis (`chat:emergencia:*`) e aplicado ao carregar a sessão.

```mermaid
flowchart TD
    M[Mensagem do paciente] --> L{Sessão já bloqueada?}
    L -- sim --> O[Repete orientação de emergência]
    L -- não --> C[classificar_emergencia]
    C -- categoria --> B[Marca sessão bloqueada e responde SAMU 192 / CVV 188]
    C -- nenhuma --> LLM[Segue para a IA e o fluxo de agendamento]
    B --> O2[Agendamento bloqueado até encerrar a sessão]
```

A função `classificar_urgencia` também devolve `pode_agendar = False` para emergência; as demais urgências (baixa, média, alta) apenas priorizam.

## Casos: triagem de risco antes do pagamento (G32)

Em `backend/app/services/caso_service.py`, a triagem acontece **uma única vez por caso, antes do pagamento** (`POST /v1/paciente/casos/{id}/triagem`):

1. O paciente marca sinais (ideação suicida, alucinações, agitação sem dormir, intoxicação, emergência física); cada sinal mapeia para uma categoria. Sem sinal, a queixa em texto passa por `classificar_emergencia`.
2. Com categoria, o caso vai para `BLOQUEADO_RISCO`, com `alerta_risco` ligado e a orientação da categoria devolvida na hora. Não há transição de saída desse estado: sem cobrança e sem fila.
3. Sem risco, a triagem fica aprovada; só então o paciente pode consentir (ver [LGPD](lgpd.md)) e seguir ao pagamento. A transição para `AGUARDANDO_PAGAMENTO` exige triagem aprovada e consentimento.

```mermaid
stateDiagram-v2
    [*] --> TRIAGEM
    TRIAGEM --> BLOQUEADO_RISCO: risco detectado
    TRIAGEM --> AGUARDANDO_PAGAMENTO: triagem aprovada + consentimento
    TRIAGEM --> CANCELADO
    BLOQUEADO_RISCO --> [*]
```

!!! note "Modalidades desligadas por padrão"
    As modalidades de caso vêm desligadas e, segundo `TASK.md`, nada vai ao ar sem validação no CRM-DF e revisão jurídica. Veja [EVS Saúde Digital](../produto/evs-saude-digital.md).

!!! warning "Divergência"
    `TASK.md` ainda mostra T174 e T175 como não iniciadas (grupo G32 em 0/13), mas modalidades, casos e a triagem de risco (inclusive PSICOSE e MANIA) já existem no código. Vale o código.

### Bloqueio de 24 horas após risco

Quando um caso termina em `BLOQUEADO_RISCO`, o mesmo paciente não consegue abrir outro caso na mesma unidade, em nenhuma modalidade, pelas 24 horas seguintes. A API responde 409 com a mesma orientação do caso bloqueado. Isso impede que o paciente refaça a triagem respondendo "não" para chegar ao pagamento. O prazo conta a partir do registro da mudança de status em `caso_status_historico`.

### Escalas

No PHQ-9, qualquer resposta acima de zero no item 9 (pensamentos de morte ou de se ferir) liga `alerta_risco` no caso e devolve ao paciente a orientação de saúde mental (CVV 188 e SAMU 192). O status do caso não muda, porque o médico precisa ver o caso. Um reenvio posterior com o item 9 igual a zero não desliga o alerta.
