from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import User, UserMonthlyQuota
from app.schemas.auth import QuotaUsageOut, TokenOut, UserLogin, UserOut, UserRegistration
from app.core.config import settings
from app.services.auth import create_access_token, current_user, hash_password, validate_password, verify_password
from app.services.quota import utc_month

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(data: UserRegistration, db: Session = Depends(get_db)) -> User:
    validate_password(data.password)
    user = User(email=data.email, password_hash=hash_password(data.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, detail={"code": "EMAIL_ALREADY_REGISTERED", "message": "An account with this email already exists."}) from exc
    db.refresh(user)
    return user


@router.post("/login", response_model=TokenOut)
def login(data: UserLogin, db: Session = Depends(get_db)) -> dict:
    user = db.scalar(select(User).where(User.email == data.email))
    if not user or not verify_password(data.password, user.password_hash):
        raise HTTPException(401, detail={"code": "INVALID_CREDENTIALS", "message": "Email or password is incorrect."}, headers={"WWW-Authenticate": "Bearer"})
    token = create_access_token(user)
    return {"access_token": token, "expires_in": settings.auth_access_token_minutes * 60, "user": user}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.get("/usage", response_model=QuotaUsageOut)
def usage(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    month = utc_month()
    quota = db.scalar(select(UserMonthlyQuota).where(UserMonthlyQuota.user_id == user.id, UserMonthlyQuota.month_utc == month))
    successful = quota.successful_count if quota else 0
    reserved = quota.reserved_count if quota else 0
    limit = settings.video_monthly_success_quota
    return {
        "month_utc": month,
        "quota_limit": limit,
        "successful_jobs": successful,
        "reserved_jobs": reserved,
        "remaining_jobs": max(0, limit - successful - reserved),
    }
