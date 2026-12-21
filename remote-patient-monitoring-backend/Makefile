.PHONY: load-fixtures reset-db

# Загружает демоданные в учебную базу и заменяет записи с совпадающими PK.
load-fixtures:
	uv run python manage.py loaddata fixtures/seed_data.json

# Очищает данные учебной базы и загружает демонстрационную фикстуру.
reset-db:
	uv run python manage.py flush --no-input
	uv run python manage.py migrate
	$(MAKE) load-fixtures
