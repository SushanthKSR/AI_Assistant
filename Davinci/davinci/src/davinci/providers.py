"""Provider contract and approved package discovery; never execute code from config files."""

import importlib.metadata
import json
from typing import Any, Protocol
from urllib.parse import urlparse

import boto3
import httpx
from botocore.config import Config
from pydantic import BaseModel, ConfigDict, Field

from davinci.config import Settings
from davinci.schemas import ModelDefinition


class ProviderResult(BaseModel):
    output: Any
    usage: dict[str, int] = Field(default_factory=dict)


class Provider(Protocol):
    version: str

    def validate(self, model: ModelDefinition) -> None: ...
    def invoke(self, model: ModelDefinition, payload: dict, request_id: str) -> ProviderResult: ...


class HTTPOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str
    secret_ref: str | None = None
    auth_header: str = "Authorization"
    auth_prefix: str = "Bearer "
    request_id_header: str = "X-Request-ID"


class HTTPProvider:
    version = "1"

    def __init__(self, settings: Settings):
        self.settings = settings

    def validate(self, model):
        opts = HTTPOptions.model_validate(model.options)
        url = urlparse(opts.endpoint)
        if url.username or url.password or url.fragment:
            raise ValueError("Endpoint cannot contain credentials or fragments")
        schemes = ("https", "http") if self.settings.allow_insecure_http else ("https",)
        if url.scheme not in schemes or url.hostname not in self.settings.allowed_http_hosts:
            raise ValueError("Endpoint must use an approved scheme and exact hostname")
        if model.operation != "predict":
            raise ValueError("HTTP adapter supports predict only")
        if opts.secret_ref and not any(
            opts.secret_ref.startswith(prefix) for prefix in self.settings.allowed_secret_prefixes
        ):
            raise ValueError("Secret reference is outside approved prefixes")

    def invoke(self, model, payload, request_id):
        self.validate(model)
        opts = HTTPOptions.model_validate(model.options)
        headers = {opts.request_id_header: request_id}
        if opts.secret_ref:
            secret = boto3.client("secretsmanager", region_name=self.settings.aws_region)
            # Store the token as a plain SecretString, not in model configuration.
            token = secret.get_secret_value(SecretId=opts.secret_ref)["SecretString"]
            headers[opts.auth_header] = opts.auth_prefix + token
        # Never retry inference automatically or follow redirects to another host.
        with (
            httpx.Client(
                timeout=model.timeout_seconds, follow_redirects=False, trust_env=False
            ) as client,
            client.stream("POST", opts.endpoint, json=payload, headers=headers) as response,
        ):
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > self.settings.response_max_bytes:
                    raise ValueError("Provider response exceeded configured limit")
        return ProviderResult(output=json.loads(body))


class BedrockOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_id: str
    region: str | None = None
    inference_config: dict[str, Any] = Field(default_factory=dict)


class BedrockProvider:
    version = "1"

    def __init__(self, settings):
        self.settings = settings

    def validate(self, model):
        BedrockOptions.model_validate(model.options)
        if model.operation != "converse":
            raise ValueError("Bedrock adapter supports Converse-compatible models only")

    def invoke(self, model, payload, request_id):
        self.validate(model)
        opts = BedrockOptions.model_validate(model.options)
        allowed = {
            "messages",
            "system",
            "inferenceConfig",
            "toolConfig",
            "additionalModelRequestFields",
        }
        if set(payload) - allowed or "messages" not in payload:
            raise ValueError("Converse payload requires messages and supported request fields")
        request = {"inferenceConfig": opts.inference_config, **payload}
        client = boto3.client(
            "bedrock-runtime",
            region_name=opts.region or self.settings.aws_region,
            config=Config(
                read_timeout=model.timeout_seconds,
                connect_timeout=5,
                retries={"total_max_attempts": 1},
            ),
        )
        result = client.converse(modelId=opts.model_id, **request)
        return ProviderResult(output=result["output"], usage=result.get("usage", {}))


class Providers:
    def __init__(self, settings):
        self.items: dict[str, Provider] = {}
        for name, factory in {"http": HTTPProvider, "bedrock": BedrockProvider}.items():
            if name in settings.allowed_plugins:
                self.items[name] = factory(settings)
        for entry in importlib.metadata.entry_points(group="davinci.providers"):
            if entry.name not in settings.allowed_plugins:
                continue
            if entry.name in self.items:
                raise ValueError(f"Duplicate provider registration: {entry.name}")
            self.items[entry.name] = entry.load()(settings)

    def resolve(self, model):
        provider = self.items.get(model.provider)
        if provider is None or provider.version != model.plugin_version:
            raise ValueError("Provider or plugin version is not installed and approved")
        provider.validate(model)
        return provider
