"""② Whisper 자막 생성 — original.srt가 타임코드의 유일한 원본(source of truth)."""
import srt as srt_lib

from .. import config
from .client import get_client

WHISPER_SIZE_LIMIT = 25 * 1024 * 1024


def run(ctx: dict) -> None:
    audio_path = ctx["audio_path"]
    if audio_path.stat().st_size > WHISPER_SIZE_LIMIT:
        raise RuntimeError(
            "오디오가 Whisper API 제한(25MB)을 초과합니다. "
            "약 50분 이상의 영상은 현재 버전에서 지원하지 않습니다."
        )

    client = get_client()
    model = ctx.get("whisper_model") or config.WHISPER_MODEL
    ctx["whisper_model"] = model
    with open(audio_path, "rb") as f:
        srt_text = client.audio.transcriptions.create(
            model=model,
            file=f,
            response_format="srt",
        )
    if not isinstance(srt_text, str):
        srt_text = str(srt_text)

    entries = list(srt_lib.parse(srt_text))
    if not entries:
        raise RuntimeError("Whisper가 자막을 생성하지 못했습니다 (무음 영상일 수 있음)")

    original_path = ctx["job_dir"] / "original.srt"
    original_path.write_text(srt_lib.compose(entries, reindex=False), encoding="utf-8")

    ctx["original_path"] = original_path
    ctx["entries"] = entries
