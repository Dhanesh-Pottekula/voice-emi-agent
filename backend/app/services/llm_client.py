import json
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

import openai
from google import genai
from google.genai import types as genai_types

from app.config import Settings

_JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


@dataclass
class NormalizedToolCall:
    """Provider-agnostic representation of a model tool/function call."""

    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class NormalizedLLMResponse:
    """Provider-agnostic response returned by BaseTextLLMClient."""

    text: str
    tool_calls: list[NormalizedToolCall] = field(default_factory=list)
    actual_model: str = ""
    prompt_tokens: int = 0
    cached_tokens: int = 0
    latency_ms: float = 0.0


def parse_json_safely(raw_text: str) -> dict[str, Any]:
    """Parse JSON from raw model output, stripping markdown fences and surrounding prose."""
    cleaned = raw_text.strip()
    if not cleaned:
        return {}
    cleaned = _JSON_FENCE_RE.sub("", cleaned).strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else {"value": parsed}
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            parsed = json.loads(cleaned[start : end + 1])
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        raise


class BaseTextLLMClient(ABC):
    """Abstract interface for text and tool-calling LLM providers."""

    model: str

    @abstractmethod
    async def generate_text(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        json_mode: bool = False,
    ) -> NormalizedLLMResponse:
        """Generate a plain text or JSON response."""

    @abstractmethod
    async def generate_with_tools(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> NormalizedLLMResponse:
        """Generate a response that may include tool/function calls."""


class GeminiTextClient(BaseTextLLMClient):
    """Native Google Gemini async client preserving Gemini 3.5+ invariants."""

    def __init__(self, api_key: str, model: str, role: str) -> None:
        self.model = model
        self._role = role
        self._client = genai.Client(api_key=api_key)

    def _build_contents(
        self, messages: list[dict[str, Any]]
    ) -> list[genai_types.Content]:
        contents: list[genai_types.Content] = []
        for msg in messages:
            role = msg.get("role", "user")
            if role == "assistant":
                parts: list[genai_types.Part] = []
                text = (msg.get("content") or "").strip()
                if text:
                    parts.append(genai_types.Part.from_text(text=text))
                for tc in msg.get("tool_calls") or []:
                    parts.append(
                        genai_types.Part.from_function_call(
                            name=tc["name"],
                            args=tc.get("arguments") or {},
                        )
                    )
                if parts:
                    contents.append(genai_types.Content(role="model", parts=parts))
            elif role == "tool":
                contents.append(
                    genai_types.Content(
                        role="user",
                        parts=[
                            genai_types.Part.from_function_response(
                                name=msg["name"],
                                response={"result": msg.get("content", "")},
                            )
                        ],
                    )
                )
            else:
                contents.append(
                    genai_types.Content(
                        role="user",
                        parts=[genai_types.Part.from_text(text=str(msg.get("content", "")))],
                    )
                )
        return contents

    @staticmethod
    def _to_gemini_tools(tools: list[dict[str, Any]]) -> list[genai_types.Tool]:
        decls: list[genai_types.FunctionDeclaration] = []
        for t in tools:
            params = t.get("parameters") or {"type": "object", "properties": {}}
            decls.append(
                genai_types.FunctionDeclaration(
                    name=t["name"],
                    description=t.get("description", ""),
                    parameters=params,
                )
            )
        return [genai_types.Tool(function_declarations=decls)]

    @staticmethod
    def _extract_response(
        response: Any, fallback_model: str, latency_ms: float
    ) -> NormalizedLLMResponse:
        text_parts: list[str] = []
        tool_calls: list[NormalizedToolCall] = []

        candidates = getattr(response, "candidates", None) or []
        if candidates and getattr(candidates[0], "content", None):
            for part in getattr(candidates[0].content, "parts", None) or []:
                part_text = getattr(part, "text", None)
                if part_text:
                    text_parts.append(str(part_text))
                fc = getattr(part, "function_call", None)
                if fc is not None:
                    tool_calls.append(
                        NormalizedToolCall(
                            id=f"call_{uuid4().hex[:12]}",
                            name=str(fc.name),
                            arguments=dict(fc.args or {}),
                        )
                    )

        usage = getattr(response, "usage_metadata", None)
        prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
        cached_tokens = int(getattr(usage, "cached_content_token_count", 0) or 0)
        actual_model = str(getattr(response, "model_version", None) or fallback_model)

        return NormalizedLLMResponse(
            text=" ".join(t.strip() for t in text_parts if t.strip()).strip(),
            tool_calls=tool_calls,
            actual_model=actual_model,
            prompt_tokens=prompt_tokens,
            cached_tokens=cached_tokens,
            latency_ms=round(latency_ms, 1),
        )

    def _thinking_config(self) -> genai_types.ThinkingConfig | None:
        if self._role in ("voice", "eval_agent"):
            return genai_types.ThinkingConfig(thinking_level="MINIMAL")
        return None

    async def generate_text(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        json_mode: bool = False,
    ) -> NormalizedLLMResponse:
        config_kwargs: dict[str, Any] = {"system_instruction": system_prompt}
        if json_mode:
            config_kwargs["response_mime_type"] = "application/json"
        tc = self._thinking_config()
        if tc is not None:
            config_kwargs["thinking_config"] = tc

        t0 = time.perf_counter()
        response = await self._client.aio.models.generate_content(
            model=self.model,
            contents=self._build_contents(messages),
            config=genai_types.GenerateContentConfig(**config_kwargs),
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return self._extract_response(response, self.model, elapsed_ms)

    async def generate_with_tools(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> NormalizedLLMResponse:
        config_kwargs: dict[str, Any] = {
            "system_instruction": system_prompt,
            "tools": self._to_gemini_tools(tools),
        }
        tc = self._thinking_config()
        if tc is not None:
            config_kwargs["thinking_config"] = tc

        t0 = time.perf_counter()
        response = await self._client.aio.models.generate_content(
            model=self.model,
            contents=self._build_contents(messages),
            config=genai_types.GenerateContentConfig(**config_kwargs),
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return self._extract_response(response, self.model, elapsed_ms)


class OpenAICompatibleTextClient(BaseTextLLMClient):
    """OpenAI-compatible async client for local OmniRoute."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 45.0,
        provider_name: str = "openai",
        role: str = "",
    ) -> None:
        self.model = model
        self._base_url = base_url
        self._provider_name = provider_name
        self._role = role
        self._client = openai.AsyncOpenAI(
            base_url=base_url,
            api_key=api_key or "omniroute-local",
            timeout=timeout_seconds,
        )

    def _connection_error(self, exc: Exception) -> RuntimeError:
        label = "Groq" if self._provider_name == "groq" else "OmniRoute"
        return RuntimeError(
            f"Cannot connect to {label} at {self._base_url}. Make sure '{self._provider_name}' is reachable."
        )

    def _should_pass_low_reasoning(self) -> bool:
        return (
            self._provider_name == "groq"
            and "gpt-oss" in self.model.lower()
            and self._role in ("voice", "eval_agent")
        )

    @staticmethod
    def _build_messages(
        system_prompt: str, messages: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for msg in messages:
            role = msg.get("role", "user")
            if role == "assistant":
                entry: dict[str, Any] = {
                    "role": "assistant",
                    "content": msg.get("content") or "",
                }
                if msg.get("tool_calls"):
                    entry["tool_calls"] = [
                        {
                            "id": tc["id"],
                            "type": "function",
                            "function": {
                                "name": tc["name"],
                                "arguments": json.dumps(tc.get("arguments") or {}),
                            },
                        }
                        for tc in msg["tool_calls"]
                    ]
                out.append(entry)
            elif role == "tool":
                out.append(
                    {
                        "role": "tool",
                        "tool_call_id": msg.get("tool_call_id", ""),
                        "content": str(msg.get("content", "")),
                    }
                )
            else:
                out.append({"role": "user", "content": str(msg.get("content", ""))})
        return out

    @staticmethod
    def _to_openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("parameters")
                    or {"type": "object", "properties": {}},
                },
            }
            for t in tools
        ]

    def _extract_response(
        self, response: Any, latency_ms: float
    ) -> NormalizedLLMResponse:
        choice = response.choices[0]
        message = choice.message
        text = (getattr(message, "content", None) or "").strip()

        tool_calls: list[NormalizedToolCall] = []
        for tc in getattr(message, "tool_calls", None) or []:
            raw_args = getattr(tc.function, "arguments", "") or ""
            try:
                parsed_args = parse_json_safely(raw_args) if raw_args.strip() else {}
            except Exception:
                parsed_args = {}
            tool_calls.append(
                NormalizedToolCall(
                    id=str(tc.id),
                    name=str(tc.function.name),
                    arguments=parsed_args,
                )
            )

        usage = getattr(response, "usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        details = getattr(usage, "prompt_tokens_details", None)
        cached_tokens = int(getattr(details, "cached_tokens", 0) or 0)
        actual_model = str(getattr(response, "model", None) or self.model)

        return NormalizedLLMResponse(
            text=text,
            tool_calls=tool_calls,
            actual_model=actual_model,
            prompt_tokens=prompt_tokens,
            cached_tokens=cached_tokens,
            latency_ms=round(latency_ms, 1),
        )

    async def generate_text(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        json_mode: bool = False,
    ) -> NormalizedLLMResponse:
        oai_messages = self._build_messages(system_prompt, messages)
        kwargs: dict[str, Any] = {"model": self.model, "messages": oai_messages}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        t0 = time.perf_counter()
        try:
            response = await self._client.chat.completions.create(**kwargs)
        except openai.APIConnectionError as exc:
            raise self._connection_error(exc) from exc
        except openai.BadRequestError:
            if not json_mode:
                raise
            kwargs.pop("response_format", None)
            try:
                response = await self._client.chat.completions.create(**kwargs)
            except openai.APIConnectionError as exc:
                raise self._connection_error(exc) from exc

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return self._extract_response(response, elapsed_ms)

    async def generate_with_tools(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> NormalizedLLMResponse:
        oai_messages = self._build_messages(system_prompt, messages)
        oai_tools = self._to_openai_tools(tools)

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": oai_messages,
            "tools": oai_tools,
        }
        if self._should_pass_low_reasoning():
            kwargs["extra_body"] = {"reasoning_effort": "low"}

        t0 = time.perf_counter()
        try:
            response = await self._client.chat.completions.create(**kwargs)
        except openai.APIConnectionError as exc:
            raise self._connection_error(exc) from exc
        except openai.BadRequestError:
            if "extra_body" not in kwargs:
                raise
            kwargs.pop("extra_body", None)
            try:
                response = await self._client.chat.completions.create(**kwargs)
            except openai.APIConnectionError as exc:
                raise self._connection_error(exc) from exc

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return self._extract_response(response, elapsed_ms)


def build_text_llm(role: str, settings: Settings) -> BaseTextLLMClient:
    """Instantiate the configured Gemini, OmniRoute, or Groq LLM client for a role."""
    provider, model = settings.get_role_config(role)
    if provider == "groq":
        return OpenAICompatibleTextClient(
            base_url=settings.groq_base_url,
            api_key=settings.groq_api_key,
            model=model,
            timeout_seconds=settings.groq_timeout_seconds,
            provider_name="groq",
            role=role,
        )
    if provider == "openai":
        return OpenAICompatibleTextClient(
            base_url=settings.omniroute_base_url,
            api_key=settings.omniroute_api_key,
            model=model,
            timeout_seconds=settings.omniroute_timeout_seconds,
            provider_name="openai",
            role=role,
        )
    return GeminiTextClient(
        api_key=settings.gemini_api_key,
        model=model,
        role=role,
    )
