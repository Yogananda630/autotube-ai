from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator
import re


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("Enter a valid email address.")
        return normalized


class UserRegistration(Credentials):
    pass


class UserLogin(Credentials):
    pass


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class QuotaUsageOut(BaseModel):
    month_utc: str
    quota_limit: int
    successful_jobs: int
    reserved_jobs: int
    remaining_jobs: int
