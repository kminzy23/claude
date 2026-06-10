"""③ GPT 자막 교정 — 타임코드는 GPT에 전달하지 않고, 텍스트만 교정해 원본 타임코드에 재조립한다."""
import json

import srt as srt_lib

from .. import config, jobs
from .client import get_client

SYSTEM_PROMPT = (
    "당신은 방송 자막 교정 전문가입니다. 음성 인식(STT)으로 생성된 자막 텍스트를 교정하세요.\n"
    "교정 범위: 오탈자, 띄어쓰기, 문장부호, 명백한 음성 인식 오류.\n"
    "금지: 의역, 요약, 문장 합치기/나누기, 항목 추가/삭제. 의미는 그대로 유지하세요.\n"
    '반드시 JSON 객체 {"items": [{"id": <원본 id 그대로>, "text": "<교정된 텍스트>"}, ...]} 형식으로,\n'
    "입력과 동일한 개수·동일한 id로 응답하세요."
)


def _correct_batch(batch: list, model: str) -> dict[int, str]:
    payload = [{"id": e.index, "text": e.content} for e in batch]
    client = get_client()
    resp = client.chat.completions.create(
        model=model,
        temperature=0.2,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps({"items": payload}, ensure_ascii=False)},
        ],
    )
    data = json.loads(resp.choices[0].message.content)
    items = {int(it["id"]): str(it["text"]) for it in data["items"]}
    if set(items) != {e.index for e in batch}:
        raise ValueError("응답 id 집합이 원본과 일치하지 않음")
    return items


def run(ctx: dict) -> None:
    entries = ctx["entries"]
    job_id = ctx["job_id"]
    batch_size = config.CORRECT_BATCH_SIZE
    model = ctx.get("gpt_model") or config.GPT_MODEL
    ctx["gpt_model"] = model

    corrected_texts: dict[int, str] = {}
    for i in range(0, len(entries), batch_size):
        batch = entries[i : i + batch_size]
        try:
            corrected_texts.update(_correct_batch(batch, model))
        except Exception as e:  # noqa: BLE001 - 배치 실패는 원본 폴백으로 계속 진행
            jobs.add_warning(job_id, f"자막 교정 배치 {i // batch_size + 1} 실패, 원본 텍스트 유지: {e}")
            corrected_texts.update({e2.index: e2.content for e2 in batch})

    # 원본 엔트리의 index/start/end는 그대로, 텍스트만 교체
    corrected = [
        srt_lib.Subtitle(index=e.index, start=e.start, end=e.end,
                         content=corrected_texts[e.index].strip() or e.content)
        for e in entries
    ]

    corrected_path = ctx["job_dir"] / "corrected.srt"
    corrected_path.write_text(srt_lib.compose(corrected, reindex=False), encoding="utf-8")

    _verify_timecodes(ctx["original_path"], corrected_path)

    ctx["corrected_path"] = corrected_path
    ctx["corrected"] = corrected


def _verify_timecodes(original_path, corrected_path) -> None:
    """검증 게이트: 두 SRT를 다시 파싱해 엔트리 수와 모든 타임코드가 동일한지 확인."""
    orig = list(srt_lib.parse(original_path.read_text(encoding="utf-8")))
    corr = list(srt_lib.parse(corrected_path.read_text(encoding="utf-8")))
    if len(orig) != len(corr):
        raise RuntimeError(f"타임코드 검증 실패: 엔트리 수 불일치 ({len(orig)} != {len(corr)})")
    for o, c in zip(orig, corr):
        if o.start != c.start or o.end != c.end:
            raise RuntimeError(f"타임코드 검증 실패: 엔트리 {o.index}의 타임코드가 변경됨")
