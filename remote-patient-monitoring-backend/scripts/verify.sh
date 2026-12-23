#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

uv run --frozen ruff check
uv run --frozen ty check
uv run --frozen pytest --cov=core --cov=apps.users.services --cov=apps.diagnoses.services \
    --cov=apps.notifications.services --cov=apps.chats.services --cov-report=term-missing --cov-fail-under=75 "$@"

health_url=http://127.0.0.1:8000/api/health/
if http_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
    --connect-timeout 2 --max-time 5 --noproxy '*' "$health_url"); then
    case "$http_status" in
        2??) printf 'HTTP health check passed (%s).\n' "$http_status" ;;
        *)
            printf 'HTTP health check failed (%s) at %s.\n' "$http_status" "$health_url" >&2
            exit 1
            ;;
    esac
else
    curl_status=$?
    if [ "$curl_status" -eq 7 ]; then
        printf 'HTTP health check skipped: no connection to %s.\n' "$health_url"
    else
        printf 'HTTP health check failed: curl exited with %s.\n' "$curl_status" >&2
        exit "$curl_status"
    fi
fi
