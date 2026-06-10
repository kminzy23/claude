import logging
import mimetypes
import re
import shutil
import threading
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from . import config, jobs
from .pipeline import runner

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(title="영상 자동 분석 파이프라인")

FFMPEG_OK = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None

# 다운로드 허용 파일 화이트리스트
DOWNLOADABLE = {
    "audio.mp3": "audio/mpeg",
    "original.srt": "application/x-subrip",
    "corrected.srt": "application/x-subrip",
    "metadata.json": "application/json",
}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(config.STATIC_DIR / "index.html")


# 장면 감지 임계값 허용 범위 (낮을수록 민감 → 더 많은 장면)
SCENE_THRESHOLD_MIN = 12.0
SCENE_THRESHOLD_MAX = 45.0


@app.get("/api/options")
def options() -> dict:
    """프런트가 모델 드롭다운을 구성하는 데 쓰는 선택지/기본값."""
    return {
        "transcribe": {"options": config.TRANSCRIBE_MODELS, "default": config.WHISPER_MODEL},
        "gpt": {"options": config.GPT_MODELS, "default": config.GPT_MODEL},
        "scene_threshold": {
            "min": SCENE_THRESHOLD_MIN, "max": SCENE_THRESHOLD_MAX,
            "default": config.SCENE_THRESHOLD,
        },
    }


@app.post("/api/jobs")
async def create_job(
    file: UploadFile = File(...),
    scene_threshold: float | None = Form(None),
    whisper_model: str | None = Form(None),
    gpt_model: str | None = Form(None),
) -> dict:
    if not FFMPEG_OK:
        raise HTTPException(500, "ffmpeg/ffprobe가 설치되어 있지 않습니다. https://ffmpeg.org 에서 설치 후 PATH에 등록하세요.")
    filename = file.filename or "video"
    ext = Path(filename).suffix.lower()
    if ext not in config.ALLOWED_VIDEO_EXTS:
        raise HTTPException(400, f"지원하지 않는 파일 형식입니다: {ext or '(확장자 없음)'}")

    if scene_threshold is None:
        scene_threshold = config.SCENE_THRESHOLD
    if not SCENE_THRESHOLD_MIN <= scene_threshold <= SCENE_THRESHOLD_MAX:
        raise HTTPException(
            400,
            f"장면 감지 임계값은 {SCENE_THRESHOLD_MIN}~{SCENE_THRESHOLD_MAX} 범위여야 합니다",
        )

    whisper_model = whisper_model or config.WHISPER_MODEL
    if whisper_model not in config.TRANSCRIBE_MODELS:
        raise HTTPException(400, f"지원하지 않는 전사 모델입니다: {whisper_model}")
    gpt_model = gpt_model or config.GPT_MODEL
    if gpt_model not in config.GPT_MODELS:
        raise HTTPException(400, f"지원하지 않는 GPT 모델입니다: {gpt_model}")

    job_id = jobs.create_job(filename)
    job_dir = config.DATA_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    input_path = job_dir / f"input{ext}"
    with open(input_path, "wb") as out:
        shutil.copyfileobj(file.file, out, 1024 * 1024)

    threading.Thread(
        target=runner.run_pipeline,
        args=(job_id, job_dir, input_path, filename),
        kwargs={
            "scene_threshold": scene_threshold,
            "whisper_model": whisper_model,
            "gpt_model": gpt_model,
        },
        daemon=True,
    ).start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict:
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "존재하지 않는 잡입니다")
    job_dir = config.DATA_DIR / job_id
    job["files"] = [name for name in DOWNLOADABLE if (job_dir / name).exists()]
    job["enabled_steps"] = runner.ENABLED_STEPS
    return job


@app.get("/api/jobs/{job_id}/files/{name}")
def download(job_id: str, name: str) -> FileResponse:
    if name not in DOWNLOADABLE:
        raise HTTPException(404, "다운로드할 수 없는 파일입니다")
    path = config.DATA_DIR / job_id / name
    if not path.exists():
        raise HTTPException(404, "파일이 아직 생성되지 않았습니다")
    return FileResponse(path, media_type=DOWNLOADABLE[name], filename=name)


# scene_001.jpg 형식만 허용 — 경로 탐색(../) 차단
FRAME_NAME = re.compile(r"^scene_\d{3}\.jpg$")


@app.get("/api/jobs/{job_id}/frames/{name}")
def keyframe(job_id: str, name: str) -> FileResponse:
    if not FRAME_NAME.match(name):
        raise HTTPException(404, "잘못된 키프레임 이름입니다")
    path = config.DATA_DIR / job_id / "frames" / name
    if not path.exists():
        raise HTTPException(404, "키프레임이 존재하지 않습니다")
    return FileResponse(path, media_type="image/jpeg")


@app.get("/api/jobs/{job_id}/video")
def video(job_id: str) -> FileResponse:
    """원본 영상 스트리밍 — FileResponse가 HTTP Range를 지원하므로 임의 지점 seek 가능."""
    job_dir = config.DATA_DIR / job_id
    matches = sorted(job_dir.glob("input.*")) if job_dir.is_dir() else []
    if not matches:
        raise HTTPException(404, "원본 영상을 찾을 수 없습니다")
    path = matches[0]
    media_type, _ = mimetypes.guess_type(path.name)
    return FileResponse(path, media_type=media_type or "application/octet-stream")
