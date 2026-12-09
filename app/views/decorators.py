import datetime
from functools import wraps
from flask import session, redirect, url_for, abort, jsonify, request
from app.database import db_session
from app.models.user import User


def _unauthorized_response():
    if request.path.startswith("/api/") or request.is_json:
        return jsonify({"success": False, "error": "Authentication required"}), 401
    return redirect(url_for("auth.login"))


def _get_active_session_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = db_session.query(User).filter(
        User.id == user_id,
        User.deleted_at.is_(None),
    ).first()
    if not user:
        session.clear()
        return None
    if user.locked_until and user.locked_until > datetime.datetime.utcnow():
        session.clear()
        return None
    return user


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = _get_active_session_user()
        if not user:
            return _unauthorized_response()
        return f(*args, **kwargs)
    return decorated_function


def role_required(*roles):
    """
    Decorator to restrict route access to specific roles.
    Example: @role_required('admin', 'moderator')
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user = _get_active_session_user()
            if not user:
                return _unauthorized_response()

            if user.role not in roles:
                if request.path.startswith("/api/") or request.is_json:
                    return jsonify({"success": False, "error": "Forbidden"}), 403
                abort(403)

            return f(*args, **kwargs)
        return decorated_function
    return decorator
