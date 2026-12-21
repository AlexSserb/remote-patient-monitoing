#!/bin/sh
set -e

python manage.py migrate --noinput
python manage.py collectstatic --noinput

# Загружаем фикстуры только при первом запуске (пустая таблица пользователей)
if [ "${LOAD_DEMO_DATA:-False}" != "True" ]; then
    echo "Demo data disabled."
elif python manage.py shell -c \
    "from django.contrib.auth import get_user_model; \
     import sys; sys.exit(0 if get_user_model().objects.exists() else 1)" 2>/dev/null; then
    echo "Database already populated, skipping fixtures."
else
    echo "Loading fixtures..."
    python manage.py loaddata fixtures/seed_data.json
fi
