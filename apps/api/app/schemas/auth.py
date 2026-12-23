from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=1024)


class RegisterRequest(BaseModel):
    email: EmailStr
    first_name: str = Field(min_length=1, max_length=120)
    last_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=4096)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str
    first_name: str | None = None
    last_name: str | None = None
    is_active: bool
    global_role: str
    approval_status: str
    last_login_at: datetime | None = None
    avatar_storage_key: str | None = Field(default=None, exclude=True)
    created_at: datetime

    @computed_field(return_type=str | None)
    @property
    def avatar_url(self) -> str | None:
        return "/auth/me/avatar" if self.avatar_storage_key else None


class ProfileUpdateRequest(BaseModel):
    first_name: str = Field(min_length=1, max_length=120)
    last_name: str = Field(min_length=1, max_length=120)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=128)
    confirm_new_password: str = Field(min_length=12, max_length=128)


class AdminUserUpdateRequest(BaseModel):
    global_role: str | None = Field(default=None, pattern="^(user|super_admin)$")
    is_active: bool | None = None


class SessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    impersonator_id: UUID | None
    expires_at: datetime
    revoked_at: datetime | None
    user_agent: str | None
    ip: str | None
    created_at: datetime



class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_id: UUID | None
    subject_user_id: UUID | None
    action: str
    details: dict
    ip: str | None
    user_agent: str | None
    created_at: datetime
