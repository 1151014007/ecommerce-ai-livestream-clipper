import json

from app.providers.aliyun.client import ProviderError


class TextAnalyzer:
    def __init__(self, client):
        self.client = client

    async def analyze(self, messages, request_key):
        return await self.client.request(
            "/chat/completions",
            {
                "model": self.client.cfg.answer_model,
                "messages": messages,
                "max_tokens": 4000,
                "enable_thinking": False,
                "stream": False,
                "response_format": {"type": "json_object"},
            },
            chat=True,
            request_key=request_key,
        )

    @staticmethod
    def document(response):
        try:
            value = json.loads(response["choices"][0]["message"]["content"])
            if not isinstance(value, dict):
                raise ValueError()
            return value
        except (ValueError, KeyError, TypeError, IndexError):
            raise ProviderError("invalid_text_document", "模型没有返回要求的结构化内容") from None
