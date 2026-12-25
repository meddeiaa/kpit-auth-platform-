import {
  HttpInterceptorFn,
  HttpErrorResponse
} from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { MatSnackBar } from '@angular/material/snack-bar';
import { catchError, throwError } from 'rxjs';

import { AuthService } from '../services/auth.service';

/**
 * Interceptor Auth — Layer 1
 *
 * REQUEST  : ajoute Authorization: Bearer <access_token>
 * RESPONSE : si JWT invalide/expiré (401 ou 422 explicitement JWT) → logout
 *             ; un 422 métier (ex. validation Robot) reste dans la page
 */
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const authService = inject(AuthService);
  const router = inject(Router);
  const snackBar = inject(MatSnackBar);

  const token = authService.getToken();
  const requestHasToken = !!token;

  // --- REQUEST : attacher le Bearer ---
  let authReq = req;
  if (token) {
    authReq = req.clone({
      setHeaders: {
        Authorization: `Bearer ${token}`
      }
    });
  }

  // --- RESPONSE : surveiller 401 / 422 ---
  return next(authReq).pipe(
    catchError((error: HttpErrorResponse) => {
      const url = req.url || '';

      // Ne pas déconnecter sur échec de login/register (mauvais mdp = 401 aussi)
      const isAuthEntryPoint =
        url.includes('/auth/login') || url.includes('/auth/register');

      // Un 422 est aussi utilisé par /tests/generate pour signaler qu'un
      // script Robot généré est invalide. Il ne faut surtout pas supprimer
      // la session dans ce cas. On ne traite un 422 comme JWT uniquement si
      // le backend parle explicitement de token/JWT/authorization.
      const errorPayload = error.error;
      const errorText = typeof errorPayload === 'string'
        ? errorPayload
        : `${errorPayload?.msg || ''} ${errorPayload?.message || ''} ${errorPayload?.error || ''}`;
      const isJwt422 = error.status === 422 &&
        /jwt|token|authorization|subject/i.test(errorText);
      const isUnauthorized = error.status === 401 || isJwt422;

      // Une réponse "Missing Authorization Header" signifie que cette
      // requête est partie sans JWT. Ne pas effacer une session locale dans
      // ce cas : une autre requête ou un bundle ancien peut avoir contourné
      // l'ajout du header. La génération affiche alors son erreur au lieu de
      // déconnecter silencieusement l'utilisateur.
      if (isUnauthorized && !isAuthEntryPoint && requestHasToken) {
        // Évite boucle si déjà sur login
        const alreadyOnLogin = router.url.startsWith('/login');

        authService.logout();

        if (!alreadyOnLogin) {
          snackBar.open(
            'Session expired or invalid. Please sign in again.',
            'Close',
            {
              duration: 4500,
              horizontalPosition: 'right',
              verticalPosition: 'top',
              panelClass: ['snackbar-warning']
            }
          );
          router.navigate(['/login']);
        }
      }

      return throwError(() => error);
    })
  );
};
