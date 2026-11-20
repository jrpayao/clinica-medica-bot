import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { Router, RouterLink, RouterOutlet } from '@angular/router';
import { AuthService } from './core/services/auth.service';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink],
  templateUrl: './app.html',
  styleUrl: './app.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class App {
  protected readonly title = signal('MedBot');
  protected readonly auth = inject(AuthService);
  private readonly router = inject(Router);

  protected async sair(): Promise<void> {
    this.auth.logout();
    await this.router.navigateByUrl('/auth');
  }
}
