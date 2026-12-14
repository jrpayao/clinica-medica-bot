# Jornadas por perfil

Esta página mostra, para cada perfil, o caminho típico dentro do MedBot, com um fluxo em diagrama. Serve a quem precisa entender o produto de ponta a ponta antes de ler a arquitetura. Os fluxos descrevem o comportamento entregue nos grupos G0 a G31; o fluxo de casos do G32 está em [EVS Saúde Digital](evs-saude-digital.md).

## Paciente

O paciente começa no chat do portal (WebSocket) ou no WhatsApp. A triagem detecta emergência antes de qualquer sugestão. Depois vêm especialidade, convênio, horários, confirmação, lembretes, a teleconsulta (se o horário aceitar online) e a avaliação.

```mermaid
flowchart TD
    A[Chat no portal ou WhatsApp] --> B[Identificação e relato dos sintomas]
    B --> C{Sinal de emergência?}
    C -- sim --> D[Orientação SAMU 192 e bloqueio do agendamento]
    C -- não --> E[Triagem e sugestão de especialidade]
    E --> F[Convênio e horários livres]
    F --> G{Há horário?}
    G -- não --> H[Convite para a lista de espera]
    G -- sim --> I[Presencial ou online]
    I --> J[Confirmação do agendamento]
    J --> K[Lembretes D-1 e H-2]
    K --> L{Online?}
    L -- sim --> M[Teleconsulta pelo link]
    L -- não --> N[Atendimento presencial]
    M --> O[Avaliação NPS 24 h depois]
    N --> O
```

Fontes: `backend/app/services/ia/chat_service.py`, `backend/app/services/ia/state_machine.py`, `backend/app/workers/lembretes.py`, `backend/app/workers/avaliacao.py`. O portal também mostra "Meus agendamentos" (`frontend-portal/src/app/features/agendamentos`).

## Recepção

A recepcionista vê a fila do dia, registra a chegada e avança o atendimento. Cancelamentos pedidos pela unidade disparam a oferta de novos horários ao paciente; recusas e falhas viram pendência na lista de espera.

```mermaid
flowchart TD
    A[Login cai em /recepcao] --> B[Painel com contadores por etapa]
    B --> C[Fila do dia]
    C --> D[Check-in: Na recepção]
    D --> E[Em atendimento]
    E --> F[Realizado ou Falta]
    C --> G[Cancelamento pela unidade]
    G --> H[Oferta de até 3 horários ao cliente]
    H -- sem resposta ou recusa --> I[Pendência em /fila-espera]
    B --> J[Lista de espera e avaliações baixas]
```

Fontes: `backend/app/api/v1/endpoints/recepcao.py`, `backend/app/services/recepcao_service.py`, `frontend-admin/src/app/features/recepcao`, `frontend-admin/src/app/features/fila-espera`.

## Médico

O médico só enxerga a própria agenda e os próprios pacientes. Antes de cada consulta lê o resumo da triagem; no atendimento online usa a sala de vídeo, registra queixa, evolução e conduta, e emite receita ou atestado em PDF.

```mermaid
flowchart TD
    A[Painel Meu dia] --> B[Resumo da triagem do paciente]
    B --> C[Iniciar atendimento]
    C --> D{Online?}
    D -- sim --> E[Sala de vídeo Jitsi]
    D -- não --> F[Atendimento presencial]
    E --> G[Registro: queixa, evolução, conduta]
    F --> G
    G --> H[Receita ou atestado em PDF]
    H --> I[Concluir atendimento]
    I --> J[Paciente baixa o PDF pela página da teleconsulta]
```

Fontes: `backend/app/api/v1/endpoints/painel_profissional.py`, `backend/app/api/v1/endpoints/telemedicina.py`, `backend/app/services/telemedicina_service.py`, `backend/app/services/documentos_pdf.py`, `frontend-admin/src/app/features/atender`, `frontend-admin/src/app/features/meus-pacientes`.

## Gestor da unidade

O gestor configura a clínica e acompanha o desempenho: dashboard do dia, agenda gerencial, relatórios, NPS, custo de IA, usuários, convênios, catálogo, vocabulário e papel timbrado dos documentos.

```mermaid
flowchart TD
    A[Login do gestor] --> B[Dashboard com KPIs e alertas]
    B --> C[Agenda gerencial e atendimentos]
    B --> D[Relatórios: ocupação, comparecimento, sintomas, fila, custo de IA]
    B --> E[NPS e comentários]
    B --> F[Cadastros: profissionais, usuários, convênios, catálogo, vocabulário]
    B --> G[Receituário: logo e rodapé dos documentos]
    B --> H[Billing de IA e limites de custo]
```

Fontes: `backend/app/api/v1/endpoints/admin_dashboard.py`, `backend/app/api/v1/endpoints/relatorios.py`, `backend/app/api/v1/endpoints/billing.py`, `frontend-admin/src/app/features`.

## Administrador da plataforma (ADMIN_GLOBAL)

Opera todas as unidades. Cria estabelecimentos (que nascem com licença em período de teste), ajusta licenças, lista usuários da plataforma, consulta a auditoria e vigia o custo de IA. Pode entrar no modo de uma clínica e voltar ao modo global.

```mermaid
flowchart TD
    A[Modo global] --> B[Dashboard da plataforma]
    A --> C[Criar estabelecimento: licença TRIAL]
    C --> D[Licença: ATIVA, EXPIRADA ou SUSPENSA]
    A --> E[Usuários de todas as unidades]
    A --> F[Auditoria de acessos e alterações]
    A --> G[Custo de IA por unidade e modelo]
    A --> H[Entrar em uma clínica]
    H --> I[Volta ao modo global]
```

Fontes: `backend/app/api/v1/endpoints/admin_plataforma.py`, `backend/app/api/v1/endpoints/estabelecimentos.py`, `backend/app/api/v1/endpoints/licenca.py`, `backend/app/services/licenca_service.py`, `frontend-admin/src/app/features/platform-dashboard`.
