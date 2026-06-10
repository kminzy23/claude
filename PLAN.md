# 영상 자동 분석 파이프라인 — 구현 계획

> 입력: 영상 파일 1개 → 출력: 원본 SRT, 교정 SRT, 장면 메타데이터 JSON
> 제약: **타임코드 수정 절대 금지**, API 키는 `.env`로만 관리

---

## 1. 전체 아키텍처

```
[브라우저 (업로드 페이지)]
        │  ① 영상 업로드 (multipart)
        ▼
[FastAPI 서버] ──► 잡(Job) 생성, 백그라운드 파이프라인 실행
        │
        ▼  파이프라인 (순차 실행, 단계별 상태 갱신)
  ┌─────────────────────────────────────────────┐
  │ ① 오디오 추출 (ffmpeg)                       │
  │ ② Whisper 자막 생성 → original.srt          │
  │ ③ GPT 자막 교정 (텍스트만) → corrected.srt  │
  │ ④ 장면 감지 (PySceneDetect) → 장면 경계      │
  │ ⑤ 장면별 GPT 분석 (키프레임 + 해당 자막)     │
  │ ⑥ 메타데이터 통합 → metadata.json           │
  └─────────────────────────────────────────────┘
        │
        ▼  ② 진행 상태 폴링 / 완료 시 결과 다운로드
[결과: original.srt / corrected.srt / metadata.json]
```

- **백엔드**: Python 3.11+ / FastAPI — Whisper·PySceneDetect 생태계가 Python 중심이므로 단일 언어로 통일
- **프런트엔드**: 정적 HTML + vanilla JS 1페이지 (업로드 → 진행률 표시 → 결과 다운로드)
- **실행 모델**: 업로드 즉시 잡 ID 반환, 파이프라인은 백그라운드 태스크로 실행, 클라이언트는 상태 폴링

## 2. 기술 스택

| 영역 | 선택 | 비고 |
|---|---|---|
| 웹 서버 | FastAPI + Uvicorn | 업로드/상태/다운로드 API |
| 오디오 추출 | ffmpeg (subprocess) | 시스템에 ffmpeg 설치 필요 |
| 자막 생성 | OpenAI Whisper API (`whisper-1`, SRT 응답) | 로컬 whisper 대비 설치 부담 없음. 25MB 제한 → 오디오를 16kHz mono로 압축 |
| 자막 교정 / 장면 분석 | OpenAI GPT (`gpt-4o` 계열) | 키는 `.env`의 `OPENAI_API_KEY` |
| 장면 감지 | PySceneDetect (`ContentDetector`) | ffmpeg 백엔드 사용 |
| 키프레임 추출 | ffmpeg (장면 중간 지점 1프레임) | GPT Vision 입력용 |
| SRT 파싱 | `srt` 라이브러리 | 타임코드 보존 검증에 사용 |
| 환경 변수 | `python-dotenv` + `.env` | `.env.example` 제공, `.gitignore`에 `.env` 등록 |

## 3. 디렉터리 구조

```
project1/
├── .env.example          # OPENAI_API_KEY= (실제 키는 .env, git 제외)
├── .gitignore
├── requirements.txt
├── PLAN.md
├── app/
│   ├── main.py           # FastAPI 앱, 라우팅
│   ├── jobs.py           # 잡 상태 관리 (메모리 dict)
│   ├── pipeline/
│   │   ├── runner.py     # ①~⑥ 순차 실행 오케스트레이터
│   │   ├── step1_audio.py        # 오디오 추출
│   │   ├── step2_whisper.py      # Whisper 자막
│   │   ├── step3_correct.py      # GPT 자막 교정
│   │   ├── step4_scenes.py       # 장면 감지
│   │   ├── step5_analyze.py      # 장면별 GPT 분석
│   │   └── step6_merge.py        # 메타데이터 통합
│   └── static/
│       └── index.html    # 업로드 + 진행률 + 결과 페이지
└── data/
    └── {job_id}/
        ├── input.mp4
        ├── audio.mp3
        ├── original.srt
        ├── corrected.srt
        ├── frames/scene_001.jpg ...
        └── metadata.json
```

## 4. 단계별 상세 계획

### ① 오디오 추출
- `ffmpeg -i input.mp4 -vn -ac 1 -ar 16000 -b:a 64k audio.mp3`
- 16kHz mono 64kbps → Whisper API 25MB 제한 대응 (약 50분 분량까지 안전)
- 실패 처리: ffmpeg 종료 코드 확인, stderr를 잡 에러 메시지로 기록

### ② Whisper 자막 생성
- OpenAI Audio Transcriptions API, `response_format="srt"` 로 직접 SRT 수신
- 결과를 `original.srt`로 저장 — **이 파일이 타임코드의 유일한 원본(source of truth)**
- 언어는 자동 감지 (필요 시 `language` 파라미터 옵션화)

