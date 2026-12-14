# Portal do paciente

O `frontend-portal/` é o app que o paciente abre no navegador: conversa com o assistente de agendamento, entra com CPF e código de WhatsApp, acompanha e cancela consultas e participa da teleconsulta. Esta página é para quem mantém o código do portal; convenções e build estão em [Frontends](index.md).

## Rotas

Definidas em `frontend-portal/src/app/app.routes.ts`, todas com carregamento sob demanda.

| Rota | Componente | Proteção | O que faz |
|---|---|---|---|
| `/` | redireciona para `/auth` | | |
| `/auth` | `AuthComponent` | pública | pede o CPF e o código de 6 dígitos |
| `/chat` | `ChatComponent` | pública | conversa com o assistente (aceita visitante) |
| `/agendamentos` | `AgendamentosComponent` | `authGuard` | lista e cancela as consultas do paciente |
| `/teleconsulta/:token` | `TeleconsultaComponent` | pública, pelo token do link | termo, sala de espera, vídeo e documentos |

O `chat` não exige login: o interceptor segue sem credencial quando o chat falha por sessão inválida (ver abaixo). `teleconsulta/:token` também não usa login; o token do link, gerado pelo backend, é a credencial.

## Autenticação

Fluxo do paciente (`core/services/auth.service.ts`, `features/auth/`):

1. O paciente digita o CPF (máscara aplicada na tela; o serviço recebe só os dígitos). O app chama `POST /auth/sms/request` com o CPF e o `estabelecimentoId` da configuração.
2. O backend envia um código de 6 dígitos por WhatsApp. A tela passa à etapa `codigo`.
3. `POST /auth/sms/verify` devolve o par `access_token` e `refresh_token`, guardado em `localStorage` (`access_token`, `refresh_token`) e espelhado num signal. O app segue para `/chat`.
4. Respostas 429 mostram a mensagem de espera enviada pelo backend (há limite de pedidos por CPF).

!!! warning "Divergência"
    Os endpoints e os métodos do serviço ainda se chamam "sms" (`/auth/sms/*`, `solicitarSms`, `verificarSms`), mas o canal é o WhatsApp. O nome é histórico.

### Interceptor e renovação única

`core/interceptors/auth.interceptor.ts` anexa `Authorization: Bearer` quando há token. Em um 401 (exceto nas rotas `/auth/`, para não entrar em laço) ele chama `AuthService.renovar()` e repete a requisição uma vez. O ponto-chave: `renovar()` guarda a promessa em andamento, então várias requisições que falham ao mesmo tempo **compartilham um único** `POST /auth/refresh`.

O resultado da renovação decide o que acontece:

| Situação | Efeito |
|---|---|
| Refresh aceito | novo par de tokens gravado e a requisição é repetida |
| Servidor recusa (400, 401 ou 403) | `logout()`; volta para `/auth` (no `/chat/` segue como visitante) |
| Rede caída ou 5xx | os tokens são mantidos e o signal `semConexao` fica `true`; a próxima chamada tenta de novo |

Não deslogar por falha de rede é intencional: entrar de novo custa um código por WhatsApp, limitado a 3 pedidos por 15 minutos (comentário no código).

### Guard

`authGuard` (`core/guards/auth.guard.ts`) deixa passar se a sessão é válida (access token com `exp` no futuro, lido do JWT sem validar assinatura) ou se a renovação funciona. Sem conexão mas com token guardado, também deixa passar: a tela abre e as chamadas tentam renovar. Caso contrário, redireciona para `/auth`.

## Chat com WebSocket

A tela `/chat` e o `ChatService` (`core/services/chat.service.ts`) implementam a conversa. Os detalhes do lado servidor estão em [IA, chat e triagem](../arquitetura/ia.md).

```mermaid
sequenceDiagram
    participant P as ChatComponent
    participant S as ChatService
    participant API as API REST
    participant WS as WebSocket
    P->>S: iniciar()
    S->>API: POST /chat/sessao (canal PORTAL, estabelecimento_id)
    API-->>S: session_token
    S->>WS: abre wsUrl/{session_token}
    WS-->>S: resposta, estado, quick_replies, slots_sugeridos...
    P->>S: enviar(texto) / confirmarSlot(id)
    S->>WS: {"mensagem": ...} ou {"confirmar_slot_id": ...}
```

Pontos relevantes:

- **Sessão.** `POST /chat/sessao` devolve um `session_token`, que vai no caminho da URL do WebSocket. Se a criação for recusada (por exemplo, limite de sessões), a mensagem do backend (`detail`) aparece na tela.
- **Mensagem do servidor.** O serviço traduz cada payload em sinais: `estado`, `emergencia` (marca o modo de emergência), `quickReplies` e `convenios` (botões válidos só para a pergunta atual), `slotsSugeridos` (cartões de horário), `teleconsultaLink` (quando o agendamento confirmado foi online) e `sessaoExpirada`. Quando vem `confirmacao`, ela já traz a mensagem completa e a `resposta` não é duplicada.
- **Envio.** O texto é limitado a 1000 caracteres, o mesmo teto do backend (`MAX_CARACTERES` em `chat.component.ts`). A escolha de um horário envia `confirmar_slot_id`.
- **Rolagem.** Um `effect` rola a lista ao fim quando chega mensagem ou o indicador de digitação muda.

### Reconexão automática

Quando o socket cai sem que o usuário tenha pedido, o serviço tenta reabrir a mesma sessão (o histórico fica no servidor):

