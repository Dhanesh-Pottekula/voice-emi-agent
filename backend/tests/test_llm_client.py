from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import openai
import pytest
from livekit.plugins import google as lk_google
from livekit.plugins import openai as lk_openai

from app.config import Settings
from app.services.llm_client import (
    GeminiTextClient,
    OpenAICompatibleTextClient,
    build_text_llm,
    parse_json_safely,
)
from app.voice.llm_factory import build_voice_llm


def test_parse_json_safely_variants() -> None:
    assert parse_json_safely('{"a": 1, "b": "ok"}') == {"a": 1, "b": "ok"}
    assert parse_json_safely('```json\n{"a": 2}\n```') == {"a": 2}
    assert parse_json_safely('Here is the result:\n{"a": 3}\nThanks!') == {"a": 3}


def test_build_text_llm_routing() -> None:
    gemini_settings = Settings(gemini_api_key="test-key", eval_agent_provider="gemini")
    assert isinstance(build_text_llm("eval_agent", gemini_settings), GeminiTextClient)

    oai_settings = Settings(
        eval_agent_provider="openai",
        eval_agent_model="voice-tools-free",
        omniroute_base_url="http://localhost:20128/v1",
    )
    client = build_text_llm("eval_agent", oai_settings)
    assert isinstance(client, OpenAICompatibleTextClient)
    assert client.model == "voice-tools-free"


@pytest.mark.asyncio
async def test_openai_compatible_client_text_tools_and_fallback() -> None:
    client = OpenAICompatibleTextClient(
        base_url="http://localhost:20128/v1",
        api_key="test",
        model="auto",
    )

    # 1. Tool call normalization + actual_model
    tool_resp = SimpleNamespace(
        model="qwen-2.5-72b-instruct",
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content="Checking now.",
                    tool_calls=[
                        SimpleNamespace(
                            id="tc_1",
                            function=SimpleNamespace(
                                name="verify_borrower",
                                arguments='{"last4": "4821"}',
                            ),
                        )
                    ],
                )
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=120,
            prompt_tokens_details=SimpleNamespace(cached_tokens=40),
        ),
    )

    with patch.object(
        client._client.chat.completions,
        "create",
        new=AsyncMock(return_value=tool_resp),
    ):
        res = await client.generate_with_tools(
            system_prompt="sys",
            messages=[{"role": "user", "content": "4821"}],
            tools=[{"name": "verify_borrower", "parameters": {"type": "object", "properties": {}}}],
        )
    assert res.text == "Checking now."
    assert res.actual_model == "qwen-2.5-72b-instruct"
    assert res.prompt_tokens == 120
    assert res.cached_tokens == 40
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "verify_borrower"
    assert res.tool_calls[0].arguments == {"last4": "4821"}

    # 2. response_format BadRequestError fallback retry
    req = httpx.Request("POST", "http://localhost:20128/v1/chat/completions")
    bad_resp = httpx.Response(400, request=req)
    bad_err = openai.BadRequestError("response_format unsupported", response=bad_resp, body=None)

    ok_resp = SimpleNamespace(
        model="llama-3.3-70b",
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}', tool_calls=[]))],
        usage=SimpleNamespace(prompt_tokens=50, prompt_tokens_details=None),
    )

    mock_create = AsyncMock(side_effect=[bad_err, ok_resp])
    with patch.object(client._client.chat.completions, "create", new=mock_create):
        res2 = await client.generate_text(
            system_prompt="sys",
            messages=[{"role": "user", "content": "hi"}],
            json_mode=True,
        )
    assert mock_create.await_count == 2
    assert parse_json_safely(res2.text) == {"ok": True}
    assert res2.actual_model == "llama-3.3-70b"


def test_build_voice_llm_routing() -> None:
    g_settings = Settings(gemini_api_key="test-key", voice_llm_provider="gemini")
    assert isinstance(build_voice_llm(g_settings), lk_google.LLM)

    o_settings = Settings(
        voice_llm_provider="openai",
        voice_llm_model="voice-tools-free",
        omniroute_base_url="http://localhost:20128/v1",
    )
    assert isinstance(build_voice_llm(o_settings), lk_openai.LLM)


def test_groq_routing_and_validation() -> None:
    groq_settings = Settings(
        eval_agent_provider="groq",
        eval_agent_model="openai/gpt-oss-120b",
        groq_api_key="gsk_test_key",
        groq_base_url="https://api.groq.com/openai/v1",
    )
    client = build_text_llm("eval_agent", groq_settings)
    assert isinstance(client, OpenAICompatibleTextClient)
    assert client.model == "openai/gpt-oss-120b"
    assert client._provider_name == "groq"
    assert client._should_pass_low_reasoning() is True

    voice_groq = Settings(
        voice_llm_provider="groq",
        voice_llm_model="openai/gpt-oss-120b",
        groq_api_key="gsk_test_key",
    )
    assert isinstance(build_voice_llm(voice_groq), lk_openai.LLM)

    missing_key_settings = Settings(
        eval_agent_provider="groq",
        eval_agent_model="openai/gpt-oss-120b",
        groq_api_key="",
    )
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        build_text_llm("eval_agent", missing_key_settings)
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        build_voice_llm(
            Settings(
                voice_llm_provider="groq",
                voice_llm_model="openai/gpt-oss-120b",
                groq_api_key="",
            )
        )
