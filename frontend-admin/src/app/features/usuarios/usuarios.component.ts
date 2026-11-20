import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  inject,
  signal,
  computed,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatTableModule } from '@angular/material/table';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatChipsModule } from '@angular/material/chips';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatCardModule } from '@angular/material/card';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../../core/services/api.service';
import { AuthAdminService } from '../../core/services/auth-admin.service';
import { ToastService } from '../../core/services/toast.service';
import { ConfirmDialogComponent } from '../../shared/components/confirm-dialog/confirm-dialog.component';

interface UsuarioInterno {
  id: number;
  nome: string;
  email: string;
  role: string;
  ativo: boolean;
  estabelecimento_nome: string | null;
}

import { VocabularioService } from '../../core/services/vocabulario.service';
import { rotuloPerfil } from '../../core/services/perfil';

@Component({
  selector: 'app-usuarios',
  standalone: true,
  imports: [
    FormsModule,
    MatTableModule,
    MatButtonModule,
    MatIconModule,
    MatChipsModule,
    MatProgressSpinnerModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    MatTooltipModule,
    MatCardModule,
    MatDialogModule,
  ],
  templateUrl: './usuarios.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class UsuariosComponent implements OnInit {
  private readonly api = inject(ApiService);
  readonly auth = inject(AuthAdminService);
  private readonly toast = inject(ToastService);
  private readonly dialog = inject(MatDialog);

  readonly usuarios = signal<UsuarioInterno[]>([]);
  readonly loading = signal(false);
  readonly isGlobal = computed(() => this.auth.usuario()?.role === 'ADMIN_GLOBAL');

  readonly novoNome = signal('');
  readonly novoEmail = signal('');
  readonly novaSenha = signal('');
  readonly novoRole = signal('RECEPCIONISTA');
  readonly novoProfissionalId = signal<number | null>(null);
  readonly profissionais = signal<Array<{ id: number; nome: string }>>([]);
  readonly vocab = inject(VocabularioService);
  readonly rotuloPerfil = rotuloPerfil;
  readonly criando = signal(false);
  readonly erroForm = signal<string | null>(null);

  /** No modo plataforma a lista cobre todas as unidades: mostra de qual é cada usuário */
  readonly colunas = computed(() =>
    this.isGlobal()
      ? ['nome', 'email', 'role', 'estabelecimento', 'ativo']
      : ['nome', 'email', 'role', 'ativo', 'acoes'],
  );

  async ngOnInit(): Promise<void> {
    await this._carregar();
    if (!this.isGlobal()) {
      try {
        const lista = await firstValueFrom(
          this.api.get<Array<{ id: number; nome: string; ativo: boolean }>>('/profissionais/'),
        );
        this.profissionais.set(lista.filter((p) => p.ativo));
      } catch {
        // sem a lista, o perfil de profissional não pode ser criado; o formulário avisa ao salvar
      }
    }
  }

  private async _carregar(): Promise<void> {
    this.loading.set(true);
    try {
      const data = await firstValueFrom(this.api.get<UsuarioInterno[]>('/admin/usuarios'));
      this.usuarios.set(data);
    } catch {
      this.toast.erro('Não foi possível carregar os usuários. Tente de novo.');
    } finally {
      this.loading.set(false);
    }
  }

  async criarUsuario(): Promise<void> {
    this.erroForm.set(null);
    this.criando.set(true);
    try {
      await firstValueFrom(
        this.api.post('/admin/usuarios', {
          nome: this.novoNome(),
          email: this.novoEmail(),
          senha: this.novaSenha(),
          role: this.novoRole(),
          profissional_id: this.novoRole() === 'MEDICO' ? this.novoProfissionalId() : null,
        }),
      );
      this.novoProfissionalId.set(null);
      this.novoNome.set('');
      this.novoEmail.set('');
      this.novaSenha.set('');
      this.novoRole.set('RECEPCIONISTA');
      await this._carregar();
    } catch (e: unknown) {
      const detalhe = (e as { error?: { detail?: unknown } })?.error?.detail;
      this.erroForm.set(
        typeof detalhe === 'string'
          ? detalhe
          : this.novoRole() === 'MEDICO' && !this.novoProfissionalId()
            ? 'Escolha de quem é a agenda deste acesso.'
            : 'Erro ao criar usuário. Verifique os dados.',
      );
    } finally {
      this.criando.set(false);
    }
  }

  /** Desativar derruba o acesso da pessoa: pede confirmação antes. */
  async desativar(id: number): Promise<void> {
    const usuario = this.usuarios().find((u) => u.id === id);
    const ref = this.dialog.open(ConfirmDialogComponent, {
      data: {
        titulo: 'Desativar usuário',
        mensagem: `Deseja desativar${usuario ? ` "${usuario.nome}"` : ' este usuário'}? O acesso ao painel será encerrado.`,
        confirmLabel: 'Desativar',
        confirmColor: 'warn',
      },
    });
    if (!(await firstValueFrom(ref.afterClosed()))) return;
    await this._alterarAtivo(id, false, 'Usuário desativado.', 'Não foi possível desativar o usuário.');
  }

  async reativar(id: number): Promise<void> {
    await this._alterarAtivo(id, true, 'Usuário reativado.', 'Não foi possível reativar o usuário.');
  }

  private async _alterarAtivo(id: number, ativo: boolean, sucesso: string, falha: string): Promise<void> {
    try {
      await firstValueFrom(this.api.patch(`/admin/usuarios/${id}`, { ativo }));
      this.toast.sucesso(sucesso);
    } catch (e: unknown) {
      const detalhe = (e as { error?: { detail?: unknown } })?.error?.detail;
      this.toast.erro(typeof detalhe === 'string' ? detalhe : falha);
      return;
    }
    await this._carregar();
  }
}
