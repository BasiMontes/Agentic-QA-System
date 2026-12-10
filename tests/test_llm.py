import httpx
import pytest

from agentic_qa.llm import ModelError, OpenAICompatibleClient


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


def test_client_posts_openai_shape_and_reads_usage(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse(
            {
                "choices": [{"message": {"content": "{\"ok\": true}"}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7},
            }
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    client = OpenAICompatibleClient(api_key="secret", model="m1", base_url="https://x.test/v1/")

    response = client.complete_json("system", "user")

    assert captured["url"] == "https://x.test/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer secret"
    assert captured["json"]["response_format"] == {"type": "json_object"}
    assert captured["json"]["temperature"] == 0
    assert (response.prompt_tokens, response.completion_tokens) == (11, 7)


def test_client_without_key_fails_fast():
    with pytest.raises(ModelError, match="no API key"):
        OpenAICompatibleClient(api_key="")


def test_network_error_becomes_model_error(monkeypatch):
    def fake_post(url, **kwargs):
        raise httpx.ConnectError("boom")

    monkeypatch.setattr(httpx, "post", fake_post)
    client = OpenAICompatibleClient(api_key="secret")

    with pytest.raises(ModelError, match="model call failed"):
        client.complete_json("system", "user")


def test_unexpected_payload_becomes_model_error(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda url, **kwargs: FakeResponse({}))
    client = OpenAICompatibleClient(api_key="secret")

    with pytest.raises(ModelError, match="unexpected model response"):
        client.complete_json("system", "user")


def test_account_call_records_tokens_cost_and_latency():
    from agentic_qa.llm import ModelResponse, account_call

    class Client:
        provider = "fake"
        model = "m1"

        def complete_json(self, system, user):
            raise AssertionError("not called")

    call = account_call(
        Client(),
        ModelResponse(text="{}", prompt_tokens=1_000_000, completion_tokens=500_000),
        latency_ms=1234,
        input_price_per_1m=1.50,
        output_price_per_1m=7.50,
    )

    assert call.provider == "fake"
    assert call.cost_usd == pytest.approx(5.25)
    assert call.latency_ms == 1234


def test_from_env_defaults_the_timeout(monkeypatch):
    from agentic_qa.llm import DEFAULT_TIMEOUT

    monkeypatch.setenv("QA_MODEL_API_KEY", "secret")
    monkeypatch.delenv("QA_MODEL_TIMEOUT", raising=False)

    assert OpenAICompatibleClient.from_env().timeout == DEFAULT_TIMEOUT


def test_from_env_reads_the_timeout(monkeypatch):
    monkeypatch.setenv("QA_MODEL_API_KEY", "secret")
    monkeypatch.setenv("QA_MODEL_TIMEOUT", "300")

    assert OpenAICompatibleClient.from_env().timeout == 300.0


def test_from_env_rejects_a_bad_timeout(monkeypatch):
    monkeypatch.setenv("QA_MODEL_API_KEY", "secret")
    monkeypatch.setenv("QA_MODEL_TIMEOUT", "fast")

    with pytest.raises(ModelError, match="QA_MODEL_TIMEOUT must be a number"):
        OpenAICompatibleClient.from_env()


def test_from_env_rejects_a_non_positive_timeout(monkeypatch):
    monkeypatch.setenv("QA_MODEL_API_KEY", "secret")
    monkeypatch.setenv("QA_MODEL_TIMEOUT", "0")

    with pytest.raises(ModelError, match="greater than zero"):
        OpenAICompatibleClient.from_env()
