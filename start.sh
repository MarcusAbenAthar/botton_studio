#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
BACKEND_URL="http://127.0.0.1:8000"
FRONTEND_URL="http://localhost:3000"
BACKEND_PID=""
FRONTEND_PID=""

fail() {
  printf 'Erro: %s\n' "$1" >&2
  exit 1
}

command -v npm >/dev/null 2>&1 || fail "Node.js e npm não foram encontrados no PATH."
[[ -d "$FRONTEND_DIR/node_modules" ]] || fail "Dependências do frontend ausentes. Execute: cd frontend && npm install"

if [[ -x "$BACKEND_DIR/.venv/Scripts/python.exe" ]]; then
  BACKEND_PYTHON="$BACKEND_DIR/.venv/Scripts/python.exe"
elif [[ -x "$BACKEND_DIR/.venv/bin/python" ]]; then
  BACKEND_PYTHON="$BACKEND_DIR/.venv/bin/python"
else
  fail "Ambiente virtual do backend não encontrado. Crie-o em backend/.venv e instale backend/requirements.txt."
fi

shutdown() {
  local exit_code=$?
  trap - EXIT INT TERM
  [[ -n "$FRONTEND_PID" ]] && kill "$FRONTEND_PID" 2>/dev/null || true
  [[ -n "$BACKEND_PID" ]] && kill "$BACKEND_PID" 2>/dev/null || true
  [[ -n "$FRONTEND_PID" ]] && wait "$FRONTEND_PID" 2>/dev/null || true
  [[ -n "$BACKEND_PID" ]] && wait "$BACKEND_PID" 2>/dev/null || true
  exit "$exit_code"
}

open_browser() {
  case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*)
      cmd.exe /c start "" "$FRONTEND_URL" >/dev/null 2>&1 || true
      ;;
    Darwin*)
      open "$FRONTEND_URL" >/dev/null 2>&1 || true
      ;;
    *)
      if command -v xdg-open >/dev/null 2>&1; then
        xdg-open "$FRONTEND_URL" >/dev/null 2>&1 || true
      fi
      ;;
  esac
}

trap shutdown EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

printf 'Iniciando API: %s\n' "$BACKEND_URL"
(
  cd "$BACKEND_DIR"
  exec "$BACKEND_PYTHON" -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
) &
BACKEND_PID=$!

printf 'Iniciando frontend: %s\n' "$FRONTEND_URL"
(
  cd "$FRONTEND_DIR"
  exec npm run dev
) &
FRONTEND_PID=$!

if command -v curl >/dev/null 2>&1; then
  SERVICES_READY=0
  for _ in {1..60}; do
    if ! kill -0 "$BACKEND_PID" 2>/dev/null || ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
      fail "Um dos servidores foi encerrado durante a inicialização. Confira a mensagem acima."
    fi
    if curl -fsS "$BACKEND_URL/api/health" >/dev/null 2>&1 && curl -fsS "$FRONTEND_URL" >/dev/null 2>&1; then
      SERVICES_READY=1
      break
    fi
    sleep 0.5
  done
  [[ "$SERVICES_READY" -eq 1 ]] || fail "Tempo esgotado aguardando o frontend e a API. Confira os erros acima."
fi

printf '\nButton Studio está disponível em %s\n' "$FRONTEND_URL"
printf 'API: %s/api/health\n' "$BACKEND_URL"
printf 'Pressione Ctrl+C para encerrar os dois servidores.\n\n'
open_browser

wait -n "$BACKEND_PID" "$FRONTEND_PID"