### ③ GPT 자막 교정 — 타임코드 보존이 핵심
- `original.srt`를 `srt` 라이브러리로 파싱 → `[{index, start, end, text}]`
- **GPT에는 텍스트만 전달** (번호 매긴 텍스트 목록, 20~30개 단위 배치). 타임코드는 아예 프롬프트에 넣지 않음
- 교정 범위: 오탈자, 띄어쓰기, 문장부호, 명백한 음성 인식 오류. 의역·요약 금지
- 응답은 JSON 배열(`[{id, text}]`)로 강제 (structured output)
- 재조립: 원본 엔트리의 `index/start/end`에 교정 텍스트만 끼워 넣어 `corrected.srt` 생성
- **검증 게이트**: ⓐ 엔트리 개수 동일 ⓑ 모든 start/end가 원본과 바이트 단위 일치 — 하나라도 어긋나면 해당 배치는 원본 텍스트로 폴백하고 경고 기록

### ④ 장면 감지
- PySceneDetect `ContentDetector(threshold=27)` 기본값, 임계값은 설정으로 노출
- 출력: `[{scene_no, start_sec, end_sec, start_tc, end_tc}]`
- 장면이 1개도 안 잡히면 전체를 단일 장면으로 처리 (파이프라인 중단 방지)

### ⑤ 장면별 GPT 분석
- 각 장면마다:
  - 키프레임 1장 추출 (장면 중간 지점, `ffmpeg -ss {mid} -frames:v 1`)
  - 해당 장면 시간 범위와 겹치는 교정 자막 텍스트 수집
  - GPT Vision 호출: 키프레임 이미지 + 자막 텍스트 → `{summary, location_hint, objects[], mood, keywords[]}` (structured output)
- 비용/속도 제어: 장면당 1회 호출, 동시 호출 수 제한(세마포어 3~5), 실패 장면은 `analysis: null` + 에러 기록 후 계속 진행

### ⑥ 메타데이터 통합
- 최종 `metadata.json` 스키마:

```json
{
  "video": { "filename": "...", "duration_sec": 0, "processed_at": "ISO8601" },
  "subtitles": { "original_srt": "original.srt", "corrected_srt": "corrected.srt", "entry_count": 0 },
  "scenes": [
    {
      "scene_no": 1,
      "start": "00:00:00.000", "end": "00:00:12.345",
      "start_sec": 0.0, "end_sec": 12.345,
      "keyframe": "frames/scene_001.jpg",
      "subtitle_text": "이 장면에 걸친 자막...",
      "analysis": { "summary": "...", "objects": [], "mood": "...", "keywords": [] }
    }
  ],
  "pipeline": { "steps": [ { "name": "audio", "status": "done", "elapsed_sec": 0 } ], "warnings": [] }
}
```

## 5. 웹 API 설계

| 메서드 | 경로 | 설명 |
|---|---|---|
| `GET /` | `index.html` | 업로드 페이지 |
| `POST /api/jobs` | 영상 업로드 → `{job_id}` 반환, 파이프라인 시작 |
| `GET /api/jobs/{id}` | 진행 상태: 현재 단계(1~6), 단계별 상태, 에러 |
| `GET /api/jobs/{id}/files/{name}` | `original.srt` / `corrected.srt` / `metadata.json` 다운로드 |

- 프런트는 2초 간격 폴링으로 6단계 진행률 표시, 완료 시 다운로드 링크 3개 노출

## 6. 구현 순서 (마일스톤)

1. **M1 — 골격**: 프로젝트 구조, `.env`/`.env.example`, requirements, FastAPI 서버 + 업로드/상태 API + 더미 파이프라인
2. **M2 — 단계 ①②**: ffmpeg 오디오 추출 + Whisper → `original.srt` (여기서 한 번 실제 영상으로 동작 확인)
3. **M3 — 단계 ③**: GPT 교정 + **타임코드 보존 검증 게이트** → `corrected.srt`
4. **M4 — 단계 ④⑤**: 장면 감지 + 키프레임 + 장면별 GPT 분석
5. **M5 — 단계 ⑥ + UI**: metadata.json 통합, 프런트 진행률/다운로드 마무리
6. **M6 — 마감**: 에러 처리 보강, 긴 영상(25MB 초과 오디오) 분할 처리, README

## 7. 리스크 및 대응

| 리스크 | 대응 |
|---|---|
| GPT가 자막 텍스트 외 형식을 깨뜨림 | structured output(JSON) 강제 + 검증 실패 시 원본 폴백 |
| 오디오 25MB 초과 (장시간 영상) | M6에서 오디오 시간 분할 후 타임스탬프 오프셋 보정 (분할 경계는 자막 타임코드에 영향 없음 — Whisper 결과 병합 시 오프셋만 가산) |
| 장면 수 과다 → 비용 폭증 | 장면 수 상한(예: 100) + 임계값 조정 안내 |
| Windows ffmpeg 미설치 | 기동 시 `ffmpeg -version` 체크, 없으면 설치 안내 메시지 |
| 업로드 파일 용량 | 업로드 상한(예: 2GB) 설정, 스트리밍 저장 |

## 8. 환경 변수 (`.env`)

```
OPENAI_API_KEY=sk-...
WHISPER_MODEL=whisper-1
GPT_MODEL=gpt-4o
SCENE_THRESHOLD=27
MAX_SCENES=100
```
