from pydantic import BaseModel, Field, field_validator


class NewPassword(BaseModel):
    password: str = Field(min_length=6, max_length=200)

    @field_validator("password")
    @classmethod
    def nonempty_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter a password containing visible characters")
        return value


class BootstrapRequest(NewPassword):
    bootstrap_token: str = Field(min_length=12, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    display_name: str = Field(min_length=1, max_length=120)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or value.startswith("@") or value.endswith("@"):
            raise ValueError("Enter a valid email address")
        return value


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or value.startswith("@") or value.endswith("@"):
            raise ValueError("Enter a valid email address")
        return value


class AdminUserCreate(NewPassword):
    email: str = Field(min_length=3, max_length=320)
    display_name: str = Field(min_length=1, max_length=120)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or value.startswith("@") or value.endswith("@"):
            raise ValueError("Enter a valid email address")
        return value


class EvaluationRequest(BaseModel):
    kb_id: str = Field(min_length=1, max_length=36)


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)

    @field_validator("name")
    @classmethod
    def require_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Knowledge base name is required")
        return value


class MemberAdd(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: str

    @field_validator("role")
    @classmethod
    def valid_role(cls, value: str) -> str:
        if value not in {"editor", "viewer"}:
            raise ValueError("Role must be editor or viewer")
        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or value.startswith("@") or value.endswith("@"):
            raise ValueError("Enter a valid email address")
        return value


class ChatSessionCreate(BaseModel):
    kb_id: str = Field(min_length=1, max_length=36)
    title: str = Field(default="New conversation", max_length=180)


class ChatMessageCreate(BaseModel):
    query: str = Field(min_length=2, max_length=4000)
    mode: str = "hybrid"

    @field_validator("mode")
    @classmethod
    def valid_mode(cls, value: str) -> str:
        if value not in {"dense", "hybrid", "advanced", "agentic"}:
            raise ValueError("Mode must be dense, hybrid, advanced, or agentic")
        return value


class SearchRequest(BaseModel):
    kb_id: str = Field(min_length=1, max_length=36)
    query: str = Field(min_length=2, max_length=4000)
    mode: str = "hybrid"
    top_k: int = Field(default=8, ge=1, le=20)

    @field_validator("mode")
    @classmethod
    def valid_mode(cls, value: str) -> str:
        if value not in {"dense", "hybrid", "advanced"}:
            raise ValueError("Mode must be dense, hybrid, or advanced")
        return value


class IncidentRequest(BaseModel):
    kb_id: str = Field(min_length=1, max_length=36)
    description: str = Field(min_length=2, max_length=2000)
    redacted_logs: str = Field(default="", max_length=10000)

    @field_validator("description")
    @classmethod
    def require_description(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Incident summary is required")
        return value.strip()
