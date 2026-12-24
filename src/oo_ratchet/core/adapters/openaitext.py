"""The advisor's text model over the OpenAI SDK's Responses API.

Every request sets ``store: false``: OpenAI stores Responses by default and this
tool sends source code. The key is read once, at construction, from the
environment variable the caller names; it is held in a masked wrapper and is
never logged or placed in an error. Logs carry sizes and the model name only,
never the prompt or the reply.

Three guards keep the prompt and key on one request to the named host. The
``openai``, ``httpx2`` and ``httpcore2`` loggers are raised to WARNING at
construction, because at DEBUG the HTTP layer logs request URLs and connection
detail, the SDK logs request metadata, and ``punt_observe`` writes the root
logger's DEBUG records to a file. The SDK client
is built without the environment: its ``OPENAI_*`` variables are hidden while it
is constructed, and only then. That is not thread-safe, so construct the adapter
once, at startup, before other threads read the environment. Its HTTP client
ignores ``HTTP(S)_PROXY``, ``ALL_PROXY`` and ``SSL_CERT_FILE``.
The base URL must be https, or http to a loopback host.

The live test (``tests/goal/test_openai_live.py``, run against api.openai.com on
2026-11-29) settled these facts for ``gpt-6.1-terra``, ``gpt-6.2-sol`` and
``gpt-6.2-astra`` (and ``gpt-6-luna``, which no tier uses). ``store: false`` is
accepted and the reply completes with text. Each rejects ``temperature`` with a
400 and accepts ``text.format = json_object``, so ``PROFILES`` records exactly
that and the adapter never sends ``temperature``. It sends ``json_object`` only
when ``OpenAiSettings.json_output`` is True and the profile allows it, and then
the prompt must mention JSON: OpenAI answers 400 otherwise (confirmed live on
2026-11-29), so the adapter refuses such a prompt before any request. A
tier is a model, and ``reasoning.effort`` (low, medium, high) is a second,
independent setting that all four accept (ruling R15). The 6.x ids are aliases
that can change under us, so Unit 16 records the model id it ran.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import re
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Final, Protocol, Self, cast
from urllib.parse import SplitResult, urlsplit

import anyio
import httpx2
import openai

from oo_ratchet.core.domain.modelerror import ModelError

logger = logging.getLogger(__name__)

DEFAULT_KEY_VARIABLE: Final = "OPENAI_API_KEY"
MODEL_VARIABLE: Final = "OO_RATCHET_MODEL"
BASE_URL_VARIABLE: Final = "OO_RATCHET_LLM_BASE_URL"
DEFAULT_BASE_URL: Final = "https://api.openai.com/v1"
DEFAULT_TIER: Final = "high"
DEFAULT_TIMEOUT_SECONDS: Final = 60.0
DEFAULT_MAX_REPLY_BYTES: Final = 1048576

# Each tier id was confirmed by the live test on 2026-11-29; the ids are aliases.
MODEL_TIERS: Final[Mapping[str, str]] = {
    "low": "gpt-6.1-terra",
    "medium": "gpt-6.2-sol",
    "high": "gpt-6.2-astra",
}

_TOKEN = re.compile(r"^[a-z][a-z_]{0,39}$")


class TextModel(Protocol):
    """Reply to one prompt with text; reconciled with the application port."""

    def complete(self, prompt: str) -> str:
        """Return the model's reply text for ``prompt``."""
        ...


class _Reply(Protocol):
    @property
    def output_text(self) -> str: ...


class _Responses(Protocol):
    def create(self, **kwargs: Any) -> _Reply: ...


class _Client(Protocol):
    @property
    def responses(self) -> _Responses: ...


_ClientFactory = Callable[[str, str, float], _Client]


@dataclass(frozen=True)
class ModelProfile:
    """Which optional request parameters one model accepts."""

    temperature: bool = False
    response_format: bool = False

    @classmethod
    def lookup(cls, model: str, table: Mapping[str, ModelProfile]) -> ModelProfile:
        """Return the model's profile; an unknown model sends neither parameter."""
        return table.get(model, cls())


# The live test (2026-11-29): all three reject temperature, all accept json_object.
_JSON_ONLY = ModelProfile(temperature=False, response_format=True)
PROFILES: Final[Mapping[str, ModelProfile]] = {
    "gpt-6.1-terra": _JSON_ONLY,
    "gpt-6.2-sol": _JSON_ONLY,
    "gpt-6.2-astra": _JSON_ONLY,
}


@dataclass(frozen=True)
class _ModelChoice:
    """Resolve the model setting: config, then ``OO_RATCHET_MODEL``, then the tier."""

    setting: str | None = None

    def resolve(self, env: Mapping[str, str]) -> str:
        """Return an exact model id; a tier name maps through ``MODEL_TIERS``."""
        for value in (self.setting, env.get(MODEL_VARIABLE)):
            if value and value.strip():
                return self._exact(value.strip())
        return MODEL_TIERS[DEFAULT_TIER]

    @staticmethod
    def _exact(value: str) -> str:
        return MODEL_TIERS.get(value, value)


