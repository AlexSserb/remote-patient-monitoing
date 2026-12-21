"""ASGI-конфигурация: маршрутизация между HTTP и WebSocket."""

from __future__ import annotations

import os

from channels.routing import ProtocolTypeRouter, URLRouter
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Django должен быть инициализирован до импорта consumers и routing
_django_app = get_asgi_application()

from apps.chats.middleware import JwtAuthMiddleware  # noqa: E402
from apps.chats.routing import websocket_urlpatterns as chat_ws_patterns  # noqa: E402
from apps.notifications.routing import websocket_urlpatterns as notification_ws_patterns  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": _django_app,
        "websocket": JwtAuthMiddleware(URLRouter(chat_ws_patterns + notification_ws_patterns)),
    }
)