| Parâmetro | Valor |
|---|---|
| Espera entre tentativas | 1 s, 2 s, 4 s, 8 s e 15 s (teto): `atrasoReconexaoMs` |
| Tentativas automáticas | 5 (`MAX_TENTATIVAS`) |
| Estabilidade | a conexão só zera o contador se receber algo do servidor ou ficar aberta 10 s (`ESTABILIDADE_MS`) |
| Esgotou | signal `conexaoPerdida`; só o botão "Reconectar" (`reconectarManual`) retoma |
| Servidor encerrou a sessão | `sessaoExpirada`: sem reconexão; só "nova conversa" resolve |

O critério de estabilidade evita um laço de 1 s contra um servidor que aceita a conexão e fecha na hora (código 1011). Eventos de conexões antigas são ignorados comparando a instância do socket (`this.ws !== ws`).

## Formatação e escape de mensagens

Os textos do assistente são exibidos com `[innerHTML]`, então passam antes por `formatarMensagemHtml` (`core/util/formatar-mensagem.ts`):

1. escapa `& < > " '` em entidades HTML;
2. só depois converte `**negrito**` em `<strong>`, linhas iniciadas por `*` ou `-` em `•` e quebras de linha em `<br>`.

Assim as únicas tags que sobram são as que o próprio formatador produz. O Angular ainda sanitiza o HTML no binding, como segunda camada. A ordem (escapar primeiro) é a regra que impede que texto gerado pela IA injete HTML; há testes em `formatar-mensagem.spec.ts`.

## Área de agendamentos

`/agendamentos` (`AgendamentosComponent`, `AgendamentoService`) lista as consultas do paciente em `GET /paciente/atendimentos` e permite cancelar em `POST /paciente/atendimentos/{id}/cancelar` com um motivo de pelo menos 3 caracteres. Detalhes:

- cada item traz `pode_cancelar` (definido pelo backend), então a tela não decide a regra de prazo;
- a data vem no horário da unidade e é formatada sem conversão de fuso (`2026-12-01` vira `01/12/2026`);
- os status AGENDADA, CONFIRMADA, REALIZADA e CANCELADA têm rótulo próprio; qualquer outro (presente, anamnese, pagamento, espera, em atendimento) aparece como "Em andamento" para o paciente;
- erro de carregamento e de cancelamento mostram mensagens em pt-BR; a recusa do backend (`detail`) é repassada.

## Teleconsulta

`/teleconsulta/:token` (`features/teleconsulta/`) é a página do paciente na consulta online; o servidor está descrito em [Telemedicina](../arquitetura/telemedicina.md). Os endpoints usados, todos sob `/teleconsulta/{token}`:

| Chamada | Quando |
|---|---|
| `GET` | primeira carga (só lê) |
| `POST /consentimento` | paciente aceita o termo |
| `POST /presenca` | consultas seguintes, enquanto a situação pode mudar (avisa que o paciente está na página) |
| `GET /documentos/{id}.pdf` | link para receita ou atestado |

O backend devolve uma `situacao` (`AGUARDANDO_CONSENTIMENTO`, `CEDO`, `SALA_DE_ESPERA`, `EM_ANDAMENTO`, `ENCERRADA`, `CANCELADA`) e a tela é derivada dela. Comportamentos do componente:

- **Aceite do termo.** O texto do termo é quebrado em parágrafos e itens numerados (`blocosDoTermo`). Se o envio do aceite falhar por rede, há até 3 tentativas com espera crescente (2 s, 4 s) antes de mostrar erro; link inválido (token desconhecido) vira a tela de link inválido.
- **Acompanhamento.** Enquanto a situação é `CEDO`, `SALA_DE_ESPERA` ou `EM_ANDAMENTO`, a página consulta o servidor a cada 30 s (`CEDO`) ou 5 s (demais). Sem conexão, tenta de novo a cada 10 s e mostra o aviso.
- **Sala de vídeo.** O servidor informa `sala_url` só depois do aceite e do início pelo profissional. A página só monta o quadro de vídeo (iframe) se a URL for `https` e o host (com porta) estiver na lista `jitsiHosts` da configuração (`salaConfiavel`); caso contrário a sala é bloqueada e nada é exibido. Isso importa porque a URL passa por `bypassSecurityTrustResourceUrl`: o bypass só vale para hosts autorizados. O quadro é criado uma única vez, para não derrubar a chamada a cada consulta.
- **Documentos.** Receita e atestado emitidos aparecem como links para o PDF.

Configurar o host do Jitsi no portal é feito em `public/config.json` (`jitsiHosts`); veja [Deploy e produção](../operacao/deploy.md).

## Service worker e PWA

O `index.html` registra `/sw.js` e declara `manifest.webmanifest` e ícones SVG. O service worker (`frontend-portal/public/sw.js`) é escrito à mão, sem biblioteca:

- pré-cache de `manifest.webmanifest` e dos ícones; a constante `CACHE_VERSION` deve ser incrementada quando a lista mudar, e caches antigos são apagados na ativação;
- só atende requisições GET da própria origem; `/v1/*` (API e WebSocket) e `/config.json` vão sempre à rede;
- navegação (HTML): rede primeiro, para nunca servir um build antigo; o `index.html` em cache só é usado se estiver offline;
- demais arquivos (com hash no nome): cache primeiro, preenchido sob demanda.

## Testes

Os specs ficam ao lado do código (`*.spec.ts`): configuração, guard, interceptor, serviços de auth, chat e agendamento, formatação, e os componentes de auth, chat e agendamentos, mais o modelo da teleconsulta. Comandos em [Testes](../operacao/testes.md).
