import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = Path(__file__).resolve().parent / "static"

load_dotenv(BASE_DIR / ".env")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "whisper-1")
GPT_MODEL = os.getenv("GPT_MODEL", "gpt-4o")

# 선택 가능한 모델 (잡 단위로 덮어쓸 수 있음)
# 전사: 타임스탬프(SRT) 를 주는 모델만 — gpt-4o-transcribe 계열은 타임코드 미지원이라 제외
TRANSCRIBE_MODELS = ["whisper-1"]
# GPT: 자막 교정 + 장면 비전 분석에 모두 쓰이므로 비전 지원 모델만
GPT_MODELS = ["gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini"]
SCENE_THRESHOLD = float(os.getenv("SCENE_THRESHOLD", "27"))
MAX_SCENES = int(os.getenv("MAX_SCENES", "100"))
ANALYZE_CONCURRENCY = int(os.getenv("ANALYZE_CONCURRENCY", "4"))
CORRECT_BATCH_SIZE = int(os.getenv("CORRECT_BATCH_SIZE", "25"))

# 무음 감지: noise=기준 음량(이보다 작으면 무음), d=최소 지속 시간(초)
SILENCE_NOISE_DB = os.getenv("SILENCE_NOISE_DB", "-30dB")
SILENCE_MIN_DUR = float(os.getenv("SILENCE_MIN_DUR", "0.7"))

ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".wmv"}
