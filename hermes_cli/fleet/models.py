from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


AgentTemplate = Literal["general", "wiki-writer", "read-only-researcher"]
CredentialPolicy = Literal["shared", "override"]
MountMode = Literal["ro", "rw", "none"]


class CreateAgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=2, max_length=48, pattern=r"^[a-z][a-z0-9-]*$")
    name: str = Field(min_length=1, max_length=80)
    template: AgentTemplate
    telegram_token: str = Field(min_length=8, max_length=256, repr=False)
    credential_policy: CredentialPolicy = "shared"
    provider: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=160)
    mounts: dict[str, MountMode] = Field(default_factory=dict)
    cpu_limit: float = Field(default=1.0, ge=0.25, le=4.0)
    memory_mb: int = Field(default=1024, ge=256, le=4096)

    @field_validator("mounts")
    @classmethod
    def validate_mounts(cls, value: dict[str, MountMode]) -> dict[str, MountMode]:
        allowed = {"/vault", "/workspace", "/brain-agent"}
        if unknown := set(value) - allowed:
            raise ValueError(f"unsupported mount paths: {sorted(unknown)}")
        return value


class ImportAgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=2, max_length=48, pattern=r"^[a-z][a-z0-9-]*$")
    name: str = Field(min_length=1, max_length=80)
    template: AgentTemplate
    container_name: str = Field(min_length=1, max_length=128)
    data_host_path: str = Field(min_length=1, max_length=1024)
    credential_policy: CredentialPolicy = "shared"
    provider: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=160)
    mounts: dict[str, MountMode] = Field(default_factory=dict)
    cpu_limit: float = Field(default=1.0, ge=0.25, le=4.0)
    memory_mb: int = Field(default=1024, ge=256, le=4096)


class AgentManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    id: str
    name: str
    template: AgentTemplate
    container_name: str
    credential_policy: CredentialPolicy
    provider: str
    model: str
    mounts: dict[str, MountMode]
    cpu_limit: float
    memory_mb: int
    telegram_bot_id: str
    telegram_username: str
    status: str = "created"
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    deleted_at: datetime | None = None
    data_host_path: str | None = None


class TelegramSummary(BaseModel):
    username: str
    bot_id: str
    status: str = "configured"


class ResourceSummary(BaseModel):
    cpu_percent: float = 0.0
    memory_bytes: int = 0


class AgentSummary(BaseModel):
    id: str
    name: str
    template: AgentTemplate
    container_name: str
    status: str
    provider: str
    model: str
    credential_policy: CredentialPolicy
    telegram: TelegramSummary
    resources: ResourceSummary = Field(default_factory=ResourceSummary)
    warning: str | None = None


class QuarantinedAgent(BaseModel):
    id: str
    status: Literal["quarantined"] = "quarantined"
    deleted_at: datetime
