"""
Service de détection d'anomalies de connexion.

Fonctionnalités :
- Isolation Forest entraîné séparément pour chaque utilisateur ;
- encodage cyclique de l'heure et du jour de la semaine ;
- compteur d'échecs récent séparé par utilisateur et par IP ;
- protection contre les attaques ciblées et le password spraying ;
- fallback heuristique lorsque l'historique normal est insuffisant.

Contrat public conservé pour auth.py :
    anomaly_detector.evaluate_connection(...) -> (score, is_anomaly)
"""

from datetime import datetime, timedelta
import logging
import math

import numpy as np
from sklearn.ensemble import IsolationForest

from app.models.audit import AuditLog


logger = logging.getLogger(__name__)


class AnomalyDetectorService:
    """Évalue le risque comportemental d'une tentative de connexion."""

    def __init__(
        self,
        contamination: float = 0.1,
        min_samples_required: int = 5,
        history_limit: int = 100,
        failure_window_minutes: int = 6,
        user_failure_threshold: int = 3,
        ip_failure_threshold: int = 10,
        risk_threshold: float = 0.65,
    ):
        # Configuration Isolation Forest.
        self.contamination = contamination
        self.n_estimators = 100
        self.random_state = 42

        # Configuration du profil comportemental.
        self.min_samples_required = min_samples_required
        self.history_limit = history_limit

        # Configuration de la détection des échecs.
        self.failure_window_minutes = failure_window_minutes
        self.user_failure_threshold = user_failure_threshold
        self.ip_failure_threshold = ip_failure_threshold

        # Seuil métier final : au-delà, auth.py peut déclencher la 2FA.
        self.risk_threshold = risk_threshold

    @staticmethod
    def _extract_features(
        timestamp: datetime,
        is_success: bool,
        recent_failures_by_user: int,
        recent_failures_by_ip: int,
    ) -> list[float]:
        """
        Transforme une connexion en vecteur numérique.

        Vecteur retourné :
        [hour_sin, hour_cos, day_sin, day_cos,
         success, failures_by_user, failures_by_ip]

        L'heure et le jour sont cycliques : 23:54 et 00:06 restent proches,
        tout comme dimanche et lundi.
        """
        hour_decimal = timestamp.hour + (timestamp.minute / 60.0)
        hour_angle = 2.0 * math.pi * hour_decimal / 24.0

        # datetime.weekday(): lundi=0, dimanche=6.
        day_angle = 2.0 * math.pi * timestamp.weekday() / 7.0

        success_int = 1 if is_success else 0

        return [
            math.sin(hour_angle),
            math.cos(hour_angle),
            math.sin(day_angle),
            math.cos(day_angle),
            float(success_int),
            float(recent_failures_by_user),
            float(recent_failures_by_ip),
        ]

    def _get_recent_failures_by_user(
        self,
        login_attempted: str,
        minutes: int | None = None,
    ) -> int:
        """Compte les échecs récents visant précisément ce login."""
        window = minutes or self.failure_window_minutes
        since_time = datetime.utcnow() - timedelta(minutes=window)

        return AuditLog.query.filter(
            AuditLog.login_attempted == login_attempted,
            AuditLog.event == "LOGIN_FAILED",
            AuditLog.timestamp >= since_time,
        ).count()

    def _get_recent_failures_by_ip(
        self,
        ip_address: str,
        minutes: int | None = None,
    ) -> int:
        """Compte les échecs récents provenant de cette adresse IP."""
        window = minutes or self.failure_window_minutes
        since_time = datetime.utcnow() - timedelta(minutes=window)

        return AuditLog.query.filter(
            AuditLog.ip_address == ip_address,
            AuditLog.event == "LOGIN_FAILED",
            AuditLog.timestamp >= since_time,
        ).count()

    def _fallback_score(
        self,
        login_attempted: str,
        failures_by_user: int,
        failures_by_ip: int,
        is_success: bool,
        training_samples: int,
    ) -> tuple[float, bool]:
        """Décision de démarrage lorsque le profil normal est trop petit."""
        if failures_by_user >= self.user_failure_threshold:
            score, is_anomaly = 0.85, True
        elif failures_by_ip >= self.ip_failure_threshold:
            score, is_anomaly = 0.75, True
        elif not is_success:
            score, is_anomaly = 0.45, False
        else:
            score, is_anomaly = 0.10, False

        logger.info(
            "[ML] source=FALLBACK user=%s training_samples=%d "
            "failures_by_user=%d failures_by_ip=%d score=%.2f "
            "threshold=%.2f is_anomaly=%s",
            login_attempted,
            training_samples,
            failures_by_user,
            failures_by_ip,
            score,
            self.risk_threshold,
            is_anomaly,
        )
        return score, is_anomaly

    def evaluate_connection(
        self,
        login_attempted: str,
        ip_address: str,
        is_success: bool,
    ) -> tuple[float, bool]:
        """
        Évalue une tentative de connexion.

        Le profil ML est séparé par utilisateur. Les échecs sont ensuite
        analysés à deux niveaux : compte ciblé et IP source.
        """
        now = datetime.utcnow()

        failures_by_user = self._get_recent_failures_by_user(login_attempted)
        failures_by_ip = self._get_recent_failures_by_ip(ip_address)

        current_features = self._extract_features(
            timestamp=now,
            is_success=is_success,
            recent_failures_by_user=failures_by_user,
            recent_failures_by_ip=failures_by_ip,
        )

        # Profil normal INDIVIDUEL : seules les connexions réussies de ce
        # login sont utilisées pour entraîner son modèle.
        success_logs = (
            AuditLog.query.filter_by(
                event="LOGIN_SUCCESS",
                login_attempted=login_attempted,
            )
            .order_by(AuditLog.timestamp.desc())
            .limit(self.history_limit)
            .all()
        )

        training_samples = len(success_logs)
        if training_samples < self.min_samples_required:
            return self._fallback_score(
                login_attempted=login_attempted,
                failures_by_user=failures_by_user,
                failures_by_ip=failures_by_ip,
                is_success=is_success,
                training_samples=training_samples,
            )

        # Les événements LOGIN_SUCCESS définissent le comportement normal.
        # Les deux compteurs valent donc zéro dans les exemples d'entraînement.
        X_train = np.array(
            [
                self._extract_features(
                    timestamp=log.timestamp,
                    is_success=True,
                    recent_failures_by_user=0,
                    recent_failures_by_ip=0,
                )
                for log in success_logs
            ],
            dtype=float,
        )

        model = IsolationForest(
            n_estimators=self.n_estimators,
            contamination=self.contamination,
            random_state=self.random_state,
        )
        # Les features constantes sur l'historique (ex: success=1, failures=0)
        # ne portent aucune information pour Isolation Forest : on ne l'entraîne
        # et ne le score que sur les colonnes réellement variables.
        varying_columns = np.flatnonzero(np.std(X_train, axis=0) > 1e-9)
        if varying_columns.size == 0:
            return self._fallback_score(
                login_attempted=login_attempted,
                failures_by_user=failures_by_user,
                failures_by_ip=failures_by_ip,
                is_success=is_success,
                training_samples=training_samples,
            )
        model.fit(X_train[:, varying_columns])

        current_array = np.asarray(current_features, dtype=float)[varying_columns]
        raw_score = float(model.decision_function([current_array])[0])
        normalized_score = float(
            np.clip(0.5 - (raw_score * 2.0), 0.0, 1.0)
        )

        # Règles de sécurité complémentaires.
        # 1. Trois échecs sur le même compte : protection ciblée stricte.
        if failures_by_user >= self.user_failure_threshold:
            normalized_score = max(normalized_score, 0.85)

        # 2. Beaucoup d'échecs sur une IP : possible password spraying.
        # Le seuil IP est plus élevé pour limiter les faux positifs sur les
        # réseaux partagés (entreprise, université, café, NAT...).
        elif failures_by_ip >= self.ip_failure_threshold:
            normalized_score = max(normalized_score, 0.75)

        # 3. Échec consécutif sur un compte, sans atteindre le seuil strict.
        elif not is_success and failures_by_user >= 1:
            normalized_score = max(normalized_score, 0.60)

        normalized_score = round(normalized_score, 2)
        is_anomaly = normalized_score >= self.risk_threshold

        logger.info(
            "[ML] source=ISOLATION_FOREST user=%s training_samples=%d "
            "features=%s raw_score=%.6f score=%.2f threshold=%.2f "
            "failures_by_user=%d failures_by_ip=%d is_anomaly=%s",
            login_attempted,
            training_samples,
            current_features,
            raw_score,
            normalized_score,
            self.risk_threshold,
            failures_by_user,
            failures_by_ip,
            is_anomaly,
        )

        return normalized_score, is_anomaly


# Singleton importé par auth.py.
anomaly_detector = AnomalyDetectorService()
