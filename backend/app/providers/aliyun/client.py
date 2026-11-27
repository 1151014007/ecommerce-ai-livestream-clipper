import asyncio
import json
import re

import httpx


class ProviderError(Exception):
    def __init__(self, code, message, uncertain=True):
        self.code, self.uncertain = code, uncertain
        super().__init__(message)


class AliyunClient:
    def __init__(self, cfg, transport=None):
        self.cfg = cfg
        self.http = httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(240, connect=15),
            follow_redirects=False,
            trust_env=False,
            headers={"Authorization": "Bearer " + cfg.dashscope_api_key.get_secret_value()},
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self.http.aclose()

    async def request(self, path, body, *, chat=False, request_key=None):
        allowed = "/chat/completions" if chat else "/api/v1/services/aigc/multimodal-generation/generation"
        if path != allowed:
            raise ProviderError("invalid_route", "模型路由不在已配置的接口内", uncertain=False)
        base = self.cfg.dashscope_base_url if chat else self.cfg.dashscope_native_base_url
        headers = {"Idempotency-Key": request_key} if request_key else {}
        if not chat:
            headers["X-DashScope-SSE"] = "enable"
        try:
            # No paid POST retries, including connection errors. Every attempt is ledgered upstream.
            async with self.http.stream(
                "POST", base.rstrip("/") + path, json=body, headers=headers
            ) as response:
                if response.status_code >= 400:
                    messages = {401: "模型密钥无效", 403: "模型权限不足", 429: "模型服务限流或额度不足"}
                    raise ProviderError(
                        "provider_http_" + str(response.status_code),
                        messages.get(response.status_code, "模型服务拒绝或未完成请求"),
                        uncertain=response.status_code >= 500,
                    )
                if "text/event-stream" in response.headers.get("content-type", ""):
                    events, total = [], 0
                    async for line in response.aiter_lines():
                        total += len(line.encode())
                        if total > 2 * 1024**2 or len(events) > 4096:
                            raise ProviderError("response_limit", "模型响应超过限制")
                        if not line.startswith("data:"):
                            continue
                        value = line[5:].strip()
                        if value == "[DONE]":
                            break
                        data = json.loads(value)
                        self.valid(data)
                        events.append(data)
                    if not events:
                        raise ProviderError("empty_response", "模型没有返回可用结果")
                    pending = {}
                    for item in events:
                        sentence = item.get("output", {}).get("sentence")
                        if isinstance(sentence, dict) and not sentence.get("heartbeat"):
                            pending[sentence.get("sentence_id", 0)] = sentence.get("sentence_end")
                    if any(ended is False for ended in pending.values()):
                        raise ProviderError("incomplete_stream", "语音响应在句子完成前中断，需要核对结果")
                    return {"events": events, "usage": events[-1].get("usage", {})}
                chunks, total = [], 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > 2 * 1024**2:
                        raise ProviderError("response_limit", "模型响应超过限制")
                    chunks.append(chunk)
                data = json.loads(b"".join(chunks))
                self.valid(data)
                return data
        except (httpx.HTTPError, ValueError):
            raise ProviderError("provider_result_unknown", "模型请求中断或响应异常，结果需要核对") from None

    @staticmethod
    def valid(data):
        if not isinstance(data, dict) or data.get("code") not in (None, "Success", "200", 200):
            raise ProviderError("provider_response_error", "模型未返回正常的业务结果")

    async def get_task(self, task_id):
        if not re.fullmatch(r"[a-zA-Z0-9-]{8,100}", task_id):
            raise ProviderError("task_id_invalid", "无效的供应商任务引用", uncertain=False)
        for attempt in range(3):
            try:
                response = await self.http.get(
                    self.cfg.dashscope_native_base_url + "/api/v1/tasks/" + task_id
                )
                if response.status_code == 200:
                    data = response.json()
                    self.valid(data)
                    return data
                if response.status_code not in {429, 500, 502, 503, 504}:
                    break
            except (httpx.HTTPError, ValueError):
                pass
            if attempt < 2:
                await asyncio.sleep(0.2 * (attempt + 1))
        raise ProviderError("task_query_failed", "供应商任务查询暂时不可用")
