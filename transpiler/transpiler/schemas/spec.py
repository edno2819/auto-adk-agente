"""Pydantic models do `schema.json` de entrada.

Espelha exatamente o contrato documentado em `docs/agent_spec_guide.md`.
Usado pela PreflightStage (Stage 2) para validar o JSON e abortar cedo
com mensagens claras se qualquer campo divergir.
"""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator


# --- Input ------------------------------------------------------------------

InputType = Literal["text", "image", "file", "multimodal"]


class InputSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: InputType
    formats: list[str] = Field(default_factory=list)
    max_size_mb: float = 5
    required: bool = True


# --- Auth (compartilhado entre MCP e REST) ----------------------------------


class AuthNone(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["none"] = "none"


class AuthApiKey(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["api_key"]
    header: str = "X-API-Key"
    value_env: str


class AuthBearer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["bearer"]
    value_env: str


Auth = Annotated[
    Union[AuthNone, AuthApiKey, AuthBearer],
    Field(discriminator="type"),
]


# --- Tools ------------------------------------------------------------------


class McpConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sse_endpoint: str = "/sse"
    messages_endpoint: str = "/messages"
    timeout_seconds: int = 30
    reconnect: bool = True


class McpSseTool(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol: Literal["mcp_sse"]
    name: str
    url: str
    description: str
    auth: Auth = Field(default_factory=AuthNone)
    connection: McpConnection = Field(default_factory=McpConnection)


class RestEndpoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    method: Literal["GET", "POST", "PUT", "DELETE", "PATCH"]
    path: str
    description: str
    body: dict[str, str] | None = None


class RestTool(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol: Literal["rest"]
    name: str
    url: str
    description: str
    openapi_schema: str | None = None
    endpoints: list[RestEndpoint] = Field(default_factory=list)
    auth: Auth = Field(default_factory=AuthNone)

    @field_validator("endpoints")
    @classmethod
    def _either_openapi_or_endpoints(cls, v, info):
        # Um dos dois é necessário; o ToolDiscovery falha se ambos vazios.
        # Não bloqueamos aqui — a validação semântica fica no probe.
        return v


Tool = Annotated[
    Union[McpSseTool, RestTool],
    Field(discriminator="protocol"),
]


# --- Output -----------------------------------------------------------------

OutputFormat = Literal["text", "structured", "markdown"]
OutputDisplay = Literal["raw", "cli_table", "pretty_json"]


class OutputSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: OutputFormat = "text"
    schema_: dict[str, str] | None = Field(default=None, alias="schema")
    display: OutputDisplay = "raw"


# --- Guardrails -------------------------------------------------------------

PiiStrategy = Literal["replace", "redact", "hash", "mask"]

_DEFAULT_PII_ENTITIES = [
    "PERSON",
    "BR_CPF",
    "BR_RG",
    "PHONE_NUMBER",
    "EMAIL_ADDRESS",
    "MEDICAL_LICENSE",
]


class PiiMasking(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    entities: list[str] = Field(default_factory=lambda: list(_DEFAULT_PII_ENTITIES))
    strategy: PiiStrategy = "replace"


class Guardrails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pii_masking: PiiMasking | None = None


# --- Error handling ---------------------------------------------------------

RetryOn = Literal["tool_timeout", "llm_error", "tool_error", "parse_error"]
OnPiiDetected = Literal["abort", "warn", "skip"]


class ErrorHandling(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_retries: int = 3
    retry_on: list[RetryOn] = Field(default_factory=lambda: ["tool_timeout"])
    fallback_message: str = "Erro interno."
    on_pii_detected: OnPiiDetected = "abort"


# --- Root -------------------------------------------------------------------


class AgentSpec(BaseModel):
    """Schema.json de entrada validado.

    `extra='forbid'` em todos os níveis — typos no JSON são detectados cedo.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    transpiler_version: str
    agent_name: str
    model: str | None = None
    description: str = ""
    instructions: str
    input: InputSpec
    tools: list[Tool] = Field(default_factory=list)
    output: OutputSpec = Field(default_factory=OutputSpec)
    guardrails: Guardrails = Field(default_factory=Guardrails)
    error_handling: ErrorHandling = Field(default_factory=ErrorHandling)

    @field_validator("agent_name")
    @classmethod
    def _snake_case(cls, v: str) -> str:
        import re

        if not re.match(r"^[a-z][a-z0-9_]*$", v):
            raise ValueError(
                "agent_name must be snake_case (lowercase letters, digits, underscore; "
                "must start with a letter)."
            )
        return v

    @field_validator("transpiler_version")
    @classmethod
    def _supported_version(cls, v: str) -> str:
        if v != "1.0.0":
            raise ValueError(
                f"unsupported transpiler_version '{v}'. Supported: '1.0.0'."
            )
        return v


__all__ = [
    "AgentSpec",
    "InputSpec",
    "Tool",
    "McpSseTool",
    "RestTool",
    "RestEndpoint",
    "McpConnection",
    "Auth",
    "AuthNone",
    "AuthApiKey",
    "AuthBearer",
    "OutputSpec",
    "Guardrails",
    "PiiMasking",
    "ErrorHandling",
]
