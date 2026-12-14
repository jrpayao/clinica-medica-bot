# Telemedicina

Esta página descreve a teleconsulta do MedBot (G29): o servidor de vídeo Jitsi próprio, como as salas e os acessos são gerados, o termo de consentimento, a sala de espera, a identidade visual por unidade e as configurações envolvidas. É para quem mantém o módulo ou sobe o vídeo no servidor.

## Componentes

| Peça | Onde | Função |
|---|---|---|
| Serviço de teleconsulta | `backend/app/services/telemedicina_service.py` | Sala, link do paciente, termo, presença, registro clínico e documentos |
| Endpoints | `backend/app/api/v1/endpoints/telemedicina.py` | Rotas do paciente (`/v1/teleconsulta`), do profissional, da agenda, do papel timbrado e da marca da sala |
| Marca da sala | `backend/app/services/marca_sala_service.py` | Resposta que o Jitsi pede ao entrar na sala |
| Documentos | `backend/app/services/documentos_pdf.py`, `papel_timbrado_service.py` | Receita e atestado em PDF com papel timbrado da unidade |
| Servidor de vídeo | `infra/jitsi/` | Jitsi Meet oficial (docker-jitsi-meet, versão `stable-11509`), sem alterações no compose, mais personalização em `marca/` |

O servidor público `meet.jit.si` (padrão de `JITSI_BASE_URL`) serve só para demonstração: exige login de quem abre a sala e corta chamadas embutidas após 5 minutos.

## Ciclo de uma teleconsulta

```mermaid
sequenceDiagram
    participant P as Paciente
    participant API as API MedBot
    participant M as Profissional
    participant J as Jitsi
    P->>API: agenda atendimento ONLINE (horário com aceita_online)
    API->>API: cria Teleconsulta (sala e token do paciente)
    API->>P: link do portal por WhatsApp e e-mail
    P->>API: abre o link, aceita o termo
    Note over API: consentimento (versão, data, IP) gravado
    P->>API: sinais periódicos de presença
    API->>API: atendimento vira PRESENTE na janela
    M->>API: inicia o atendimento (EM_ATENDIMENTO)
    API->>M: URL da sala com JWT de moderador
    API->>P: URL da sala com JWT de participante
    P->>J: entra na sala
    M->>J: entra na sala
    M->>API: registro clínico e documentos
    M->>API: conclui (REALIZADA)
    API->>P: documentos baixáveis pelo link
```

Pontos de comportamento (todos em `telemedicina_service.py`):

- **Horário online.** O médico (apenas a própria agenda) ou os administradores marcam horários livres do dia como "aceita online" (`PATCH /v1/agenda/slots/online`, coluna `slots.aceita_online`). Atendimentos com `modalidade = ONLINE` ganham a teleconsulta na criação.
- **Sala.** `criar_teleconsulta` é idempotente: gera o nome da sala (`medbot-` mais 24 caracteres hexadecimais aleatórios) e o `token_paciente` (segredo do link, urlsafe de 32 bytes). O link é `PORTAL_URL/teleconsulta/<token>`.
- **Acesso por JWT.** Com `JITSI_APP_ID` e `JITSI_APP_SECRET` definidos (servidor próprio), `url_da_sala` assina um JWT HS256 válido para **uma sala só** e por 3 horas (audiência `jitsi`, claim `room`). O profissional entra como moderador; o paciente, como participante. Sem esses dois valores, a URL sai sem JWT (modo demonstração).
- **Estado = status do atendimento.** A teleconsulta não tem máquina própria: o profissional conduz o mesmo fluxo do presencial (`PRESENTE`, `EM_ATENDIMENTO`, `REALIZADA`). O paciente só recebe o endereço da sala depois de aceitar o termo **e** de o profissional iniciar o atendimento.
- **Termo de consentimento.** O texto e a versão (`TERMO_VERSAO`) ficam no serviço; o aceite grava versão, data e IP em `teleconsultas` e o primeiro aceite é o que vale. O termo informa que a chamada não é gravada e orienta ligar para o SAMU (192) em emergência. Sem aceite, `registrar_presenca` recusa.
- **Sala de espera.** O paciente vê "cedo" até 30 minutos antes do horário (`ENTRADA_ANTECIPADA_MIN`) e depois "sala de espera". A página manda um sinal de presença; vale como "na sala" por 40 segundos (`PRESENCA_VALIDA_S`). Dentro da janela, o primeiro sinal faz o check-in e muda o atendimento para `PRESENTE`, visível ao profissional.
- **Situações da página do paciente:** `AGUARDANDO_CONSENTIMENTO`, `CEDO`, `SALA_DE_ESPERA`, `EM_ANDAMENTO`, `ENCERRADA` e `CANCELADA`. O link aceita entrada até `TELECONSULTA_SALA_HORAS_APOS_FIM` horas após o fim do horário; os documentos ficam baixáveis por `TELECONSULTA_DOCUMENTOS_DIAS` dias.
- **Reenvio do link.** `POST /v1/profissional/atendimentos/{id}/enviar-link` reenvia por WhatsApp e e-mail e grava `link_enviado_em`.
- **Registro e documentos.** O profissional salva queixa, evolução e conduta (`PUT .../registro`) e emite receita ou atestado (`POST .../documentos`, conteúdo validado, PDF gerado sob demanda, código único de conferência).
- **Segurança do link.** Só o token do link autoriza as rotas públicas; o nome da sala não é entregue antes do início. O código do link é mascarado nos logs e nos eventos de erro ([LGPD e dados pessoais](../seguranca/lgpd.md)).

