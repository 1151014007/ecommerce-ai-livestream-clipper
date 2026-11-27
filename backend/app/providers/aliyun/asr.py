import base64
import math
import re

from app.providers.aliyun.client import ProviderError


def plain(text):
    return re.sub(r"\W", "", text, flags=re.UNICODE).casefold()


def normalize(response, duration_ms, *, encoded_duration_ms=None):
    encoded_duration_ms = duration_ms if encoded_duration_ms is None else encoded_duration_ms
    if abs(encoded_duration_ms - duration_ms) > 250:
        raise ProviderError("audio_duration_mismatch", "实际音频时长与媒体区间不一致")
    events = response.get("events", [response])
    sentences, text, seen_output = {}, "", False
    for event in events:
        output = event.get("output")
        if not isinstance(output, dict):
            continue
        seen_output = True
        if "segments" in output:
            raise ProviderError("unknown_timing_schema", "不识别此时间戳结构，需要核对模型协议")
        if isinstance(output.get("text"), str):
            text = output["text"].strip()
        value = output.get("sentences", output.get("sentence"))
        if isinstance(value, dict):
            value = [value]
        if value is not None and not isinstance(value, list):
            raise ProviderError("unknown_timing_schema", "句级时间戳结构不正确")
        for i, sentence in enumerate(value or []):
            if not isinstance(sentence, dict):
                raise ProviderError("unknown_timing_schema", "句级时间戳结构不正确")
            if sentence.get("sentence_end") is False:
                continue
            key = sentence.get("sentence_id", i)
            sentences[key] = sentence
    if not seen_output or not any(
        "text" in e.get("output", {})
        or "sentence" in e.get("output", {})
        or "sentences" in e.get("output", {})
        for e in events
    ):
        raise ProviderError("unknown_asr_schema", "未识别的语音模型返回结构")

    def timed(item, source):
        start, end = item.get("begin_time"), item.get("end_time")
        if (
            any(
                isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n)
                for n in [start, end]
            )
            or not 0 <= start < end <= encoded_duration_ms
        ):
            raise ProviderError("invalid_timestamps", "模型时间戳超出当前音频块，需核对单位与内容")
        value = item.get("text", "")
        if not isinstance(value, str):
            raise ProviderError("invalid_timestamps", "模型文本结构不正确")
        punctuation = item.get("punctuation", "") or ""
        if punctuation and not value.endswith(punctuation):
            value += punctuation
        return {"start_ms": round(start), "end_ms": round(end), "text": value, "timing_source": source}

    words, segments = [], []
    for sentence in sentences.values():
        native = sentence.get("words", [])
        if not isinstance(native, list):
            raise ProviderError("unknown_timing_schema", "词级时间戳结构不正确")
        words.extend(timed(w, "provider_word") for w in native)
        if (
            sentence.get("begin_time") is not None
            and sentence.get("end_time") is not None
            and sentence.get("text")
        ):
            segments.append(timed(sentence, "provider_segment"))
    words.sort(key=lambda w: (w["start_ms"], w["end_ms"]))
    segments.sort(key=lambda w: (w["start_ms"], w["end_ms"]))
    if not text:
        text = "".join(s["text"] for s in segments) or "".join(w["text"] for w in words)
    if words and plain("".join(w["text"] for w in words)) == plain(text):
        level, spans = "provider_word", words
    elif segments and plain("".join(s["text"] for s in segments)) == plain(text):
        level, spans = "provider_segment", segments
    elif text:
        # These boundaries describe the uploaded chunk, never fabricated words.
        level, spans = (
            "chunk",
            [{"start_ms": 0, "end_ms": duration_ms, "text": text, "timing_source": "chunk"}],
        )
    else:
        level, spans = "none", []
    bounded, adjustments = [], []
    for span in spans:
        if span["end_ms"] > duration_ms:
            adjustments.append(
                {
                    "original_start_ms": span["start_ms"],
                    "original_end_ms": span["end_ms"],
                    "end_ms": duration_ms,
                    "reason": "encoded_audio_padding",
                }
            )
        if span["start_ms"] < duration_ms:
            bounded.append({**span, "end_ms": min(span["end_ms"], duration_ms)})
    return {
        "text": text,
        "spans": bounded,
        "native_words": words,
        "timing_level": level,
        "time_unit": "ms",
        "boundary_adjustments": adjustments,
        "usage": response.get("usage", {}),
    }


class Transcriber:
    def __init__(self, client):
        self.client = client

    async def transcribe(self, data: bytes, format: str, request_key: str):
        if format not in {"wav", "mp3", "opus"} or len(data) > 8 * 1024**2 or not data:
            raise ProviderError("audio_limit", "音频格式或大小超过当前分块限制", uncertain=False)
        mime = {"wav": "audio/wav", "mp3": "audio/mpeg", "opus": "audio/ogg"}[format]
        uri = f"data:{mime};base64," + base64.b64encode(data).decode("ascii")
        return await self.client.request(
            "/api/v1/services/aigc/multimodal-generation/generation",
            {
                "model": self.client.cfg.asr_model,
                "input": {
                    "messages": [
                        {"role": "user", "content": [{"type": "input_audio", "input_audio": {"data": uri}}]}
                    ]
                },
                "parameters": {"format": format},
            },
            request_key=request_key,
        )
