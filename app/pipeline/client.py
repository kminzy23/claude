"""OpenAI 클라이언트 — 키는 .env의 OPENAI_API_KEY에서만 읽음."""
from openai import OpenAI

from .. import config

_client: OpenAI | None = None


def get_client() -> OpenAI:
    global _client
    if _client is None:
        if not config.OPENAI_API_KEY:
            raise RuntimeError(".env에 OPENAI_API_KEY가 설정되지 않았습니다")
        _client = OpenAI(api_key=config.OPENAI_API_KEY)
    return _client
