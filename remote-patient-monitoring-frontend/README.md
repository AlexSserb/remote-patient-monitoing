# Дистанционный мониторинг пациентов - веб-интерфейс

Интерфейс на Next.js 16, React 19, TypeScript и Mantine. Общий стенд запускается из соседнего каталога `remote-patient-monitoring-backend` через Docker Compose.

Для локальной разработки нужны Node.js 22 и доступный backend:

```sh
npm ci
npm run dev
```

Интерфейс доступен на http://localhost:3000. Переменная `NEXT_PUBLIC_API_URL` задаёт адрес API и WebSocket для браузера. `BACKEND_URL` задаёт адрес API для серверных обработчиков Next.js. Примеры значений находятся в `.env.example`. Для Docker значение `NEXT_PUBLIC_API_URL` задаётся при сборке.

Команда `npm run generate-client` обновляет TypeScript-клиент по спецификации соседнего backend. Для другого расположения файла можно задать `OPENAPI_SPEC`. Команда `npm run build -- --webpack` проверяет типы и собирает приложение.
