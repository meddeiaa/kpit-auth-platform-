from app.extensions import db
from app.models.audit import AuditLog
from flask import has_request_context, request


def log_audit_event(event_type, login=None, user_id=None, details=None, is_success=True):
    """
    Service centralisé pour enregistrer les événements de sécurité (Audit Trail).

    ``details`` et ``is_success`` restent dans la signature afin de préserver
    les appels existants. Le modèle AuditLog actuel ne possède pas de colonnes
    correspondantes ; l'événement reste donc la source de vérité.
    """
    try:
        # Récupération automatique de l'IP et du User-Agent de la requête HTTP
        ip_address = request.remote_addr if has_request_context() else '127.0.0.1'
        user_agent = request.headers.get('User-Agent', 'System') if has_request_context() else 'System'
        
        audit_entry = AuditLog(
            event=event_type,
            login_attempted=login,
            user_id=user_id,
            ip_address=ip_address,
            user_agent=user_agent
        )
        db.session.add(audit_entry)
        db.session.commit()
        return True
    except Exception:
        db.session.rollback()
        # Un problème d'audit ne doit pas interrompre l'opération métier.
        return False
