export const environment = {
  production: false,
  apiUrl: 'http://localhost:8100/v1',
  /** Servidores Jitsi cujas salas podem ser embutidas na tela de atendimento (https, origem exata). */
  jitsiOrigens: ['https://localhost:8443', 'https://meet.jit.si'] as readonly string[],
};
