#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
uv run --frozen pytest --cov=core --cov=apps.users.services --cov=apps.diagnoses.services \
    --cov=apps.notifications.services --cov=apps.chats.services --cov-report=term-missing --cov-fail-under=75 "$@"