class _Secret:
    """A key whose text and repr never show the value."""

    _value: str

    def __new__(cls, value: str) -> Self:
        self = super().__new__(cls)
        self._value = value
        return self

    def reveal(self) -> str:
        """Return the key, for the one call that builds the SDK client."""
        return self._value

    def __repr__(self) -> str:
        return "<masked>"

    __str__ = __repr__


class _SdkFailure:
    """Map an SDK exception to a ModelError holding only a status and a token."""

    @staticmethod
    def to_model_error(exc: openai.OpenAIError) -> ModelError:
        """Return the ModelError for ``exc``; the SDK's message and body are dropped."""
        if isinstance(exc, openai.APITimeoutError):
            return ModelError("timeout")
        if isinstance(exc, openai.APIConnectionError):
            return ModelError("connection_error")
        if isinstance(exc, openai.APIStatusError):
            return ModelError(_SdkFailure._token(exc), exc.status_code)
        return ModelError("sdk_error")

    @staticmethod
    def _token(exc: openai.APIStatusError) -> str:
        token = getattr(exc, "type", None)
        if isinstance(token, str) and _TOKEN.match(token):
            return token
        return "api_error"


# openai 3 wraps only httpx2.RequestError (and ssl, anyio.EndOfStream) in
# APIConnectionError; these escape the SDK unwrapped.
_TRANSPORT: Final = (
    httpx2.HTTPError,
    httpx2.InvalidURL,
    httpx2.CookieConflict,
    anyio.BrokenResourceError,
    anyio.ClosedResourceError,
)
_SDK_LOGGERS: Final = ("openai", "httpx2", "httpcore2")
_UNEXPECTED: Final = (
    ArithmeticError,
    AttributeError,
    LookupError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)


@contextmanager
def _without_sdk_environment() -> Generator[None]:
    """Hide the ``OPENAI_*`` variables the SDK reads, then put them back."""
    hidden = {k: v for k, v in os.environ.items() if k.startswith("OPENAI_")}
    for name in hidden:
        del os.environ[name]
    try:
        yield
    finally:
        os.environ.update(hidden)


def _utf8_size(text: str) -> int | None:
    """Return the UTF-8 size of ``text``, or None if it cannot be encoded.

    A lone surrogate cannot be sent or returned as UTF-8, so it is refused.
    """
    try:
        return len(text.encode("utf-8"))
    except UnicodeEncodeError:
        return None


def _quiet_sdk_loggers() -> None:
    for name in _SDK_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def _sdk_client(key: str, base_url: str, timeout: float) -> openai.OpenAI:
    http = httpx2.Client(trust_env=False, timeout=timeout)
    with _without_sdk_environment():
        return openai.OpenAI(
            api_key=key,
            base_url=base_url,
            timeout=timeout,
            max_retries=0,
            http_client=http,
        )


def _build_client(key: str, base_url: str, timeout: float) -> _Client:
    return cast("_Client", _sdk_client(key, base_url, timeout))


class _BaseUrl:
    """The one place the base URL is checked: https, or http to loopback."""

    @staticmethod
    def checked(url: str) -> str:
        """Return ``url`` if it may carry the key; else raise ModelError."""
        if not _BaseUrl._allowed(url):
            logger.warning("Base URL from %s was refused", BASE_URL_VARIABLE)
            raise ModelError("base_url_refused")
        return url

    @staticmethod
    def _allowed(url: str) -> bool:
        parts = _BaseUrl._split(url)
        return (
            parts is not None
            and _BaseUrl._plain(parts)
            and _BaseUrl._scheme_fits(parts)
        )

    @staticmethod
    def _split(url: str) -> SplitResult | None:
        try:
            parts = urlsplit(url)
            int(parts.port or 0)  # reading the port validates it
        except ValueError:
            return None
        return parts

    @staticmethod
    def _plain(parts: SplitResult) -> bool:
        """Report a named host and no credentials in the URL."""
        return (
            bool(parts.hostname) and parts.username is None and parts.password is None
        )

    @staticmethod
    def _scheme_fits(parts: SplitResult) -> bool:
        if parts.scheme == "https":
            return True
        return parts.scheme == "http" and _BaseUrl._loopback(parts.hostname or "")

    @staticmethod
    def _loopback(host: str) -> bool:
        if host == "localhost":
            return True
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return False


@dataclass(frozen=True)
class OpenAiSettings:
    """What the repository's ``llm`` settings give one ``OpenAiText``."""

    model: str | None = None
    api_key_env: str = DEFAULT_KEY_VARIABLE
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_reply_bytes: int = DEFAULT_MAX_REPLY_BYTES
    json_output: bool = False
    effort: str | None = None


