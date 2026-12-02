"""
Authentication and Role-Based Access Control (RBAC) Service for Matsya (powered by ORCA).

Supports:
- User registration (Email/Phone + Password + Role) with password salt + hashing
- User login & Bearer JWT token generation
- Role verification (USER, GOVERNMENT, SUPER_ADMIN)
- Synchronized database persistence (PostgreSQL/SQLite) with in-memory caching
"""
import hashlib
import hmac
import json
import logging
import math
import os
import base64
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.core.brand import APP_NAME, DEMO_ADMIN_EMAIL, DEMO_FISHERMAN_EMAIL, DEMO_OFFICER_EMAIL
from app.models.user_models import RegisterRequest, UserProfile, UserRole
from app.core.phone import normalize_phone_number, phone_lookup_variants

logger = logging.getLogger(__name__)

OTP_LENGTH = 6
OTP_EXPIRY_MINUTES = 10
OTP_EXPIRY_SECONDS = OTP_EXPIRY_MINUTES * 60
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 60


class EmailVerificationRequiredError(Exception):
    """Raised when a user with an unverified email attempts to sign in."""

    def __init__(
        self,
        email: str,
        resend_cooldown_seconds: int = OTP_RESEND_COOLDOWN_SECONDS,
        message: str = "Please verify your email address using the 6-digit code sent to your inbox.",
    ):
        super().__init__(message)
        self.email = email
        self.resend_cooldown_seconds = max(0, resend_cooldown_seconds)
        self.message = message


class OtpCooldownError(Exception):
    """Raised when an OTP resend is requested before the 60-second cooldown expires."""

    def __init__(self, retry_after_seconds: int, message: Optional[str] = None):
        wait = max(1, retry_after_seconds)
        msg = message or f"Please wait {wait} seconds before requesting a new verification code."
        super().__init__(msg)
        self.retry_after_seconds = wait
        self.message = msg


class OtpAttemptsExceededError(Exception):
    """Raised when the maximum number of OTP verification attempts (5) is exhausted."""

    def __init__(
        self,
        message: str = "Maximum verification attempts (5) reached. Please request a new verification code.",
    ):
        super().__init__(message)
        self.message = message


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _generate_email_otp() -> str:
    return f"{secrets.randbelow(1_000_000):0{OTP_LENGTH}d}"


def _hash_email_otp(user_id: str, email: str, code: str) -> str:
    material = f"email-otp:{user_id}:{email.strip().lower()}:{code.strip()}".encode("utf-8")
    return hmac.new(JWT_SECRET.encode("utf-8"), material, hashlib.sha256).hexdigest()

ENVIRONMENT = (os.getenv("APP_ENV") or os.getenv("ENVIRONMENT", "development")).lower()
_raw_jwt_secret = os.getenv("JWT_SECRET_KEY") or os.getenv("JWT_SECRET") or os.getenv("ORCA_JWT_SECRET")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRY_SECONDS = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60")) * 60

if JWT_ALGORITHM != "HS256":
    raise RuntimeError("Matsya currently supports JWT_ALGORITHM=HS256 only.")
if not _raw_jwt_secret:
    if ENVIRONMENT in {"production", "prod"}:
        raise RuntimeError("JWT_SECRET_KEY is required in production.")
    _raw_jwt_secret = "development-only-change-me"
    logger.warning("JWT_SECRET_KEY is not set; using a development-only secret.")
JWT_SECRET: str = _raw_jwt_secret


import bcrypt


def _bcrypt_rounds() -> int:
    try:
        return max(10, min(14, int(os.getenv("BCRYPT_ROUNDS", "10"))))
    except ValueError:
        return 10


def hash_password(password: str, salt: Optional[str] = None) -> Tuple[str, str]:
    """
    Hashes password using Bcrypt with configurable adaptive work factor (default 10 rounds).
    Returns (bcrypt_hash_str, salt_str).
    """
    pwd_bytes = password.encode("utf-8")
    rounds = _bcrypt_rounds()
    if salt:
        try:
            salt_bytes = salt.encode("utf-8")
        except Exception:
            salt_bytes = bcrypt.gensalt(rounds=rounds)
    else:
        salt_bytes = bcrypt.gensalt(rounds=rounds)

    hashed = bcrypt.hashpw(pwd_bytes, salt_bytes)
    return hashed.decode("utf-8"), salt_bytes.decode("utf-8")


def verify_password(password: str, hashed: str, salt: str) -> bool:
    """
    Verifies candidate password against stored Bcrypt hash with legacy SHA-256 fallback.
    """
    try:
        pwd_bytes = password.encode("utf-8")
        hashed_bytes = hashed.encode("utf-8")
        if hashed.startswith("$2b$") or hashed.startswith("$2a$") or hashed.startswith("$2y$"):
            return bcrypt.checkpw(pwd_bytes, hashed_bytes)
        
        # Legacy fallback if existing SHA-256 hash was stored
        legacy_hash = hashlib.sha256((password + salt).encode("utf-8")).hexdigest()
        return hmac.compare_digest(legacy_hash, hashed)
    except Exception:
        return False


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def create_token(
    user_id: str,
    role: str,
    email_or_phone: str = "",
    user_agent: str = "",
    ip_address: str = "",
    db: Optional[Any] = None,
    approx_location: Optional[str] = None,
) -> str:
    """Generate a standards-compliant, minimal HS256 JWT and persist DeviceSession."""
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "role": role,
        "exp": int(time.time()) + JWT_EXPIRY_SECONDS,
        "iat": int(time.time()),
        "jti": str(uuid.uuid4()),
    }
    header_b64 = _b64url(json.dumps(header, separators=(",", ":")).encode())
    payload_b64 = _b64url(json.dumps(payload, separators=(",", ":")).encode())
    signing_input = f"{header_b64}.{payload_b64}".encode()
    signature = _b64url(hmac.new(JWT_SECRET.encode(), signing_input, hashlib.sha256).digest())
    from app.db.models import DeviceSession
    from app.db.session import get_db_context
    from app.services.notifications.user_emails import parse_user_agent

    browser_name, os_name, device_name = parse_user_agent(user_agent)
    now_utc = datetime.fromtimestamp(payload["iat"], timezone.utc)
    session_row = DeviceSession(
        id=payload["jti"],
        user_id=user_id,
        user_agent=user_agent[:512] if user_agent else None,
        device_name=device_name or None,
        browser_name=browser_name[:64] if browser_name else None,
        os_name=os_name[:64] if os_name else None,
        approx_location=(approx_location or "Unknown city")[:160],
        ip_address=ip_address[:45] if ip_address else None,
        created_at=now_utc,
        last_seen_at=now_utc,
        expires_at=datetime.fromtimestamp(payload["exp"], timezone.utc),
    )
    if db is not None:
        db.add(session_row)
    else:
        with get_db_context() as owned_db:
            owned_db.add(session_row)
    return f"{header_b64}.{payload_b64}.{signature}"