## Identidade visual por unidade

A unidade envia o logo em `POST /v1/estabelecimentos/meu/papel-timbrado/logo` (PNG ou JPEG até 2 MB; o arquivo é reprocessado e regravado como PNG, descartando metadados). O logo vale para os documentos e para a sala de vídeo.

Na sala, o Jitsi consulta `GET /v1/salas/marca?conferenceFqn=<sala>@<dominio>` (endereço configurado em `BRANDING_DATA_URL` pelo `configurar.py`). A API descobre a unidade dona do atendimento daquela sala e responde com o logo dela sobre um selo branco legível no fundo escuro (`GET /v1/salas/{sala}/logo.png`). Sala desconhecida ou unidade sem logo recebe a marca do MedBot. A resposta é pública (o Jitsi a busca do navegador) e não contém dado do atendimento. Por isso a API adiciona o endereço do Jitsi às origens do CORS e usa `API_PUBLIC_URL` para montar a URL do logo quando o Host da requisição não é confiável.

## Configurações relacionadas

| Variável | Uso |
|---|---|
| `JITSI_BASE_URL` | Endereço do servidor de vídeo |
| `JITSI_APP_ID`, `JITSI_APP_SECRET` | Ligam a exigência de JWT por sala (segredo igual ao `JWT_APP_SECRET` do Jitsi) |
| `PORTAL_URL` | Base do link que o paciente recebe |
| `API_PUBLIC_URL` | URL pública da API para o logo da sala |
| `TELECONSULTA_SALA_HORAS_APOS_FIM` | Prazo de entrada depois do fim do horário |
| `TELECONSULTA_DOCUMENTOS_DIAS` | Prazo de download dos documentos |

## Infraestrutura (`infra/jitsi/`)

- `configurar.py` gera o `.env` (segredos aleatórios, `ENABLE_AUTH` por JWT, sem página inicial, `BRANDING_DATA_URL`). `apontar_backend.py` copia endereço, identificador e segredo para o `backend/.env` sem imprimir o segredo. `docker-compose.override.yml` aplica a marca de `marca/` por cima do compose oficial.
- Só o profissional é moderador; ninguém cria sala avulsa; interface em português; nenhuma chamada a serviços de terceiros.
- Em produção, abra 80 e 443 (TCP) e **10000/UDP** (áudio e vídeo; não passa pelo proxy do CapRover e precisa ser exposta direto pelo serviço `jvb`). `--ip` precisa ser o IP público.
- Trocar o segredo (`--novo-segredo`) invalida os links de sala já abertos.
- Limites conhecidos (README da pasta): chamadas com mais de duas pessoas, gravação e compartilhamento de tela não foram testados; redes que bloqueiam UDP exigiriam servidor TURN, não configurado.

Passo a passo local e de produção em [Ambiente local](../operacao/ambiente-local.md) e [Deploy e produção](../operacao/deploy.md).
