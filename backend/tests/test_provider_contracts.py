import json

import httpx
import pytest
from pydantic import SecretStr


async def test_selected_profile_native_asr_and_no_secret_in_error(settings):
    from app.providers.aliyun.client import AliyunClient, ProviderError
    from app.providers.aliyun.asr import Transcriber

    calls = []
    cfg = settings.model_copy(update={"dashscope_api_key": SecretStr("private-test-key")})

    def request(req):
        calls.append(req)
        assert str(req.url).startswith(cfg.dashscope_native_base_url)
        assert json.loads(req.content)["model"] == "qwen-audio-3.0-asr-flash"
        return httpx.Response(403, json={"message": "private-test-key sensitive raw response"})

    async with AliyunClient(cfg, httpx.MockTransport(request)) as client:
        with pytest.raises(ProviderError) as err:
            await Transcriber(client).transcribe(b"wave", "wav", "request-key")
    assert "private-test-key" not in str(err.value) and len(calls) == 1


def test_native_word_milliseconds_preserved_and_text_only_remains_chunk():
    from app.providers.aliyun.asr import normalize

    response = {
        "output": {
            "text": "你好。",
            "sentence": {
                "sentence_end": True,
                "words": [
                    {"text": "你", "begin_time": 100, "end_time": 220},
                    {"text": "好", "punctuation": "。", "begin_time": 230, "end_time": 450},
                ],
            },
        }
    }
    item = normalize(response, 1000)
    assert item["timing_level"] == "provider_word"
    assert item["spans"][0]["start_ms"] == 100 and item["spans"][-1]["end_ms"] == 450
    fallback = normalize({"output": {"text": "只有文本"}}, 2000)
    assert fallback["timing_level"] == "chunk" and fallback["native_words"] == []
    assert fallback["spans"][0] == {
        "start_ms": 0,
        "end_ms": 2000,
        "text": "只有文本",
        "timing_source": "chunk",
    }


def test_sse_accumulated_final_sentences_do_not_lose_earlier_timestamps():
    from app.providers.aliyun.asr import normalize

    events = [
        {
            "output": {
                "text": "开箱",
                "sentence": {
                    "sentence_id": 1,
                    "sentence_end": True,
                    "begin_time": 100,
                    "end_time": 800,
                    "text": "开箱",
                },
            }
        },
        {
            "output": {
                "text": "开箱看看",
                "sentence": {
                    "sentence_id": 2,
                    "sentence_end": True,
                    "begin_time": 900,
                    "end_time": 1500,
                    "text": "看看",
                },
            }
        },
    ]
    result = normalize({"events": events}, 2000)
    assert result["timing_level"] == "provider_segment" and len(result["spans"]) == 2
    assert result["text"] == "开箱看看"


def test_unknown_or_invalid_timing_schema_is_explicit():
    from app.providers.aliyun.asr import normalize
    from app.providers.aliyun.client import ProviderError

    for value in [
        {"mystery": {}},
        {"output": {"text": "x", "segments": [{"start": 1, "end": 2}]}},
        {"output": {"text": "x", "sentence": {"words": [{"text": "x", "begin_time": 0, "end_time": 99999}]}}},
    ]:
        with pytest.raises(ProviderError):
            normalize(value, 1000)


def test_measured_mp3_padding_preserves_native_times_and_bounds_canonical_spans():
    from app.providers.aliyun.asr import normalize

    raw = {
        "output": {
            "text": "camera",
            "sentence": {
                "sentence_end": True,
                "words": [{"text": "camera", "begin_time": 59000, "end_time": 60030}],
            },
        }
    }
    result = normalize(raw, 60000, encoded_duration_ms=60084)
    assert result["native_words"][0]["end_ms"] == 60030
    assert result["spans"][0]["end_ms"] == 60000
    assert result["boundary_adjustments"][0]["reason"] == "encoded_audio_padding"


async def test_paid_timeout_is_not_retried_and_sse_is_parsed(settings):
    from app.providers.aliyun.client import AliyunClient, ProviderError

    count = 0

    def timeout(req):
        nonlocal count
        count += 1
        raise httpx.ReadTimeout("private endpoint trace", request=req)

    async with AliyunClient(settings, httpx.MockTransport(timeout)) as client:
        with pytest.raises(ProviderError):
            await client.request("/api/v1/services/aigc/multimodal-generation/generation", {})
    assert count == 1

    def sse(req):
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content='data: {"output":{"text":"你好","sentence":{"sentence_end":true,"text":"你好","begin_time":10,"end_time":500}}}\n\ndata: [DONE]\n\n'.encode(),
        )

    async with AliyunClient(settings, httpx.MockTransport(sse)) as client:
        response = await client.request("/api/v1/services/aigc/multimodal-generation/generation", {})
    assert len(response["events"]) == 1 and response["events"][0]["output"]["text"] == "你好"


async def test_interrupted_sse_cannot_become_successful_partial_transcript(settings):
    from app.providers.aliyun.client import AliyunClient, ProviderError

    def stream(req):
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=b'data: {"output":{"text":"unfinished","sentence":{"sentence_end":false,"text":"unfinished"}}}\n\n',
        )

    async with AliyunClient(settings, httpx.MockTransport(stream)) as client:
        with pytest.raises(ProviderError):
            await client.request("/api/v1/services/aigc/multimodal-generation/generation", {})


async def test_temporary_storage_deletes_only_objects_it_created(settings, tmp_path):
    from app.providers.storage import TemporaryAudioStore
    from app.contracts import DomainError

    deleted = []

    class SDK:
        def put_object_from_file(self, bucket, key, path):
            pass

        def pre_signed_url(self, method, bucket, key, expires):
            return type("URL", (), {"signed_url": "https://private.invalid/signed"})()

        def delete_object(self, bucket, key):
            deleted.append(key)

    store = TemporaryAudioStore(settings, sdk=SDK())
    file = tmp_path / "chunk.mp3"
    file.write_bytes(b"audio")
    key, url = await store.stage(file, "job-one")
    assert key.startswith("livestream-clipper/development/temporary/job-one/")
    with pytest.raises(DomainError):
        await store.remove("other-project/object.mp3")
    assert not deleted
    await store.remove(key)
    assert deleted == [key]


async def test_text_uses_selected_model_and_bounded_output(settings):
    from app.providers.aliyun.client import AliyunClient
    from app.providers.aliyun.text import TextAnalyzer

    requests = []

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        assert str(request.url) == settings.dashscope_base_url + "/chat/completions"
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"candidates":[]}'}}]})

    async with AliyunClient(settings, httpx.MockTransport(respond)) as client:
        output = await TextAnalyzer(client).analyze([{"role": "user", "content": "原话"}], "bounded-text")
    assert TextAnalyzer.document(output) == {"candidates": []}
    assert requests[0]["model"] == settings.answer_model and requests[0]["max_tokens"] == 2000
