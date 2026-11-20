export const environment = {
  production: true,
  // Mesma origem do painel: o proxy reverso encaminha /v1 para a API.
  apiUrl: '/v1',
  /**
   * Servidores Jitsi cujas salas podem ser embutidas na tela de atendimento.
   * Deve coincidir com JITSI_BASE_URL do backend: ao subir o Jitsi próprio, troque aqui antes do deploy.
   */
  jitsiOrigens: ['https://meet.jit.si'] as readonly string[],
};
