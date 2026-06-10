# 영상 자동 분석 파이프라인

영상 파일 1개를 업로드하면 **7단계 파이프라인**이 자동으로 실행되어, 자막(원본·교정)·장면별 분석·무음 구간을 추출하고 웹에서 바로 확인·재생할 수 있는 애플리케이션입니다.

![분석 결과 화면](docs/screenshot-result.png?v=2)

## 파이프라인 (7단계)

| 단계 | 내용 |
|---|---|
| ① 오디오 추출 | ffmpeg로 16kHz mono mp3 추출 |
| ② 무음 구간 감지 | ffmpeg `silencedetect`로 무음 구간(시작·끝·길이) 추출 |
| ③ Whisper 자막 생성 | OpenAI Whisper로 SRT 생성 — **타임코드의 유일한 원본** |
| ④ GPT 자막 교정 | 텍스트만 교정 후 원본 타임코드에 재조립 (타임코드 불변) |
| ⑤ 장면 감지 | PySceneDetect `ContentDetector` (민감도 조절 가능) |
| ⑥ 장면별 GPT 분석 | 키프레임 + 자막을 GPT Vision으로 분석 (요약·장소·분위기·키워드) |
| ⑦ 메타데이터 통합 | 전체 결과를 `metadata.json`으로 통합 |

## 웹 기능

- **업로드 옵션**: 전사 모델·GPT 모델 선택, 장면 감지 민감도 슬라이더
- **실시간 진행률**: 7단계 상태를 2초 간격으로 폴링 표시
- **자막 뷰어**: 원본/교정 자막을 탭으로 비교 (타임코드 잠금 표시)
- **무음 구간**: 감지된 무음 구간 목록과 총 길이 표시
- **장면 갤러리**: 키프레임 썸네일 + GPT 분석 결과 카드
- **영상 재생**: 썸네일을 클릭하면 해당 장면 시작 지점부터 영상 재생
- **다운로드**: `original.srt` · `corrected.srt` · `metadata.json` · `audio.mp3`

![업로드 / 설정 화면](docs/screenshot-home.png?v=2)

## 실행 방법

```powershell
# 1. 의존성 설치 (최초 1회)
python -m pip install -r requirements.txt

# 2. .env에 OpenAI API 키 입력 (②~⑦단계에 필요)
#    OPENAI_API_KEY=sk-...

# 3. 서버 실행
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

브라우저에서 http://127.0.0.1:8000 접속 → 옵션 설정 → 영상 업로드 → 진행률·결과 확인.

- **사전 요구사항**: Python 3.11+, ffmpeg/ffprobe (PATH 등록)
- **테스트 샘플**: `samples/sample_speech.mp4` (한국어 음성), `samples/silence_test.mp4` (무음 구간 포함)

## 선택 가능한 모델

| 종류 | 옵션 | 기본값 | 비고 |
|---|---|---|---|
| 전사(Whisper) | `whisper-1` | `whisper-1` | 타임코드(SRT)를 제공하는 모델만 — `gpt-4o-transcribe` 계열은 타임스탬프 미지원으로 제외 |
| GPT | `gpt-4o`, `gpt-4o-mini`, `gpt-4.1`, `gpt-4.1-mini` | `gpt-4o` | 자막 교정 + 장면 비전 분석에 사용 (비전 지원 모델) |

## 산출물 (잡별 `data/{job_id}/`)

| 파일 | 설명 |
|---|---|
| `audio.mp3` | 추출된 오디오 (16kHz mono) |
| `original.srt` | Whisper 원본 자막 — 타임코드의 유일한 원본 |
| `corrected.srt` | GPT 교정 자막 — **타임코드는 원본과 완전히 동일** |
| `metadata.json` | 영상 정보 · 사용 모델 · 무음 구간 · 장면별 분석 · 파이프라인 기록 |
| `frames/scene_NNN.jpg` | 장면별 키프레임 |
| `input.*` | 원본 업로드 영상 (장면 재생용) |

## 주요 API

| 메서드 · 경로 | 설명 |
|---|---|
| `GET /api/options` | 모델·민감도 선택지/기본값 |
| `POST /api/jobs` | 영상 업로드 → 분석 시작 (`scene_threshold`, `whisper_model`, `gpt_model` 선택) |
| `GET /api/jobs/{id}` | 진행 상태 |
| `GET /api/jobs/{id}/files/{name}` | 산출물 다운로드 |
| `GET /api/jobs/{id}/frames/{name}` | 키프레임 이미지 |
| `GET /api/jobs/{id}/video` | 원본 영상 스트리밍 (HTTP Range 지원 → 장면 seek) |

## 제약 / 설계 원칙

- **타임코드 수정 금지**: GPT에는 자막 텍스트만 전달하고, 교정 후 원본 타임코드에 재조립. 검증 게이트가 모든 타임코드의 일치를 확인하며, 불일치 시 파이프라인이 실패 처리됩니다.
- **API 키는 `.env`로만 관리** (`.gitignore`에 등록, 커밋 금지).
- **단계별 개발 게이트**: 활성 단계 수는 `app/pipeline/runner.py`의 `ENABLED_STEPS`로 제어합니다 (현재 7, 전체 활성).
- 설정값(`SCENE_THRESHOLD`, `MAX_SCENES`, `SILENCE_NOISE_DB` 등)은 `.env.example` 참고.

전체 설계는 `PLAN.md` 참고.
