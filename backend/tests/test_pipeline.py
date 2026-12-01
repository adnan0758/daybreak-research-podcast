import io
import json
import struct
import wave
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app import pipeline


def settings(tmp_path, **updates):
    values = dict(demo_mode=False, audio_dir=str(tmp_path / "audio"),
        tavily_api_key="search-secret", openai_api_key="writer-secret",
        openai_base_url="https://api.openai.com/v1", openai_model="gpt-4o-mini",
        gnani_api_key="speech-secret", gnani_tts_url="https://api.vachana.ai/api/v1/tts/inference",
        gnani_model="timbre-v2.5", gnani_language="en-IN", gnani_sample_rate=24000,
        resend_api_key="email-secret", email_from="Briefings <podcast@example.com>",
        frontend_url="https://podcast.example.com")
    values.update(updates)
    return SimpleNamespace(**values)


def audio(seconds=1, rate=16000):
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x01\x00" * round(seconds * rate))
    return output.getvalue()


def fresh_source(**updates):
    source = dict(title="A recent documented development", url="https://example.com/news",
                  content="A dated publisher excerpt with enough detail to ground a factual short briefing. " * 5,
                  published_date=(datetime.now(UTC) - timedelta(hours=2)).isoformat())
    source.update(updates)
    return source


def draft(source_ids=None, words=175):
    return {"title": "The latest evidence in context", "segments": [
        {"text": " ".join(["Evidence"] * words) + ".", "source_ids": source_ids or [1]}
        for _ in range(4)]}


def test_source_urls_reject_private_targets_and_unsafe_schemes():
    for value in ("javascript:alert(1)", "http://localhost/", "http://127.0.0.1/", "http://10.0.0.1/",
                  "http://[::1]/", "https://user:pass@example.com/", "http://a.internal/", "http://host/"):
        assert pipeline._public_url(value) is None
    assert pipeline._public_url("https://example.com/news#tracking") == "https://example.com/news"


def test_published_date_accepts_tavily_documented_rfc_date_format():
    published = (datetime.now(UTC) - timedelta(hours=2)).replace(microsecond=0)
    # Tavily's documented response is e.g. "Tue, 11 Mar 2025 17:00:00 GMT".
    assert pipeline._published(format_datetime(published, usegmt=True)) == published


@pytest.mark.asyncio
async def test_research_excludes_old_undated_private_and_duplicate_sources(tmp_path):
    calls = []
    def handler(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={"results": [fresh_source(), fresh_source(),
            fresh_source(url="https://old.example.com", published_date=(datetime.now(UTC) - timedelta(days=2)).isoformat()),
            fresh_source(url="https://nodate.example.com", published_date=None),
            fresh_source(url="http://127.0.0.1/private"),
            fresh_source(url="https://dateonly.example.com", published_date="2026-11-30")]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        sources = await pipeline._research(client, "a topic", settings(tmp_path))
    assert len(sources) == 1
    assert sources[0]["url"] == "https://example.com/news"
    assert calls[0]["time_range"] == "day"
    assert calls[0]["filter_by_published_date"] is True
    assert calls[0]["max_age_hours"] == 0


@pytest.mark.asyncio
async def test_no_sources_fails_without_inventing_script(tmp_path):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"results": []}))) as client:
        with pytest.raises(pipeline.PipelineError, match="No dated") as error:
            await pipeline._research(client, "a topic", settings(tmp_path))
    assert not error.value.retryable


def test_draft_requires_valid_citations_and_five_minute_word_budget():
    with pytest.raises(ValueError, match="source IDs"):
        pipeline._validate_draft(draft([9]), 2)
    with pytest.raises(ValueError, match="650 to 800"):
        pipeline._validate_draft(draft(words=20), 2)
    title, transcript, spoken = pipeline._validate_draft(draft([1, 2]), 2)
    assert len(spoken.split()) == 700
    assert "[1] [2]" in transcript
    assert "[1]" not in spoken


def test_chunking_bounds_long_sentences_without_dropping_words():
    original = " ".join(["context"] * 700)
    chunks = pipeline._chunks(original)
    assert all(len(part) <= 900 for part in chunks)
    assert " ".join(chunks) == original


def test_audio_checks_reject_error_pages_and_short_audio(tmp_path):
    with pytest.raises(pipeline.PipelineError, match="audio"):
        pipeline._wav(b"<html>Provider failure</html>" * 10)
    with pytest.raises(pipeline.PipelineError, match="four-to-six"):
        pipeline._write_wav(tmp_path / "bad.wav", [pipeline._wav(audio())])
    assert not (tmp_path / "bad.wav").exists()


