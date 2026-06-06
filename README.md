# 0606 MRT2 Coding BGM Studio

프롬프트를 입력하면 Google Magenta RealTime 2의 `mrt2_small` 모델로 **코딩 BGM 루프**를 생성하고, 브라우저에서 바로 재생/저장하는 로컬 웹앱입니다.

- 원본 프로젝트: https://github.com/magenta/magenta-realtime
- 모델: https://huggingface.co/google/magenta-realtime-2
- 기본 모델: `mrt2_small` 
- 길이: 10/20/30/60초 선택 (기본 10초, API로는 5–120초)

## 기능

- 프롬프트 입력 UI
- 샘플 프롬프트 3개
- 생성 길이 선택 (10/20/30/60초, 요청별 `duration` 지정 가능)
- `mrt mlx generate --model mrt2_small --duration <초>` 안전 래핑
- 생성된 오디오 자동 탐색 후 `generated/`로 복사
- 브라우저 재생, loop 재생, 다운로드
- `/api/status`로 `mrt` CLI 연결 상태 확인

## 요구사항

- Apple Silicon Mac 권장
- Python 3.11+
- `uv`
- Magenta RT CLI (`mrt`)

> `mrt2_small`은 README 기준 Apple Silicon Mac에서 실시간 실행 가능한 230M 모델입니다. 첫 실행은 모델/리소스 로딩 때문에 오래 걸릴 수 있습니다.

## 설치

```bash
# Python 3.12 가상환경 생성
uv venv --python 3.12
source .venv/bin/activate

# 앱 자체는 표준 라이브러리만 쓰지만, MRT2 CLI를 위해 magenta-rt 설치
uv pip install "magenta-rt[mlx]"
```

## 모델/리소스 준비

Magenta RT 공식 CLI로 리소스와 모델을 내려받습니다.

```bash
mrt models init
mrt models download mrt2_small
```

> 모델 이름은 positional 인자입니다 (`magenta-rt` 2.0.2 기준 — `--model` 옵션 아님).
> 이름을 생략하면 설치 가능한 모델 목록을 보여주는 인터랙티브 피커가 뜹니다.

모델과 출력물은 기본적으로 아래 위치에 저장됩니다.

```text
~/Documents/Magenta/magenta-rt-v2/
```

다른 위치를 쓰고 싶으면 앱 실행 전에 `MAGENTA_HOME`을 지정하세요.

```bash
export MAGENTA_HOME="$PWD/.magenta"
```

## 실행

```bash
python app.py
```

브라우저에서 엽니다.

```text
http://127.0.0.1:8765
```

## 사용 예시 프롬프트

```text
lofi coding beat with soft piano and warm vinyl texture
ambient synth pads for deep focus programming, gentle pulse
minimal upbeat electronic loop for morning coding sprint
```

## 환경변수

- `MRT2_HOST`: 기본 `127.0.0.1`
- `MRT2_PORT`: 기본 `8765`
- `MRT2_MODEL`: 기본 `mrt2_small`
- `MRT2_DURATION`: 기본 생성 길이(초), 기본 `10.0` — 요청의 `duration`이 우선
- `MRT2_MAX_DURATION`: 요청당 허용 최대 길이(초), 기본 `120` (최소는 5초 고정)
- `MRT2_TIMEOUT`: 기본 `900`
- `MRT2_MRT_BIN`: `mrt` 실행 파일 경로를 직접 지정
- `MAGENTA_HOME`: Magenta 모델/출력 루트

예:

```bash
MRT2_DURATION=20 MRT2_PORT=9000 python app.py
```

## API

### 상태 확인

```bash
curl http://127.0.0.1:8765/api/status
```

### 생성

```bash
curl -X POST http://127.0.0.1:8765/api/generate \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"lofi coding beat with soft piano", "duration": 30}'
```

`duration`(초)은 선택 항목입니다. 생략하면 `MRT2_DURATION`(기본 10초)을 쓰고,
숫자가 아니거나 5–`MRT2_MAX_DURATION` 범위를 벗어나면 400으로 거절합니다.
응답의 `audioUrl`을 브라우저나 `curl -O`로 받을 수 있습니다.

| 코드 | 의미 |
|------|------|
| 200 | 생성 성공 |
| 400 | 잘못된 JSON / 프롬프트 (비문자열, `-` 시작, 개행, 비허용 문자, 241자 이상) / duration 범위·타입 오류 |
| 409 | 다른 생성이 진행 중 (생성은 한 번에 하나만) |
| 413 | 요청 본문이 64KB 초과 |
| 503 | `mrt` CLI를 찾지 못함 |
| 504 | 생성 타임아웃 |

## 주의

- 이 앱은 로컬 개발용입니다. 외부 네트워크에 공개하지 마세요.
- 프롬프트는 shell 문자열로 붙이지 않고 args 배열로 전달합니다.
- 정적 파일은 `/static/`과 `/generated/` 경로만 서빙합니다. 소스 코드와 `.git` 등 프로젝트 루트의 다른 파일은 404로 차단됩니다.
- 생성은 한 번에 하나만 실행됩니다. 진행 중에 새 요청을 보내면 409를 받습니다.
- 생성된 오디오는 Git에 커밋되지 않도록 `.gitignore`에 제외했습니다.
- 모델 weights는 CC-BY 4.0, Magenta 코드베이스는 Apache 2.0입니다. 생성물 사용 시 저작권/라이선스 책임은 사용자에게 있습니다.
