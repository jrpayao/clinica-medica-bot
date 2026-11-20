// Valores padrão de produção: a API é servida pela mesma origem do portal (proxy reverso).
// Cada implantação pode sobrescrevê-los em /config.json, sem recompilar.
export const environment = {
  production: true,
  apiUrl: '/v1',
  wsUrl: '/v1/chat/ws',
  estabelecimentoId: 1,
  jitsiHosts: ['meet.jit.si'],
};
