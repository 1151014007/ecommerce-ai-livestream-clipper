from typing import Protocol


class TranscriberProtocol(Protocol):
    async def transcribe(self, data: bytes, format: str, request_key: str) -> dict: ...


class TextAnalyzerProtocol(Protocol):
    async def analyze(self, messages: list, request_key: str) -> dict: ...


def capability_record(cfg):
    return {
        "profile": cfg.aliyun_api_profile,
        "asr_model": cfg.asr_model,
        "text_model": cfg.answer_model,
        "timestamp_capability": "not_verified",
        "audio_chunk_limit_bytes": 8 * 1024**2,
        "sse_aggregation": True,
        "paid_post_retries": 0,
        "task_get_max_attempts": 3,
    }
