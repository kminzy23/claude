"""⑤ 장면별 GPT 분석 — 장면 중간 키프레임 + 해당 구간 자막 텍스트를 GPT Vision으로 분석."""
import base64
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

from .. import config, jobs
from .client import get_client

ANALYSIS_PROMPT = (
    "당신은 사용자 소유 영상 아카이브의 검색용 카탈로그 메타데이터를 작성하는 도우미입니다. "
    "영상 한 장면의 키프레임 이미지와 해당 구간의 자막이 주어집니다. "
    "화면에 보이는 내용과 자막을 객관적으로 묘사하는 메타데이터를 작성하세요. "
    "특정 인물의 신원이나 정확한 위치는 추정하지 마세요. 반드시 JSON 객체로만 응답하세요:\n"
    '{"summary": "장면 내용 1~2문장 요약(한국어)", '
    '"location_hint": "장소 유형(예: 실내 스튜디오, 야외 거리, 그래픽 화면; 불명확하면 \\"불명\\")", '
    '"objects": ["화면에 보이는 주요 사물"], "mood": "분위기 한 단어", "keywords": ["검색용 키워드 3~6개"]}'
)


def _extract_keyframe(input_path, frames_dir, scene: dict):
    mid = (scene["start_sec"] + scene["end_sec"]) / 2
    frame_path = frames_dir / f"scene_{scene['scene_no']:03d}.jpg"
    proc = subprocess.run(
        ["ffmpeg", "-y", "-ss", f"{mid:.3f}", "-i", str(input_path),
         "-frames:v", "1", "-q:v", "3", str(frame_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if proc.returncode != 0 or not frame_path.exists() or frame_path.stat().st_size == 0:
        raise RuntimeError(f"키프레임 추출 실패 (장면 {scene['scene_no']})")
    return frame_path


def _subtitle_text_for(scene: dict, corrected: list) -> str:
    lines = [
        e.content
        for e in corrected
        if e.start.total_seconds() < scene["end_sec"] and e.end.total_seconds() > scene["start_sec"]
    ]
    return "\n".join(lines)


def _call_vision(scene: dict, subtitle_text: str, image_b64: str, model: str, retries: int = 2) -> dict:
    client = get_client()
    last_refusal = None
    for _ in range(retries):
        resp = client.chat.completions.create(
            model=model,
            temperature=0.3,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": ANALYSIS_PROMPT},
                {"role": "user", "content": [
                    {"type": "text", "text":
                        f"장면 {scene['scene_no']} ({scene['start']} ~ {scene['end']})\n"
                        f"자막:\n{subtitle_text or '(자막 없음)'}"},
                    {"type": "image_url",
                     "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                ]},
            ],
        )
        message = resp.choices[0].message
        if message.content:
            return json.loads(message.content)
        last_refusal = getattr(message, "refusal", None)
    raise RuntimeError(f"모델이 분석을 거부했습니다: {last_refusal or '빈 응답'}")


def _analyze_one(input_path, frames_dir, scene: dict, corrected: list, job_id: str, model: str) -> None:
    try:
        frame_path = _extract_keyframe(input_path, frames_dir, scene)
        scene["keyframe"] = f"frames/{frame_path.name}"
        subtitle_text = _subtitle_text_for(scene, corrected)
        scene["subtitle_text"] = subtitle_text

        image_b64 = base64.b64encode(frame_path.read_bytes()).decode()
        scene["analysis"] = _call_vision(scene, subtitle_text, image_b64, model)
    except Exception as e:  # noqa: BLE001 - 장면 하나의 실패가 전체를 막지 않도록
        scene.setdefault("keyframe", None)
        scene.setdefault("subtitle_text", "")
        scene["analysis"] = None
        jobs.add_warning(job_id, f"장면 {scene['scene_no']} 분석 실패: {e}")


def run(ctx: dict) -> None:
    frames_dir = ctx["job_dir"] / "frames"
    frames_dir.mkdir(exist_ok=True)

    scenes = ctx["scenes"]
    corrected = ctx["corrected"]
    model = ctx.get("gpt_model") or config.GPT_MODEL
    with ThreadPoolExecutor(max_workers=config.ANALYZE_CONCURRENCY) as pool:
        futures = [
            pool.submit(_analyze_one, ctx["input_path"], frames_dir, scene, corrected,
                        ctx["job_id"], model)
            for scene in scenes
        ]
        for f in futures:
            f.result()
