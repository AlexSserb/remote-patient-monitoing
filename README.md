# Remote Patient Monitoring

Курсовой проект по дистанционному мониторингу пациентов с эндокринными заболеваниями. Пациент и опекун записывают измерения в электронный дневник. Врач просматривает историю и графики измерений, ведёт диагнозы и настраивает напоминания.

## Возможности

- Вход по паролю и одноразовому коду из письма. Права доступа зависят от роли пользователя.
- Дневник измерений, графики и экспорт измерения глюкозы в формате FHIR R5.
- Чаты и уведомления в реальном времени через WebSocket.
- Напоминания внутри приложения, по email, через Web Push и VK. Стратегия Discounted UCB использует отклики пациента, чтобы подбирать время отправки.

## Быстрый запуск

Понадобятся Docker и Docker Compose. Выполните из корня репозитория при первом запуске:

```sh
cd remote-patient-monitoring-backend
cp .env.example .env
docker compose up --build
```

| Сервис | Адрес |
| --- | --- |
| Веб-интерфейс | [localhost:3000](http://localhost:3000) |
| Swagger UI | [localhost:8000/api/docs/](http://localhost:8000/api/docs/) |
| ReDoc | [localhost:8000/api/redoc/](http://localhost:8000/api/redoc/) |
| HTTP-проверка backend | [localhost:8000/api/health/](http://localhost:8000/api/health/) |

При `LOAD_DEMO_DATA=True` стенд загружает демонстрационные данные в пустую базу. Для входа подойдут `patient5@example.test`, `caregiver3@example.test` и `doctor1@example.test`. Пароль для всех трёх учётных записей - `12345678`. Одноразовый код можно найти в выводе `docker compose logs web` из каталога backend.

## Проверка backend

Понадобятся uv, Python 3.14 и curl. Если полный стенд уже запущен, PostgreSQL доступен через него. Из корня репозитория выполните:

```sh
cd remote-patient-monitoring-backend
docker compose up -d db
PG_PORT=6432 sh scripts/verify.sh
```

Скрипт запускает Ruff, ty и pytest с порогом покрытия 75%. Если backend принимает подключения на порту 8000, скрипт также проверяет `GET /api/health/`.

## Структура и документация

| Раздел | Содержание |
| --- | --- |
| [Backend](remote-patient-monitoring-backend/README.md) | REST API и WebSocket на Django, Django REST Framework и Channels. Данные хранятся в PostgreSQL, фоновые задачи выполняет Celery с Redis. |
| [Frontend](remote-patient-monitoring-frontend/README.md) | Веб-интерфейс на Next.js, React, TypeScript и Mantine. |
| [Спецификация OpenAPI](remote-patient-monitoring-backend/docs/api_spec.yaml) | Контракт REST API и описание событий WebSocket в разделе `x-websockets`. |
| [Диаграммы PlantUML](remote-patient-monitoring-backend/docs/diagrams/) | Диаграммы проектирования системы. |