def decode_token(token: str) -> Optional[Dict[str, Any]]:
    """Decodes and validates token signature and expiry."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        signing_input = f"{parts[0]}.{parts[1]}".encode()
        expected_sig = _b64url(hmac.new(JWT_SECRET.encode(), signing_input, hashlib.sha256).digest())
        if not hmac.compare_digest(parts[2], expected_sig):
            return None
        header = json.loads(_b64url_decode(parts[0]))
        if header.get("alg") != JWT_ALGORITHM:
            return None
        payload = json.loads(_b64url_decode(parts[1]))
        if payload.get("exp", 0) < time.time():
            return None  # Expired
        return payload
    except Exception as err:
        logger.debug(f"Token decode failure: {err}")
        return None


def session_is_active(payload: Dict[str, Any]) -> bool:
    jti = payload.get("jti")
    if not jti:
        return False
    try:
        from app.db.models import DeviceSession
        from app.db.session import get_db_context
        with get_db_context() as db:
            session = db.get(DeviceSession, jti)
            if not session:
                return False
            if session.user_id != payload.get("sub"):
                return False
            if session.revoked_at is not None:
                return False
            expires_at = session.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            return expires_at > datetime.now(timezone.utc)
    except Exception as err:
        logger.warning("DeviceSession verification unavailable: %s", type(err).__name__)
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail="AUTH_STORAGE_UNAVAILABLE") from err


class AuthService:
    """Authentication and User Profile Management Service with DB backing."""

    def __init__(self):
        # In-memory dictionary: user_id -> user_data
        self._users: Dict[str, Dict[str, Any]] = {}
        self._lookup: Dict[str, str] = {}  # email/phone -> user_id
        self._seed_default_accounts()

    @staticmethod
    def _runtime_environment() -> str:
        return (os.getenv("APP_ENV") or os.getenv("ENVIRONMENT") or ENVIRONMENT or "development").lower()

    def _seed_default_accounts(self):
        """Pre-seeds non-production demo accounts strictly from environment variables."""
        from app.services.auth.demo_accounts import get_demo_accounts_from_env

        demo_accounts = get_demo_accounts_from_env(self._runtime_environment())
        if not demo_accounts:
            return

        for acc in demo_accounts:
            user_id = acc.get("id") or str(uuid.uuid4())
            pwd_hash, salt = hash_password(acc["password"])
            now_iso = datetime.now(timezone.utc).isoformat()
            role_val = UserRole(acc["role"])

            user_data = {
                "id": user_id,
                "name": acc["name"],
                "email": acc["email"],
                "mobile_number": acc["phone"],
                "email_verified": True,
                "phone_verified": False,
                "password_hash": pwd_hash,
                "password_salt": salt,
                "preferred_language": acc["preferred_language"],
                "role": role_val,
                "operational_region": acc.get("region"),
                "location_permission_status": "granted",
                "location_sharing_enabled": True,
                "created_at": now_iso,
                "last_login": now_iso,
            }
            self._users[user_id] = user_data
            self._lookup[acc["email"].lower()] = user_id
            if acc.get("phone"):
                for variant in phone_lookup_variants(acc["phone"]):
                    self._lookup[variant] = user_id

    def _ensure_verification_email_ready(self) -> None:
        from fastapi import HTTPException
        from app.services.email import is_email_configured

        if self._runtime_environment() in {"production", "prod"} and not is_email_configured():
            raise HTTPException(
                status_code=503,
                detail="EMAIL_VERIFICATION_DELIVERY_UNCONFIGURED",
            )

    @staticmethod
    def _dispatch_verification_otp_email(
        target_email: str,
        code: str,
        background_tasks: Optional[Any] = None,
        *,
        language: str = "en",
        user_id: Optional[str] = None,
    ) -> None:
        from app.db.session import get_db_context
        from app.services.email import render_verification_otp_email
        from app.services.notifications.outbox import EmailCategory, enqueue_email

        subject, text_body, html_body = render_verification_otp_email(
            code, expiry_minutes=OTP_EXPIRY_MINUTES, language=language or "en"
        )
        with get_db_context() as db:
            enqueue_email(
                db,
                category=EmailCategory.SECURITY,
                to_address=target_email,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                language=language or "en",
                user_id=user_id,
                priority=5,
                metadata={"event": "email_otp"},
                background_tasks=background_tasks,
                commit=False,
            )

    @staticmethod
    def _create_otp_row(db: Any, user_id: str, email_norm: str, now_utc: datetime) -> str:
        from app.db.models import EmailVerificationOTP

        db.query(EmailVerificationOTP).filter(
            EmailVerificationOTP.user_id == user_id,
            EmailVerificationOTP.consumed_at.is_(None),
        ).update({EmailVerificationOTP.consumed_at: now_utc}, synchronize_session=False)

        raw_code = _generate_email_otp()
        db.add(
            EmailVerificationOTP(
                id=str(uuid.uuid4()),
                user_id=user_id,
                email=email_norm,
                code_hash=_hash_email_otp(user_id, email_norm, raw_code),
                attempts=0,
                max_attempts=OTP_MAX_ATTEMPTS,
                expires_at=now_utc + timedelta(minutes=OTP_EXPIRY_MINUTES),
                created_at=now_utc,
            )
        )
        return raw_code

    @staticmethod
    def _cooldown_remaining_seconds(db: Any, user_id: str, now_utc: datetime) -> int:
        from sqlalchemy import desc
        from app.db.models import EmailVerificationOTP

        latest = (
            db.query(EmailVerificationOTP)
            .filter(EmailVerificationOTP.user_id == user_id)
            .order_by(desc(EmailVerificationOTP.created_at))
            .first()
        )
        if not latest or not latest.created_at:
            return 0
        elapsed = (now_utc - _as_utc(latest.created_at)).total_seconds()
        if elapsed < OTP_RESEND_COOLDOWN_SECONDS:
            return max(1, math.ceil(OTP_RESEND_COOLDOWN_SECONDS - elapsed))
        return 0

    def register(
        self,
        req: RegisterRequest,
        user_agent: str = "",
        ip_address: str = "",
        background_tasks: Optional[Any] = None,
    ) -> UserProfile:
        """Registers an unverified user, persists a hashed 6-digit OTP, and dispatches it in background.

        No session or JWT is issued until email verification succeeds.
        """
        from fastapi import HTTPException
        from sqlalchemy.exc import IntegrityError

        email_norm = req.email.strip().lower()
        phone_norm = normalize_phone_number(req.mobile_number)
        phone_variants = phone_lookup_variants(phone_norm)

        # Check uniqueness in-memory for non-production demo accounts
        if self._runtime_environment() not in {"production", "prod"}:
            if email_norm in self._lookup:
                raise ValueError(f"Email '{email_norm}' is already registered.")
            if any(variant in self._lookup for variant in phone_variants):
                raise ValueError(f"Mobile number '{phone_norm}' is already registered.")

        self._ensure_verification_email_ready()

        # Pre-hash password outside the DB transaction so connections aren't held during CPU work
        pwd_hash, salt = hash_password(req.password)
        now_utc = datetime.now(timezone.utc)
        now_iso = now_utc.isoformat()
        # Public registration can never grant a privileged role.
        role_val = UserRole.USER

        user_data = {
            "id": "",
            "name": req.name.strip(),
            "email": email_norm,
            "mobile_number": phone_norm,
            "email_verified": False,
            "phone_verified": False,
            "password_hash": pwd_hash,
            "password_salt": salt,
            "preferred_language": req.preferred_language or "en",
            "role": role_val,
            "location_permission_status": "prompt",
            "location_sharing_enabled": True,
            "created_at": now_iso,
            "last_login": None,
        }

        raw_code: Optional[str] = None
        # Single transaction: uniqueness check + unverified user creation + hashed OTP insert
        try:
            from app.db.session import get_db_context
            from app.repositories import UserRepository
            with get_db_context() as db:
                existing_email = UserRepository.get_by_email(db, email_norm)
                if existing_email:
                    if not existing_email.email_verified:
                        raise ValueError(
                            "An account with this email is already registered. Sign in to complete email verification."
                        )
                    raise ValueError(f"Email '{email_norm}' is already registered.")
                if phone_norm and UserRepository.get_by_phone(db, phone_norm):
                    raise ValueError(f"Mobile number '{phone_norm}' is already registered.")
                db_user = UserRepository.create_user(
                    db=db,
                    name=user_data["name"],
                    password_hash=pwd_hash,
                    password_salt=salt,
                    email=email_norm,
                    mobile_number=phone_norm,
                    preferred_language=req.preferred_language or "en",
                    role=role_val.value,
                    email_verified=False,
                    email_verified_at=None,
                    phone_verified=False,
                )
                user_id = db_user.id
                user_data["id"] = user_id
                raw_code = self._create_otp_row(db, user_id, email_norm, now_utc)
                if raw_code:
                    from app.services.email import render_verification_otp_email
                    from app.services.notifications.outbox import EmailCategory, enqueue_email

                    otp_subject, otp_text, otp_html = render_verification_otp_email(
                        raw_code,
                        expiry_minutes=OTP_EXPIRY_MINUTES,
                        language=req.preferred_language or "en",
                    )
                    enqueue_email(
                        db,
                        category=EmailCategory.SECURITY,
                        to_address=email_norm,
                        subject=otp_subject,
                        text_body=otp_text,
                        html_body=otp_html,
                        language=req.preferred_language or "en",
                        user_id=user_id,
                        priority=5,
                        metadata={"event": "email_otp"},
                        background_tasks=background_tasks,
                        commit=False,
                    )
                    raw_code = None
        except ValueError:
            raise
        except IntegrityError as e:
            logger.info("Duplicate registration rejected by DB constraint: %s", type(e).__name__)
            raise ValueError("An account with this email or mobile number is already registered.")
        except Exception as e:
            logger.warning("Account persistence failed: %s", type(e).__name__)
            raise HTTPException(status_code=503, detail="ACCOUNT_STORAGE_UNAVAILABLE")

        if raw_code:
            self._dispatch_verification_otp_email(email_norm, raw_code, background_tasks=background_tasks)

        self._users[user_id] = user_data
        self._lookup[email_norm] = user_id
        for variant in phone_variants:
            self._lookup[variant] = user_id

        return self._to_profile(user_data)

    def login(
        self,
        email_or_phone: str,
        password: str,
        user_agent: str = "",
        ip_address: str = "",
        background_tasks: Optional[Any] = None,
        approx_location: Optional[str] = None,
    ) -> Tuple[UserProfile, str]:
        """Authenticates user credentials and issues token in a single DB transaction.

        Unverified email accounts are prompted to verify via OTP before receiving a session token.
        """
        from fastapi import HTTPException
        from sqlalchemy import func, or_
        from sqlalchemy.orm import joinedload
        ident = email_or_phone.strip()
        key = ident.lower()
        phone_variants = phone_lookup_variants(ident) if "@" not in ident else [ident]
        user_data: Optional[Dict[str, Any]] = None
        token: Optional[str] = None
        pending_verification: Optional[Tuple[str, int, Optional[str]]] = None

        try:
            from app.db.models import User
            from app.db.session import get_db_context
            with get_db_context() as db:
                db_user = (
                    db.query(User)
                    .options(joinedload(User.government_profile), joinedload(User.preferences))
                    .filter(
                        or_(
                            func.lower(User.email) == key,
                            User.mobile_number.in_(phone_variants),
                            User.id == ident,
                        )
                    )
                    .first()
                )
                if db_user:
                    if not db_user.is_active:
                        raise HTTPException(status_code=403, detail="This account is disabled.")
                    if not verify_password(password, db_user.password_hash, db_user.password_salt):
                        raise ValueError("Invalid email/phone or password.")
                    now_utc = datetime.now(timezone.utc)
                    if db_user.email and not db_user.email_verified:
                        cooldown_left = self._cooldown_remaining_seconds(db, db_user.id, now_utc)
                        if cooldown_left > 0:
                            pending_verification = (db_user.email, cooldown_left, None)
                        else:
                            self._ensure_verification_email_ready()
                            raw_code = self._create_otp_row(db, db_user.id, db_user.email.strip().lower(), now_utc)
                            pending_verification = (db_user.email, OTP_RESEND_COOLDOWN_SECONDS, raw_code)
                    else:
                        from app.services.health_monitor import is_synthetic_monitor_email
                        from app.services.notifications.user_emails import (
                            enqueue_new_signin_alert,
                            is_new_login_context,
                            parse_user_agent,
                        )

                        browser_name, os_name, _ = parse_user_agent(user_agent)
                        resolved_loc = (approx_location or "Unknown city").strip() or "Unknown city"
                        is_synthetic = is_synthetic_monitor_email(db_user.email)
                        is_new_context = (
                            False
                            if is_synthetic
                            else is_new_login_context(
                                db,
                                db_user.id,
                                browser_name=browser_name,
                                os_name=os_name,
                                approx_location=resolved_loc,
                            )
                        )
                        db_user.last_login = now_utc
                        role_val = UserRole(db_user.role)
                        user_data = {
                            "id": db_user.id,
                            "name": db_user.name,
                            "email": db_user.email,
                            "mobile_number": db_user.mobile_number,
                            "email_verified": bool(db_user.email_verified),
                            "phone_verified": bool(db_user.phone_verified),
                            "password_hash": db_user.password_hash,
                            "password_salt": db_user.password_salt,
                            "preferred_language": db_user.preferred_language,
                            "role": role_val,
                            "operational_region": db_user.government_profile.jurisdiction_region if db_user.government_profile else None,
                            "location_permission_status": db_user.location_permission_status,
                            "location_sharing_enabled": db_user.location_sharing_enabled,
                            "vessel_class": db_user.preferences.vessel_class if db_user.preferences else None,
                            "created_at": db_user.created_at.isoformat() if db_user.created_at else now_utc.isoformat(),
                            "last_login": now_utc.isoformat(),
                        }
                        token = create_token(
                            db_user.id,
                            role_val.value,
                            ident,
                            user_agent=user_agent,
                            ip_address=ip_address,
                            db=db,
                            approx_location=resolved_loc,
                        )
                        if is_new_context and db_user.email and not is_synthetic:
                            tok_payload = decode_token(token) or {}
                            enqueue_new_signin_alert(
                                db,
                                user_id=db_user.id,
                                to_address=db_user.email,
                                name=db_user.name,
                                language=db_user.preferred_language,
                                browser_name=browser_name,
                                os_name=os_name,
                                approx_location=resolved_loc,
                                signed_in_at=now_utc,
                                session_id=tok_payload.get("jti"),
                                background_tasks=background_tasks,
                                commit=False,
                            )
        except (HTTPException, ValueError):
            raise
        except Exception as e:
            logger.warning("DB lookup during login failed: %s", type(e).__name__)
            raise HTTPException(status_code=503, detail="AUTH_STORAGE_UNAVAILABLE") from e

        if pending_verification is not None:
            target_email, cooldown_sec, raw_code = pending_verification
            if raw_code:
                self._dispatch_verification_otp_email(target_email, raw_code, background_tasks=background_tasks)
            raise EmailVerificationRequiredError(
                email=target_email,
                resend_cooldown_seconds=cooldown_sec,
            )

        if user_data is None:
            # Development/test demo accounts may exist only in memory.
            if self._runtime_environment() not in {"production", "prod"}:
                demo_uid = self._lookup.get(key) or self._lookup.get(ident)
                if not demo_uid:
                    for variant in phone_variants:
                        demo_uid = self._lookup.get(variant)
                        if demo_uid:
                            break
                if demo_uid and demo_uid.startswith("USR-DEMO-") and demo_uid in self._users:
                    demo_data = dict(self._users[demo_uid])
                    if not verify_password(password, demo_data["password_hash"], demo_data["password_salt"]):
                        raise ValueError("Invalid email/phone or password.")
                    demo_data["last_login"] = datetime.now(timezone.utc).isoformat()
                    self._users[demo_uid] = demo_data
                    user_data = demo_data
            if user_data is None:
                raise ValueError("Invalid email/phone or password.")
        else:
            uid = user_data["id"]
            self._users[uid] = user_data
            if user_data.get("email"):
                self._lookup[user_data["email"].lower()] = uid
            if user_data.get("mobile_number"):
                self._lookup[user_data["mobile_number"]] = uid

        if token is None:
            token = create_token(
                user_data["id"],
                user_data["role"].value,
                ident,
                user_agent=user_agent,
                ip_address=ip_address,
            )
        profile = self._to_profile(user_data)
        return profile, token

    def verify_email_otp(
        self,
        email: str,
        code: str,
        user_agent: str = "",
        ip_address: str = "",
        approx_location: Optional[str] = None,
        background_tasks: Optional[Any] = None,
    ) -> Tuple[UserProfile, str]:
        """Verifies a 6-digit email OTP, activates the account, and issues a session JWT."""
        from fastapi import HTTPException
        from sqlalchemy import desc, func
        from sqlalchemy.orm import joinedload
        from app.db.models import EmailVerificationOTP, User
        from app.db.session import get_db_context

        email_norm = email.strip().lower()
        code_clean = code.strip()
        now_utc = datetime.now(timezone.utc)
        failure_error: Optional[Exception] = None
        user_data: Optional[Dict[str, Any]] = None
        token: Optional[str] = None

        try:
            with get_db_context() as db:
                db_user = (
                    db.query(User)
                    .options(joinedload(User.government_profile), joinedload(User.preferences))
                    .filter(func.lower(User.email) == email_norm)
                    .first()
                )
                if not db_user or not db_user.is_active:
                    failure_error = ValueError("Invalid or expired verification code.")
                elif db_user.email_verified:
                    failure_error = ValueError("This email address is already verified. Please sign in.")
                else:
                    otp_row = (
                        db.query(EmailVerificationOTP)
                        .filter(
                            EmailVerificationOTP.user_id == db_user.id,
                            EmailVerificationOTP.consumed_at.is_(None),
                        )
                        .order_by(desc(EmailVerificationOTP.created_at))
                        .first()
                    )
                    if not otp_row:
                        failure_error = ValueError("No active verification code found. Please request a new code.")
                    elif _as_utc(otp_row.expires_at) <= now_utc:
                        otp_row.consumed_at = now_utc
                        failure_error = ValueError("Verification code has expired. Please request a new code.")
                    elif otp_row.attempts >= otp_row.max_attempts:
                        otp_row.consumed_at = now_utc
                        failure_error = OtpAttemptsExceededError()
                    else:
                        expected_hash = _hash_email_otp(db_user.id, email_norm, code_clean)
                        if not hmac.compare_digest(otp_row.code_hash, expected_hash):
                            otp_row.attempts += 1
                            if otp_row.attempts >= otp_row.max_attempts:
                                otp_row.consumed_at = now_utc
                                failure_error = OtpAttemptsExceededError()
                            else:
                                remaining = otp_row.max_attempts - otp_row.attempts
                                failure_error = ValueError(
                                    f"Invalid verification code. {remaining} attempt(s) remaining."
                                )
                        else:
                            otp_row.consumed_at = now_utc
                            db_user.email_verified = True
                            db_user.email_verified_at = now_utc
                            db_user.last_login = now_utc
                            role_val = UserRole(db_user.role)
                            user_data = {
                                "id": db_user.id,
                                "name": db_user.name,
                                "email": db_user.email,
                                "mobile_number": db_user.mobile_number,
                                "email_verified": True,
                                "phone_verified": bool(db_user.phone_verified),
                                "password_hash": db_user.password_hash,
                                "password_salt": db_user.password_salt,
                                "preferred_language": db_user.preferred_language,
                                "role": role_val,
                                "operational_region": db_user.government_profile.jurisdiction_region if db_user.government_profile else None,
                                "location_permission_status": db_user.location_permission_status,
                                "location_sharing_enabled": db_user.location_sharing_enabled,
                                "vessel_class": db_user.preferences.vessel_class if db_user.preferences else None,
                                "created_at": db_user.created_at.isoformat() if db_user.created_at else now_utc.isoformat(),
                                "last_login": now_utc.isoformat(),
                            }
                            token = create_token(
                                db_user.id,
                                role_val.value,
                                email_norm,
                                user_agent=user_agent,
                                ip_address=ip_address,
                                db=db,
                                approx_location=approx_location,
                            )
                            from app.services.notifications.user_emails import enqueue_welcome_email

                            enqueue_welcome_email(
                                db,
                                user_id=db_user.id,
                                to_address=email_norm,
                                name=db_user.name,
                                language=db_user.preferred_language,
                                background_tasks=background_tasks,
                                commit=False,
                            )
        except Exception as exc:
            logger.warning("Email OTP verification failed: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="AUTH_STORAGE_UNAVAILABLE") from exc

        if failure_error is not None:
            raise failure_error
        assert user_data is not None and token is not None

        uid = user_data["id"]
        self._users[uid] = user_data
        self._lookup[email_norm] = uid
        if user_data.get("mobile_number"):
            self._lookup[user_data["mobile_number"]] = uid
        return self._to_profile(user_data), token

    def resend_verification_otp(
        self,
        email: str,
        background_tasks: Optional[Any] = None,
    ) -> int:
        """Issues a fresh 6-digit OTP after the 60-second cooldown and dispatches it in background."""
        from fastapi import HTTPException
        from sqlalchemy import func
        from app.db.models import User
        from app.db.session import get_db_context

        email_norm = email.strip().lower()
        now_utc = datetime.now(timezone.utc)
        raw_code: Optional[str] = None
        target_email: Optional[str] = None

        self._ensure_verification_email_ready()

        try:
            with get_db_context() as db:
                db_user = db.query(User).filter(func.lower(User.email) == email_norm).first()
                if not db_user or not db_user.is_active or db_user.email_verified:
                    return OTP_RESEND_COOLDOWN_SECONDS
                cooldown_left = self._cooldown_remaining_seconds(db, db_user.id, now_utc)
                if cooldown_left > 0:
                    raise OtpCooldownError(retry_after_seconds=cooldown_left)
                raw_code = self._create_otp_row(db, db_user.id, email_norm, now_utc)
                target_email = db_user.email or email_norm
        except OtpCooldownError:
            raise
        except Exception as exc:
            logger.warning("Email OTP resend failed: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="AUTH_STORAGE_UNAVAILABLE") from exc

        if raw_code and target_email:
            self._dispatch_verification_otp_email(target_email, raw_code, background_tasks=background_tasks)
        return OTP_RESEND_COOLDOWN_SECONDS

    def login_or_register_google(
        self, subject: str, email: str, name: str,
        authoritative_email: bool, preferred_language: str = "en",
        user_agent: str = "", ip_address: str = "",
        approx_location: Optional[str] = None,
        background_tasks: Optional[Any] = None,
    ) -> Tuple[UserProfile, str]:
        """Bind verified Google subjects to durable accounts in a single DB transaction."""
        from fastapi import HTTPException
        from sqlalchemy.exc import IntegrityError
        from sqlalchemy import func
        from sqlalchemy.orm import joinedload
        from app.db.session import get_db_context
        from app.db.models import User
        from app.repositories import UserRepository
        email_clean = email.strip().lower()
        try:
            with get_db_context() as db:
                db_user = (
                    db.query(User)
                    .options(joinedload(User.government_profile), joinedload(User.preferences))
                    .filter(User.google_subject == subject)
                    .with_for_update(of=User)
                    .first()
                )
                created_new_user = False
                if db_user is None:
                    db_user = (
                        db.query(User)
                        .options(joinedload(User.government_profile), joinedload(User.preferences))
                        .filter(func.lower(User.email) == email_clean)
                        .with_for_update(of=User)
                        .first()
                    )
                    if db_user is not None:
                        if db_user.google_subject or not authoritative_email:
                            raise HTTPException(status_code=409, detail=f"Sign in with your existing {APP_NAME} credentials to use this account.")
                    else:
                        pwd_hash, salt = hash_password(uuid.uuid4().hex + uuid.uuid4().hex)
                        db_user = UserRepository.create_user(
                            db=db, name=name, email=email_clean,
                            password_hash=pwd_hash, password_salt=salt,
                            preferred_language=preferred_language, role=UserRole.USER.value,
                            email_verified=True,
                            email_verified_at=datetime.now(timezone.utc),
                            phone_verified=False,
                        )
                        created_new_user = True
                    db_user.google_subject = subject
                if not db_user.is_active:
                    raise HTTPException(status_code=403, detail="This account is disabled.")
                now_utc = datetime.now(timezone.utc)
                if not db_user.email_verified:
                    db_user.email_verified = True
                    db_user.email_verified_at = now_utc
                db_user.last_login = now_utc
                db.flush()
                from app.services.notifications.user_emails import (
                    enqueue_new_signin_alert,
                    enqueue_welcome_email,
                    is_new_login_context,
                    parse_user_agent,
                )

                browser_name, os_name, _ = parse_user_agent(user_agent)
                resolved_loc = (approx_location or "Unknown city").strip() or "Unknown city"
                is_new_context = (
                    False
                    if created_new_user
                    else is_new_login_context(
                        db,
                        db_user.id,
                        browser_name=browser_name,
                        os_name=os_name,
                        approx_location=resolved_loc,
                    )
                )
                user_id = db_user.id
                role = db_user.role
                identity = db_user.email or user_id
                token = create_token(
                    user_id,
                    role,
                    identity,
                    user_agent,
                    ip_address,
                    db=db,
                    approx_location=resolved_loc,
                )
                if created_new_user and db_user.email:
                    enqueue_welcome_email(
                        db,
                        user_id=db_user.id,
                        to_address=db_user.email,
                        name=db_user.name,
                        language=db_user.preferred_language,
                        background_tasks=background_tasks,
                        commit=False,
                    )
                elif is_new_context and db_user.email:
                    tok_payload = decode_token(token) or {}
                    enqueue_new_signin_alert(
                        db,
                        user_id=db_user.id,
                        to_address=db_user.email,
                        name=db_user.name,
                        language=db_user.preferred_language,
                        browser_name=browser_name,
                        os_name=os_name,
                        approx_location=resolved_loc,
                        signed_in_at=now_utc,
                        session_id=tok_payload.get("jti"),
                        background_tasks=background_tasks,
                        commit=False,
                    )
                profile = UserProfile(
                    id=db_user.id,
                    name=db_user.name,
                    email=db_user.email,
                    mobile_number=db_user.mobile_number,
                    email_verified=bool(db_user.email_verified),
                    phone_verified=bool(db_user.phone_verified),
                    preferred_language=db_user.preferred_language,
                    role=UserRole(db_user.role),
                    operational_region=db_user.government_profile.jurisdiction_region if db_user.government_profile else None,
                    location_permission_status=db_user.location_permission_status,
                    location_sharing_enabled=db_user.location_sharing_enabled,
                    vessel_class=db_user.preferences.vessel_class if db_user.preferences else None,
                    created_at=db_user.created_at.isoformat() if db_user.created_at else now_utc.isoformat(),
                    last_login=now_utc.isoformat(),
                )
        except HTTPException:
            raise
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Account sign-in changed. Please retry.") from exc
        except Exception as exc:
            logger.warning("Google account persistence failed: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="ACCOUNT_STORAGE_UNAVAILABLE") from exc
        return profile, token

    def get_user_by_id(self, user_id: str) -> Optional[UserProfile]:
        """Retrieves a profile, preferring current database role/account state."""
        user_data = None
        database_checked = False
        try:
            from app.db.session import get_db_context
            from app.repositories import UserRepository
            with get_db_context() as db:
                db_user = UserRepository.get_by_id(db, user_id)
                database_checked = True
                if db_user and db_user.is_active:
                    user_data = {
                            "id": db_user.id,
                            "name": db_user.name,
                            "email": db_user.email,
                            "mobile_number": db_user.mobile_number,
                            "email_verified": bool(db_user.email_verified),
                            "phone_verified": bool(db_user.phone_verified),
                            "password_hash": db_user.password_hash,
                            "password_salt": db_user.password_salt,
                            "preferred_language": db_user.preferred_language,
                            "role": UserRole(db_user.role),
                            "operational_region": db_user.government_profile.jurisdiction_region if db_user.government_profile else None,
                            "location_permission_status": db_user.location_permission_status,
                            "location_sharing_enabled": db_user.location_sharing_enabled,
                            "vessel_class": db_user.preferences.vessel_class if db_user.preferences else None,
                            "created_at": db_user.created_at.isoformat() if db_user.created_at else datetime.now(timezone.utc).isoformat(),
                            "last_login": db_user.last_login.isoformat() if db_user.last_login else None,
                    }
                    self._users[user_id] = user_data
        except Exception as exc:
            logger.warning("DB profile lookup failed: %s", type(exc).__name__)
            from fastapi import HTTPException
            raise HTTPException(status_code=503, detail="AUTH_STORAGE_UNAVAILABLE") from exc

        # Development/test demo identities may exist only in memory. Once the
        # database answered, a missing/inactive account must not fall back.
        if self._runtime_environment() not in {"production", "prod"} and user_id.startswith("USR-DEMO-") and user_data is None and not database_checked:
            user_data = self._users.get(user_id)

        if not user_data:
            return None
        return self._to_profile(user_data)

    def list_all_users(self) -> List[UserProfile]:
        """Returns all registered users as public profiles."""
        try:
            from sqlalchemy.orm import joinedload
            from app.db.session import get_db_context
            from app.db.models import User
            with get_db_context() as db:
                rows = (
                    db.query(User)
                    .options(joinedload(User.government_profile), joinedload(User.preferences))
                    .filter(User.is_active.is_(True))
                    .all()
                )
                return [
                    UserProfile(
                        id=u.id,
                        name=u.name,
                        email=u.email,
                        mobile_number=u.mobile_number,
                        email_verified=bool(u.email_verified),
                        phone_verified=bool(u.phone_verified),
                        preferred_language=u.preferred_language,
                        role=UserRole(u.role),
                        operational_region=u.government_profile.jurisdiction_region if u.government_profile else None,
                        location_permission_status=u.location_permission_status,
                        location_sharing_enabled=u.location_sharing_enabled,
                        vessel_class=u.preferences.vessel_class if u.preferences else None,
                        created_at=u.created_at.isoformat() if u.created_at else datetime.now(timezone.utc).isoformat(),
                        last_login=u.last_login.isoformat() if u.last_login else None,
                    )
                    for u in rows
                ]
        except Exception as exc:
            from fastapi import HTTPException
            logger.warning("Account listing failed: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="ACCOUNT_STORAGE_UNAVAILABLE") from exc

    def update_profile(
        self,
        user_id: str,
        name: Optional[str] = None,
        preferred_language: Optional[str] = None,
        location_permission_status: Optional[str] = None,
        location_sharing_enabled: Optional[bool] = None,
        vessel_class: Optional[str] = None,
        role: Optional[UserRole] = None,
    ) -> Optional[UserProfile]:
        """Updates user profile properties."""
        try:
            from sqlalchemy.orm import joinedload
            from app.db.session import get_db_context
            from app.db.models import User, UserPreference
            with get_db_context() as db:
                db_user = (
                    db.query(User)
                    .options(joinedload(User.government_profile), joinedload(User.preferences))
                    .filter(User.id == user_id)
                    .first()
                )
                if not db_user or not db_user.is_active:
                    return None
                if name is not None:
                    db_user.name = name
                if preferred_language is not None:
                    db_user.preferred_language = preferred_language
                pref = db_user.preferences or db.query(UserPreference).filter(UserPreference.user_id == user_id).first()
                if pref is None and (preferred_language is not None or vessel_class is not None):
                    pref = UserPreference(
                        id=str(uuid.uuid4()),
                        user_id=user_id,
                        preferred_language=preferred_language or db_user.preferred_language or "en",
                        vessel_class=vessel_class,
                    )
                    db.add(pref)
                else:
                    if pref and preferred_language is not None:
                        pref.preferred_language = preferred_language
                    if pref and vessel_class is not None:
                        pref.vessel_class = vessel_class
                if location_permission_status is not None:
                    db_user.location_permission_status = location_permission_status
                if location_sharing_enabled is not None:
                    db_user.location_sharing_enabled = location_sharing_enabled
                if role is not None:
                    db_user.role = role.value
                db.flush()
                resolved_vessel = pref.vessel_class if pref else None
                profile = UserProfile(
                    id=db_user.id,
                    name=db_user.name,
                    email=db_user.email,
                    mobile_number=db_user.mobile_number,
                    email_verified=bool(db_user.email_verified),
                    phone_verified=bool(db_user.phone_verified),
                    preferred_language=db_user.preferred_language,
                    role=UserRole(db_user.role),
                    operational_region=db_user.government_profile.jurisdiction_region if db_user.government_profile else None,
                    location_permission_status=db_user.location_permission_status,
                    location_sharing_enabled=db_user.location_sharing_enabled,
                    vessel_class=resolved_vessel,
                    created_at=db_user.created_at.isoformat() if db_user.created_at else datetime.now(timezone.utc).isoformat(),
                    last_login=db_user.last_login.isoformat() if db_user.last_login else None,
                )
        except Exception as exc:
            logger.warning("DB profile update failed: %s", type(exc).__name__)
            from fastapi import HTTPException
            raise HTTPException(status_code=503, detail="PROFILE_SAVE_FAILED") from exc

        if user_id in self._users:
            cached = self._users[user_id]
            cached["name"] = profile.name
            cached["preferred_language"] = profile.preferred_language
            cached["location_permission_status"] = profile.location_permission_status
            cached["location_sharing_enabled"] = profile.location_sharing_enabled
            cached["vessel_class"] = profile.vessel_class
            cached["role"] = profile.role

        return profile

    def request_password_reset(self, email_or_phone: str, background_tasks: Optional[Any] = None) -> None:
        """Generates a hashed single-use reset code and delivers it via configured email or SMS."""
        import secrets
        from datetime import timedelta
        from fastapi import HTTPException
        from app.db.models import PasswordResetToken
        from app.db.session import get_db_context
        from app.repositories import UserRepository
        from app.services.email import get_email_transport, is_email_configured, render_password_reset_email
        from app.services.sms import get_sms_transport, is_sms_configured

        ident = email_or_phone.strip()
        is_email = "@" in ident
        if is_email and not is_email_configured():
            raise HTTPException(status_code=503, detail="PASSWORD_RESET_DELIVERY_UNCONFIGURED")
        if not is_email and not is_sms_configured():
            raise HTTPException(status_code=503, detail="PASSWORD_RESET_DELIVERY_UNCONFIGURED")

        raw_token: Optional[str] = None
        target_email: Optional[str] = None
        target_phone: Optional[str] = None

        try:
            with get_db_context() as db:
                db_user = UserRepository.get_by_identifier(db, ident)
                if not db_user or not db_user.is_active:
                    return
                now_utc = datetime.now(timezone.utc)
                db.query(PasswordResetToken).filter(
                    PasswordResetToken.user_id == db_user.id,
                    PasswordResetToken.used_at.is_(None),
                ).update({PasswordResetToken.used_at: now_utc}, synchronize_session=False)
                raw_token = secrets.token_urlsafe(24)
                token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
                db.add(PasswordResetToken(
                    user_id=db_user.id,
                    token_hash=token_hash,
                    expires_at=now_utc + timedelta(minutes=15),
                ))
                target_email = db_user.email
                target_phone = db_user.mobile_number
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning("Password reset token persistence failed: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="AUTH_STORAGE_UNAVAILABLE") from exc

        if not raw_token:
            return
        if is_email and target_email:
            from app.services.notifications.outbox import EmailCategory, enqueue_email

            subject, text_body, html_body = render_password_reset_email(raw_token, expiry_minutes=15)
            with get_db_context() as db:
                enqueue_email(
                    db,
                    category=EmailCategory.SECURITY,
                    to_address=target_email,
                    subject=subject,
                    text_body=text_body,
                    html_body=html_body,
                    priority=5,
                    metadata={"event": "password_reset_request"},
                    background_tasks=background_tasks,
                    commit=False,
                )
        elif not is_email and target_phone:
            sms_transport = get_sms_transport()
            sms_body = f"{APP_NAME} password reset code (valid 15 min): {raw_token}"

            def _send_reset_sms() -> None:
                sms_transport.send(target_phone, sms_body)

            if background_tasks is not None:
                background_tasks.add_task(_send_reset_sms)
            else:
                _send_reset_sms()

    def confirm_password_reset(
        self,
        token: str,
        new_password: str,
        background_tasks: Optional[Any] = None,
    ) -> None:
        """Verifies reset token hash, updates bcrypt password, and revokes active sessions."""
        from app.db.models import DeviceSession, PasswordResetToken, User
        from app.db.session import get_db_context

        cleaned = token.strip()
        if not cleaned:
            raise ValueError("Invalid or expired password reset code.")
        token_hash = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
        now_utc = datetime.now(timezone.utc)

        with get_db_context() as db:
            row = (
                db.query(PasswordResetToken)
                .filter(PasswordResetToken.token_hash == token_hash, PasswordResetToken.used_at.is_(None))
                .first()
            )
            if not row:
                raise ValueError("Invalid or expired password reset code.")
            exp = row.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp <= now_utc:
                raise ValueError("Invalid or expired password reset code.")

            user = db.query(User).filter(User.id == row.user_id).first()
            if not user or not user.is_active:
                raise ValueError("Account not found or inactive.")

            pwd_hash, salt = hash_password(new_password)
            user.password_hash = pwd_hash
            user.password_salt = salt
            row.used_at = now_utc
            db.query(DeviceSession).filter(
                DeviceSession.user_id == user.id,
                DeviceSession.revoked_at.is_(None),
            ).update({DeviceSession.revoked_at: now_utc}, synchronize_session=False)
            if user.email:
                from app.services.notifications.user_emails import enqueue_password_changed_email

                enqueue_password_changed_email(
                    db,
                    user_id=user.id,
                    to_address=user.email,
                    name=user.name,
                    language=user.preferred_language,
                    changed_at=now_utc,
                    background_tasks=background_tasks,
                    commit=False,
                )
            self._users.pop(user.id, None)

    def update_role_safely(self, user_id: str, role: UserRole) -> Optional[UserProfile]:
        """Atomically changes a role while preserving at least one administrator."""
        from sqlalchemy import and_, or_
        from app.db.session import get_db_context
        from app.db.models import User
        with get_db_context() as db:
            locked_rows = (
                db.query(User)
                .filter(
                    or_(
                        User.id == user_id,
                        and_(User.role == UserRole.SUPER_ADMIN.value, User.is_active.is_(True)),
                    )
                )
                .order_by(User.id)
                .with_for_update()
                .all()
            )
            target = next((u for u in locked_rows if u.id == user_id), None)
            if not target:
                return None
            if target.is_active and target.role == UserRole.SUPER_ADMIN.value and role != UserRole.SUPER_ADMIN:
                active_admins = sum(
                    1 for u in locked_rows if u.role == UserRole.SUPER_ADMIN.value and u.is_active
                )
                if active_admins <= 1:
                    raise ValueError("Cannot remove the last administrator")
            target.role = role.value
        if user_id in self._users:
            self._users[user_id]["role"] = role
        return self.get_user_by_id(user_id)

    def _to_profile(self, data: Dict[str, Any]) -> UserProfile:
        return UserProfile(
            id=data["id"],
            name=data["name"],
            email=data.get("email"),
            mobile_number=data.get("mobile_number"),
            email_verified=bool(data.get("email_verified", False)),
            phone_verified=bool(data.get("phone_verified", False)),
            preferred_language=data.get("preferred_language", "en"),
            role=data.get("role", UserRole.USER),
            location_permission_status=data.get("location_permission_status", "prompt"),
            location_sharing_enabled=data.get("location_sharing_enabled", True),
            vessel_class=data.get("vessel_class"),
            created_at=data["created_at"],
            last_login=data.get("last_login"),
            operational_region=data.get("operational_region"),
        )


auth_service = AuthService()