@pytest.mark.asyncio
async def test_live_pipeline_uses_real_contracts_and_persists_playable_audio(tmp_path, monkeypatch):
    content = draft()
    speech = pipeline._validate_draft(content, 1)[2]
    chunk_count = len(pipeline._chunks(speech))
    requests = []
    def handler(request):
        body = json.loads(request.content)
        requests.append((request, body))
        if request.url.host == "api.tavily.com":
            return httpx.Response(200, json={"results": [fresh_source()]})
        if request.url.host == "api.openai.com":
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(content)}}]})
        assert request.url.host == "api.vachana.ai"
        assert request.headers["x-api-key-id"] == "speech-secret"
        assert "authorization" not in request.headers
        assert body["model"] == "timbre-v2.5"
        assert body["language"] == "en-IN"
        assert body["audio_config"]["container"] == "wav"
        assert body["audio_config"]["sample_width"] == 2
        assert "[1]" not in body["text"]
        return httpx.Response(200, content=audio(300 / chunk_count, rate=24000))
    actual_client = httpx.AsyncClient
    monkeypatch.setattr(pipeline.httpx, "AsyncClient", lambda **kwargs: actual_client(transport=httpx.MockTransport(handler), **kwargs))
    stages = []
    result = await pipeline.generate_episode("a current topic", "Kaveri", "episode-1", settings(tmp_path), stages.append)
    assert result["is_demo"] is False
    assert result["duration_seconds"] == pytest.approx(300, abs=1)
    assert Path(result["audio_path"]).is_file()
    assert stages == ["researching", "writing", "synthesizing"]
    assert len(requests) == 2 + chunk_count
    assert "[1]" in result["script"]


@pytest.mark.asyncio
async def test_demo_is_spoken_and_explicit_without_any_network(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline.httpx, "AsyncClient", lambda **kwargs: pytest.fail("demo called a provider"))
    result = await pipeline.generate_episode("user topic", "Kaveri", "demo-1", settings(tmp_path, demo_mode=True))
    assert result["is_demo"] is True
    assert result["sources"] == []
    assert "demonstration" in result["script"].lower()
    assert 240 <= result["duration_seconds"] <= 360
    assert 650 <= len(result["script"].split()) <= 800
    with wave.open(result["audio_path"]) as wav:
        samples = struct.unpack("<" + "h" * 16000, wav.readframes(16000))
    assert max(samples) - min(samples) > 200  # This is speech, not a silent placeholder.


@pytest.mark.asyncio
async def test_provider_error_is_redacted_and_nonretryable_for_invalid_key(tmp_path):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(
        401, json={"error": "bad key speech-secret"}))) as client:
        with pytest.raises(pipeline.PipelineError) as error:
            await pipeline._post(client, "https://provider.example/api", provider="Gnani speech synthesis",
                                 headers={}, payload={})
    assert "speech-secret" not in str(error.value)
    assert not error.value.retryable


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [429, 434, 503])
async def test_transient_errors_have_bounded_retries(monkeypatch, status):
    calls = []
    async def no_sleep(_):
        pass
    monkeypatch.setattr(pipeline.asyncio, "sleep", no_sleep)
    def handler(request):
        calls.append(request)
        return httpx.Response(status, text="private provider internals")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(pipeline.PipelineError) as error:
            await pipeline._post(client, "https://provider.example/api", provider="Research",
                                 headers={}, payload={})
    assert len(calls) == 3
    assert error.value.retryable
    assert "internals" not in str(error.value)


@pytest.mark.asyncio
async def test_email_uses_idempotency_and_safe_authenticated_link(tmp_path, monkeypatch):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"id": "message-123"})
    actual_client = httpx.AsyncClient
    monkeypatch.setattr(pipeline.httpx, "AsyncClient", lambda **kwargs: actual_client(transport=httpx.MockTransport(handler), **kwargs))
    await pipeline.send_episode_email("owner@example.com", "<User>", "<Test>", "episode-123", settings(tmp_path))
    body = json.loads(requests[0].content)
    assert requests[0].headers["idempotency-key"] == "episode-episode-123"
    assert body["to"] == ["owner@example.com"]
    assert "https://podcast.example.com/?episode=episode-123" in body["text"]
    assert "&lt;User&gt;" in body["html"]
    assert "<User>" not in body["html"]


@pytest.mark.asyncio
async def test_live_missing_credentials_never_falls_back_to_demo(tmp_path):
    with pytest.raises(pipeline.PipelineError, match="Live mode needs"):
        await pipeline.generate_episode("topic", "Kaveri", "episode-123", settings(tmp_path, tavily_api_key=""))


@pytest.mark.asyncio
async def test_episode_id_cannot_escape_audio_directory(tmp_path):
    with pytest.raises(pipeline.PipelineError, match="identifier"):
        await pipeline.generate_episode("topic", "Kaveri", "../escape", settings(tmp_path, demo_mode=True))
