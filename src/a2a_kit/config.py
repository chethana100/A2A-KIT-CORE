"""Per-agent configuration: YAML file -> typed settings -> A2A AgentCard."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from a2a.types.a2a_pb2 import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentProvider,
    AgentSkill,
    APIKeySecurityScheme,
    SecurityRequirement,
    SecurityScheme,
    StringList,
)
from a2a.utils.constants import PROTOCOL_VERSION_CURRENT

RPC_PATH = "/a2a"


class _StrictModel(BaseModel):
    """Rejects unknown settings, so a typo such as `auht:` cannot silently disable auth."""
    model_config = ConfigDict(extra="forbid")


class SkillConfig(_StrictModel):
    id: str
    name: str
    description: str
    tags: list[str] = Field(default_factory=lambda: ["general"])  # A2A requires >=1 tag
    examples: list[str] = Field(default_factory=list)


class ServerConfig(_StrictModel):
    host: str = "127.0.0.1"
    port: int = 9000
    public_url: str | None = None  # what OTHER agents use to reach us; defaults to host:port


class LogicConfig(_StrictModel):
    use: str                         # "package.module:Attribute"
    options: dict = Field(default_factory=dict)


class AuthConfig(_StrictModel):
    type: Literal["none", "api_key"] = "none"
    header: str = "X-API-Key"
    key_env: str = "A2A_API_KEY"     # the SECRET is read from this env var, never from YAML

    def secret(self) -> str | None:
        return os.environ.get(self.key_env) if self.type == "api_key" else None


class PeerConfig(_StrictModel):
    url: str
    key_env: str | None = None       # env var holding the API key for this peer
    header: str = "X-API-Key"


class AgentMeta(_StrictModel):
    name: str
    description: str
    version: str = "0.1.0"
    organization: str | None = None


class AgentConfig(_StrictModel):
    agent: AgentMeta
    server: ServerConfig = Field(default_factory=ServerConfig)
    streaming: bool = True
    skills: list[SkillConfig] = Field(default_factory=list)
    logic: LogicConfig
    auth: AuthConfig = Field(default_factory=AuthConfig)
    peers: dict[str, PeerConfig] = Field(default_factory=dict)
    task_store: Literal["memory", "sqlite"] = "memory"   # sqlite keeps tasks across restarts
    sqlite_path: str = "a2a_tasks.db"
    history_tasks: int = Field(default=20, ge=0, le=100)  # earlier tasks of a conversation to remember; 0 = none

    @model_validator(mode="after")
    def _need_a_skill(self):
        if not self.skills:
            raise ValueError("at least one skill is required (A2A Agent Cards must list skills)")
        return self

    @property
    def base_url(self) -> str:
        return (self.server.public_url or f"http://{self.server.host}:{self.server.port}").rstrip("/")

    @classmethod
    def from_yaml(cls, path: str | Path) -> "AgentConfig":
        return cls.model_validate(yaml.safe_load(Path(path).read_text()))

    def peer(self, name: str):
        """A ready-to-use RemoteAgent for a peer declared under `peers:` in the YAML.
        The peer's API key is read from its `key_env` environment variable."""
        from a2a_kit.client import RemoteAgent
        if name not in self.peers:
            raise KeyError(f"unknown peer {name!r}; declared peers: {sorted(self.peers) or 'none'}")
        pc = self.peers[name]
        return RemoteAgent(pc.url, api_key=os.environ.get(pc.key_env) if pc.key_env else None, header=pc.header)

    def to_agent_card(self) -> AgentCard:
        card = AgentCard(
            name=self.agent.name,
            description=self.agent.description,
            version=self.agent.version,
            supported_interfaces=[
                AgentInterface(
                    url=f"{self.base_url}{RPC_PATH}",
                    protocol_binding="JSONRPC",
                    protocol_version=PROTOCOL_VERSION_CURRENT,
                )
            ],
            capabilities=AgentCapabilities(streaming=self.streaming),
            default_input_modes=["text/plain"],
            default_output_modes=["text/plain", "application/json"],
            skills=[AgentSkill(**s.model_dump()) for s in self.skills],
        )
        if self.agent.organization:
            card.provider.CopyFrom(AgentProvider(organization=self.agent.organization, url=self.base_url))
        if self.auth.type == "api_key":
            card.security_schemes["apiKey"].CopyFrom(
                SecurityScheme(
                    api_key_security_scheme=APIKeySecurityScheme(
                        location="header", name=self.auth.header,
                        description="Shared API key sent in a request header.",
                    )
                )
            )
            req = SecurityRequirement()
            req.schemes["apiKey"].CopyFrom(StringList())
            card.security_requirements.append(req)
        return card
