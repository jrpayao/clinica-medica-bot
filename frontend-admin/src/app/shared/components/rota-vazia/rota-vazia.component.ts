import { ChangeDetectionStrategy, Component } from '@angular/core';

/** Rota de passagem sem conteúdo: destruir a tela atual antes de ir ao destino, sem carregar nenhuma outra. */
@Component({
  selector: 'app-rota-vazia',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: '',
})
export class RotaVaziaComponent {}