class OpenAiText:
    """A ``TextModel`` over ``client.responses.create``."""

    _model: str
    _profile: ModelProfile
    _json_output: bool
    _effort: str | None
    _timeout: float
    _max_reply_bytes: int
    _client: _Client

    def __new__(
        cls,
        settings: OpenAiSettings = OpenAiSettings(),
        *,
        env: Mapping[str, str] | None = None,
        client_factory: _ClientFactory = _build_client,
        profiles: Mapping[str, ModelProfile] = PROFILES,
    ) -> Self:
        """Build the model client from ``settings``, reading the key from ``env``.

        ``env`` defaults to the process environment.

        Raises:
            ModelError: the key variable is unset or the base URL is refused.
        """
        environment = os.environ if env is None else env
        self = super().__new__(cls)
        self._model = _ModelChoice(settings.model).resolve(environment)
        self._profile = ModelProfile.lookup(self._model, profiles)
        self._json_output = settings.json_output
        self._effort = settings.effort
        self._timeout = settings.timeout_seconds
        self._max_reply_bytes = settings.max_reply_bytes
        key = cls._read_key(environment, settings.api_key_env)
        base_url = _BaseUrl.checked(
            environment.get(BASE_URL_VARIABLE) or DEFAULT_BASE_URL
        )
        _quiet_sdk_loggers()
        self._client = client_factory(key.reveal(), base_url, self._timeout)
        return self

    @staticmethod
    def _read_key(env: Mapping[str, str], name: str) -> _Secret:
        value = env.get(name, "")
        if not value.strip():
            logger.warning("Key variable %r is not set; no model call is made", name)
            raise ModelError("api_key_unset")
        return _Secret(value)

    @staticmethod
    def checked_base_url(url: str) -> str:
        """Return ``url`` if it may carry the key (https, or http to loopback)."""
        return _BaseUrl.checked(url)

    @staticmethod
    def sdk_client(key: str, base_url: str, timeout: float) -> openai.OpenAI:
        """Build the hardened SDK client: no ``OPENAI_*`` or proxy environment."""
        return _sdk_client(key, base_url, timeout)

    def __repr__(self) -> str:
        return f"OpenAiText(model={self._model!r})"

    def complete(self, prompt: str) -> str:
        """Send ``prompt`` and return the reply text, or raise ModelError."""
        size = _utf8_size(prompt)
        if size is None:
            logger.warning("Prompt is not valid UTF-8 text; no model call is made")
            raise ModelError("bad_prompt")
        logger.info(
            "Asked openai (%s): %d prompt bytes, store=false", self._model, size
        )
        outcome = self._attempt(self._client, self.request(prompt))
        if isinstance(outcome, ModelError):
            logger.warning("Model call failed: %s", outcome)
            raise outcome
        return self._checked(outcome)

    @staticmethod
    def _attempt(client: _Client, request: dict[str, Any]) -> str | ModelError:
        """Return the reply text or the failure; raising is left to the caller.

        Returning the failure keeps the SDK exception out of its ``__context__``.
        """
        try:
            reply = client.responses.create(**request)
        except openai.OpenAIError as exc:
            return _SdkFailure.to_model_error(exc)
        except (*_TRANSPORT, *_UNEXPECTED):
            return ModelError("sdk_error")
        try:
            return reply.output_text
        except (openai.OpenAIError, *_UNEXPECTED):
            return ModelError("bad_reply")

    def request(self, prompt: str) -> dict[str, Any]:
        """Return the request body ``complete`` sends; the key is not part of it."""
        request: dict[str, Any] = {
            "model": self._model,
            "input": prompt,
            "store": False,
            "timeout": self._timeout,
        }
        if self._effort is not None:
            request["reasoning"] = {"effort": self._effort}
        if self._profile.temperature:
            request["temperature"] = 0.0
        if self._json_output and self._profile.response_format:
            self._require_json_word(prompt)
            request["text"] = {"format": {"type": "json_object"}}
        return request

    @staticmethod
    def _require_json_word(prompt: str) -> None:
        """Refuse a prompt that never says JSON: JSON mode answers it with a 400."""
        if "json" not in prompt.lower():
            logger.warning("JSON output was asked for but the prompt never says JSON")
            raise ModelError("json_mode_needs_json_prompt")

    def _checked(self, text: object) -> str:
        if not isinstance(text, str) or not text.strip():
            logger.warning("Model reply was empty")
            raise ModelError("empty_reply")
        size = _utf8_size(text)
        if size is None:
            logger.warning("Model reply is not valid UTF-8 text")
            raise ModelError("bad_reply")
        if size > self._max_reply_bytes:
            logger.warning("Model reply of %d bytes is over the cap", size)
            raise ModelError("reply_too_large")
        logger.info("Model replied with %d bytes", size)
        return text
