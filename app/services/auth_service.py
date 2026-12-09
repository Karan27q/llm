import datetime
import hashlib
import hmac
import secrets
from typing import Optional, Tuple
from werkzeug.security import check_password_hash, generate_password_hash

from app.config import Config
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService


class AuthService:
    def __init__(self):
        self.user_repo = UserRepository()
        self.audit_service = AuditService()

    def hash_password(self, password: str) -> str:
        return generate_password_hash(password)

    def _is_legacy_sha256_hash(self, stored_hash: str) -> bool:
        return (
            len(stored_hash) == 64
            and all(ch in "0123456789abcdef" for ch in stored_hash.lower())
        )

    def verify_password(self, stored_hash: str, password: str) -> bool:
        if not stored_hash:
            return False
        if self._is_legacy_sha256_hash(stored_hash):
            legacy_digest = hashlib.sha256(password.encode()).hexdigest()
            return hmac.compare_digest(stored_hash.lower(), legacy_digest)
        return check_password_hash(stored_hash, password)

    def register_user(
        self,
        username: str,
        password: str,
        ip_address: str,
        email: Optional[str] = None,
        role: str = "user",
    ) -> Tuple[Optional[User], str]:
        username = username.strip()
        email = email.strip().lower() if email else None

        if not username or not password:
            return None, "Username and password are required."

        if self.user_repo.get_by_username(username):
            self.audit_service.log_event(
                user_id=None,
                action="SIGNUP_FAILED",
                ip_address=ip_address,
                details=f"Attempted registration for existing username: {username}",
            )
            return None, "Username already exists."

        if email and self.user_repo.get_by_email(email):
            self.audit_service.log_event(
                user_id=None,
                action="SIGNUP_FAILED",
                ip_address=ip_address,
                details="Attempted registration with an already-registered email address",
            )
            return None, "An account with this email already exists."

        verification_required = Config.EMAIL_VERIFICATION_REQUIRED
        password_hash = self.hash_password(password)

        user = User(
            username=username,
            password_hash=password_hash,
            email=email,
            role=role,
            is_verified=not verification_required,
            verification_token=secrets.token_hex(32) if verification_required else None,
        )

        self.user_repo.add(user)
        self.user_repo.commit()

        if verification_required:
            # Never store secret tokens in audit_logs; deliver via email provider in production.
            details = f"User {username} registered; email verification required"
        else:
            details = f"User {username} registered and auto-verified successfully"

        self.audit_service.log_event(
            user_id=user.id,
            action="SIGNUP_SUCCESS",
            ip_address=ip_address,
            details=details,
        )
        return user, ""

    def authenticate_user(self, username: str, password: str, ip_address: str) -> Tuple[Optional[User], str]:
        """Authenticate user and transparently upgrade legacy SHA-256 hashes."""
        username = username.strip()

        user = self.user_repo.get_by_username(username)
        if not user:
            self.audit_service.log_event(
                user_id=None,
                action="LOGIN_FAILED",
                ip_address=ip_address,
                details=f"Failed login attempt for non-existent username: {username}",
            )
            return None, "Invalid credentials"

        now = datetime.datetime.utcnow()
        if user.locked_until and user.locked_until > now:
            cooldown_remaining = int((user.locked_until - now).total_seconds())
            self.audit_service.log_event(
                user_id=user.id,
                action="LOGIN_LOCKED",
                ip_address=ip_address,
                details=f"Blocked login attempt for locked user {username} ({cooldown_remaining}s remaining)",
            )
            return None, f"Account is locked. Try again in {cooldown_remaining} seconds."

        if not self.verify_password(user.password_hash, password):
            # Reset stale counter if previous lockout expired
            if user.locked_until and user.locked_until <= now:
                user.failed_login_attempts = 0
                user.locked_until = None

            user.failed_login_attempts += 1
            if user.failed_login_attempts >= 5:
                user.locked_until = now + datetime.timedelta(minutes=10)
                self.user_repo.commit()
                self.audit_service.log_event(
                    user_id=user.id,
                    action="ACCOUNT_LOCKED",
                    ip_address=ip_address,
                    details=f"User {username} locked out due to 5 failed login attempts",
                )
                return None, "Account locked due to too many failed attempts. Try again in 10 minutes."

            self.user_repo.commit()
            self.audit_service.log_event(
                user_id=user.id,
                action="LOGIN_FAILED",
                ip_address=ip_address,
                details=f"Failed password verify for user {username}. Attempts: {user.failed_login_attempts}/5",
            )
            return None, "Invalid credentials"

        if not user.is_verified:
            self.audit_service.log_event(
                user_id=user.id,
                action="LOGIN_UNVERIFIED",
                ip_address=ip_address,
                details=f"Blocked login for unverified user {username}",
            )
            return None, "Please verify your email address before logging in."

        # Upgrade legacy SHA-256 hash on successful login
        if self._is_legacy_sha256_hash(user.password_hash):
            user.password_hash = self.hash_password(password)

        user.failed_login_attempts = 0
        user.locked_until = None
        self.user_repo.commit()

        self.audit_service.log_event(
            user_id=user.id,
            action="LOGIN_SUCCESS",
            ip_address=ip_address,
            details=f"User {username} logged in successfully",
        )
        return user, ""

    def verify_email(self, token: str, ip_address: Optional[str] = None) -> Optional[User]:
        if not token:
            return None
        user = self.user_repo.session.query(User).filter(
            User.verification_token == token,
            User.deleted_at.is_(None),
        ).first()

        if user:
            user.is_verified = True
            user.verification_token = None
            self.user_repo.commit()
            self.audit_service.log_event(
                user_id=user.id,
                action="EMAIL_VERIFIED",
                ip_address=ip_address,
                details=f"Email verified successfully for user {user.username}",
            )
            return user
        return None

    def request_password_reset(self, email: str, ip_address: Optional[str] = None) -> bool:
        email = email.strip().lower()
        user = self.user_repo.get_by_email(email)
        if not user:
            return False

        user.reset_token = secrets.token_hex(32)
        user.reset_token_expires = datetime.datetime.utcnow() + datetime.timedelta(hours=1)
        self.user_repo.commit()

        # Never log raw reset tokens to audit_logs
        self.audit_service.log_event(
            user_id=user.id,
            action="PASSWORD_RESET_REQUESTED",
            ip_address=ip_address,
            details=f"Password reset token generated for user {user.username}",
        )
        return True

    def is_reset_token_valid(self, token: str) -> bool:
        if not token:
            return False
        now = datetime.datetime.utcnow()
        user = self.user_repo.session.query(User).filter(
            User.reset_token == token,
            User.reset_token_expires > now,
            User.deleted_at.is_(None),
        ).first()
        return user is not None

    def confirm_password_reset(
        self, token: str, new_password: str, ip_address: Optional[str] = None
    ) -> Optional[User]:
        if not token:
            return None
        now = datetime.datetime.utcnow()
        user = self.user_repo.session.query(User).filter(
            User.reset_token == token,
            User.reset_token_expires > now,
            User.deleted_at.is_(None),
        ).first()

        if user:
            user.password_hash = self.hash_password(new_password)
            user.reset_token = None
            user.reset_token_expires = None
            user.failed_login_attempts = 0
            user.locked_until = None
            self.user_repo.commit()

            self.audit_service.log_event(
                user_id=user.id,
                action="PASSWORD_RESET_SUCCESS",
                ip_address=ip_address,
                details=f"Password successfully reset for user {user.username}",
            )
            return user
        return None

    def unlock_user(self, user_id: int, ip_address: Optional[str] = None) -> bool:
        user = self.user_repo.get_by_id(user_id)
        if user:
            user.failed_login_attempts = 0
            user.locked_until = None
            self.user_repo.commit()
            self.audit_service.log_event(
                user_id=user.id,
                action="ACCOUNT_UNLOCKED",
                ip_address=ip_address,
                details=f"Unlocked user {user.username}",
            )
            return True
        return False

    def change_user_role(
        self, user_id: int, new_role: str, ip_address: Optional[str] = None
    ) -> bool:
        if new_role not in ["user", "moderator", "admin"]:
            return False
        user = self.user_repo.get_by_id(user_id)
        if user:
            old_role = user.role
            user.role = new_role
            self.user_repo.commit()
            self.audit_service.log_event(
                user_id=user.id,
                action="ROLE_CHANGED",
                ip_address=ip_address,
                details=f"Changed user {user.username} role from {old_role} to {new_role}",
            )
            return True
        return False
