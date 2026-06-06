#!/bin/bash
# MRT2 Coding BGM Studio — 품질 게이트 훅 (PostToolUse: Edit|Write)
# .py/.js 파일 수정 후 lint → build → test 순서로 실행한다.
# 하나라도 실패하면 exit 2 → stderr 내용이 Claude에 피드백되어 즉시 수정하게 된다.

set -u

PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
cd "$PROJECT_DIR" || exit 0

# stdin JSON에서 수정된 파일 경로 추출
input=$(cat)
file_path=$(printf '%s' "$input" | python3 -c "
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print(); raise SystemExit
print(d.get('tool_input', {}).get('file_path', '') or d.get('tool_response', {}).get('filePath', ''))
" 2>/dev/null) || file_path=""

# 파이썬/JS 파일 변경에만 반응한다 — 문서·설정 수정에 전체 게이트를 돌리면 노이즈만 생긴다
case "$file_path" in
  *.py|*.js) ;;
  *) exit 0 ;;
esac

# uv tool로 설치된 ruff(~/.local/bin)가 훅의 비로그인 셸에서도 잡히도록 PATH 보강
PATH="$HOME/.local/bin:$PATH"
failures=""

run_step() {
  local label="$1"; shift
  local out
  if ! out=$("$@" 2>&1); then
    failures="${failures}### ${label} 실패\n${out}\n\n"
  fi
}

# 1) Lint
if command -v ruff >/dev/null 2>&1; then
  run_step "LINT (ruff check)" ruff check app.py tests
fi
if command -v node >/dev/null 2>&1; then
  run_step "LINT (node --check static/app.js)" node --check static/app.js
fi

# 2) Build — 바이트컴파일로 문법 손상을 즉시 잡는다
run_step "BUILD (python3 -m py_compile app.py)" python3 -m py_compile app.py

# 3) Test — 표준 라이브러리 unittest, 외부 의존성 없음
run_step "TEST (python3 -m unittest discover -s tests)" python3 -m unittest discover -s tests

if [ -n "$failures" ]; then
  printf '품질 게이트 실패 — 수정한 코드가 아래 검사를 깨뜨렸습니다. 문제를 고친 뒤 계속하세요:\n\n%b' "$failures" >&2
  exit 2
fi

echo "quality-gate OK: lint · build · test 모두 통과 ($file_path)"
exit 0
