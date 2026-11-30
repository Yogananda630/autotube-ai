from datetime import datetime, timedelta, timezone
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import settings
from app.database import get_db
from app.models import User

_hasher = PasswordHasher()
_bearer = HTTPBearer(auto_error=False)


def validate_password(password: str) -> None:
    if len(password) < settings.auth_password_min_length or len(password) > 128:
        raise HTTPException(422, detail={"code": "INVALID_PASSWORD", "message": f"Password must be {settings.auth_password_min_length} to 128 characters."})
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise HTTPException(422, detail={"code": "INVALID_PASSWORD", "message": "Password must contain at least one letter and one number."})


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(user: User) -> str:
    if len(settings.auth_secret_key) < 32:
        raise HTTPException(503, detail={"code": "AUTH_NOT_CONFIGURED", "message": "Authentication token signing is not configured."})
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": user.id, "iat": now, "exp": now + timedelta(minutes=settings.auth_access_token_minutes)}, settings.auth_secret_key, algorithm="HS256")


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or credentials.scheme.lower() != "bearer" or len(settings.auth_secret_key) < 32:
        raise HTTPException(401, detail={"code": "AUTHENTICATION_REQUIRED", "message": "Sign in to access this resource."}, headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.auth_secret_key,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "iat"]},
        )
        user_id = payload.get("sub")
        if not isinstance(user_id, str):
            raise jwt.InvalidTokenError("Missing subject")
    except jwt.PyJWTError as exc:
        raise HTTPException(401, detail={"code": "AUTHENTICATION_REQUIRED", "message": "The access token is invalid or expired."}, headers={"WWW-Authenticate": "Bearer"}) from exc
    user = db.scalar(select(User).where(User.id == user_id))
    if not user:
        raise HTTPException(401, detail={"code": "AUTHENTICATION_REQUIRED", "message": "The access token is invalid or expired."}, headers={"WWW-Authenticate": "Bearer"})
    return user


def project_actor(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User | None:
    if credentials:
        return current_user(credentials, db)
    if settings.app_env.strip().lower() in {"prod", "production"}:
        raise HTTPException(401, detail={"code": "AUTHENTICATION_REQUIRED", "message": "Sign in to access this resource."}, headers={"WWW-Authenticate": "Bearer"})
    return None
