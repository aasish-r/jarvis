from datetime import date

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    email: str
    password: str
    name: str


class LoginRequest(BaseModel):
    email: str
    password: str


class ForgotPasswordRequest(BaseModel):
    email: str


class UpdateProfileRequest(BaseModel):
    name: str | None = None
    date_of_birth: date | None = None
    gender: str | None = None
    height_cm: float | None = None
    profile: dict | None = None
    preferences: dict | None = None


class UserResponse(BaseModel):
    id: str
    email: str
    name: str
    date_of_birth: date | None = None
    gender: str | None = None
    height_cm: float | None = None
    profile: dict | None = None
    preferences: dict = Field(default_factory=dict)
    must_change_password: bool = False

    model_config = {"from_attributes": True}


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


class AuthResponse(BaseModel):
    token: str
    user: UserResponse
