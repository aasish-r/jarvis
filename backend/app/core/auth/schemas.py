from pydantic import BaseModel


class RegisterRequest(BaseModel):
    email: str
    password: str
    name: str


class LoginRequest(BaseModel):
    email: str
    password: str


class UpdateProfileRequest(BaseModel):
    name: str | None = None
    date_of_birth: str | None = None
    gender: str | None = None
    height_cm: float | None = None
    profile: dict | None = None
    preferences: dict | None = None


class UserResponse(BaseModel):
    id: str
    email: str
    name: str
    date_of_birth: str | None = None
    gender: str | None = None
    height_cm: float | None = None
    profile: dict | None = None
    preferences: dict = {}

    model_config = {"from_attributes": True}


class AuthResponse(BaseModel):
    token: str
    user: UserResponse