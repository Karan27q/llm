import datetime
import hmac
import os
import secrets
import threading
import click
from flask import Flask, session, request, jsonify, render_template_string
from werkzeug.middleware.proxy_fix import ProxyFix
from app.config import Config
from app.database import db_session, init_db
from app.extensions import limiter


def get_csrf_token() -> str:
    """Return or create a per-session CSRF token."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["csrf_token"] = token
    return token


def create_app():
    Config.validate_runtime_config()

    # Configure template folder to be in the workspace root
    template_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "templates"))

    app = Flask(__name__, template_folder=template_dir)
    app.config.from_object(Config)

    if Config.TRUSTED_PROXY_COUNT > 0:
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=Config.TRUSTED_PROXY_COUNT,
            x_proto=Config.TRUSTED_PROXY_COUNT,
            x_host=Config.TRUSTED_PROXY_COUNT,
        )

    # Session Expiration Configuration (15 minutes of inactivity)
    app.config["PERMANENT_SESSION_LIFETIME"] = datetime.timedelta(minutes=15)

    # Configure Secure Cookie Settings
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = Config.SESSION_COOKIE_SECURE

    # Initialize extensions
    limiter.init_app(app)

    # Initialize database (run migrations only when configured)
    init_db(run_migrations=Config.AUTO_RUN_MIGRATIONS)

    @app.context_processor
    def inject_csrf_token():
        return {"csrf_token": get_csrf_token}

    @app.before_request
    def enforce_session_and_csrf():
        session.permanent = True
        get_csrf_token()

        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            expected = session.get("csrf_token")
            provided = request.headers.get("X-CSRF-Token")
            if not provided:
                provided = request.form.get("csrf_token")
            if not provided and request.is_json:
                json_body = request.get_json(silent=True)
                if isinstance(json_body, dict):
                    provided = json_body.get("csrf_token")

            if not expected or not provided or not hmac.compare_digest(str(expected), str(provided)):
                if request.path.startswith("/api/") or request.is_json:
                    return jsonify({"success": False, "error": "CSRF validation failed"}), 403
                return jsonify({"success": False, "message": "CSRF validation failed. Please refresh and try again."}), 403

    # Security Headers after_request middleware
    @app.after_request
    def apply_security_headers(response):
        csp_policies = [
            "default-src 'self'",
            "script-src 'self' 'unsafe-inline' cdn.jsdelivr.net cdnjs.cloudflare.com",
            "style-src 'self' 'unsafe-inline' fonts.googleapis.com cdnjs.cloudflare.com",
            "font-src 'self' fonts.gstatic.com cdnjs.cloudflare.com",
            "img-src 'self' data: https:",
            "connect-src 'self'",
            "frame-ancestors 'none'",
        ]
        response.headers["Content-Security-Policy"] = "; ".join(csp_policies)

        if Config.SESSION_COOKIE_SECURE or request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"

        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        return response

    # Register blueprints
    from app.views.auth import auth_bp
    from app.views.chat import chat_bp
    from app.views.ai import ai_bp
    from app.views.users import users_bp
    from app.views.admin import admin_bp
    from app.views.audit import audit_bp

    app.register_blueprint(auth_bp, url_prefix="")
    app.register_blueprint(chat_bp, url_prefix="")
    app.register_blueprint(ai_bp, url_prefix="")
    app.register_blueprint(users_bp, url_prefix="")
    app.register_blueprint(admin_bp, url_prefix="")
    app.register_blueprint(audit_bp, url_prefix="")

    # Teardown database session
    @app.teardown_appcontext
    def shutdown_session(exception=None):
        db_session.remove()

    # Rate Monitoring System - 429 Error Handler
    @app.errorhandler(429)
    def ratelimit_handler(e):
        from app.services.audit_service import AuditService
        from flask_limiter.util import get_remote_address

        try:
            ip = get_remote_address()
            user_id = session.get("user_id")
            details = f"Rate limit exceeded: {e.description}. Route: {request.path}"
            AuditService().log_event(
                user_id=user_id,
                action="RATE_LIMIT_EXCEEDED",
                ip_address=ip,
                details=details,
            )
        except Exception as log_err:
            print(f"Warning: failed to persist rate limit audit log: {log_err}")

        if request.path.startswith("/api/") or request.is_json or request.method == "POST":
            return jsonify({
                "success": False,
                "error": "Rate Limit Exceeded",
                "message": "Too many requests. Please slow down.",
            }), 429

        return render_template_string(
            "<h1>429 - Too Many Requests</h1><p>Please wait a moment and try again.</p>"
        ), 429

    @app.cli.command("create-admin")
    @click.option("--username", prompt=True)
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    @click.option("--email", default=None)
    def create_admin_command(username, password, email):
        """Bootstrap an administrator account."""
        from app.services.auth_service import AuthService

        auth_service = AuthService()
        user, err = auth_service.register_user(
            username=username,
            password=password,
            ip_address="127.0.0.1",
            email=email,
            role="admin",
        )
        if not user:
            raise click.ClickException(err or "Failed to create admin user.")
        if not user.is_verified:
            user.is_verified = True
            user.verification_token = None
            auth_service.user_repo.commit()
        click.echo(f"Admin user '{user.username}' created successfully (id={user.id}).")

    return app


class LazyWSGIApp:
    """
    A thread-safe, lazy-loading WSGI application wrapper.
    Ensures the Flask application is only created on the first request.
    """
    def __init__(self):
        self._app = None
        self._lock = threading.Lock()

    def __call__(self, environ, start_response):
        if self._app is None:
            with self._lock:
                if self._app is None:
                    self._app = create_app()
        return self._app(environ, start_response)


app = LazyWSGIApp()
