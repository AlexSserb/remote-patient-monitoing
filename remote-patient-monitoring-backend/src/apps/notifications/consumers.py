"""WebSocket-консьюмер для in-app уведомлений пользователя."""

from __future__ import annotations

import json
import logging

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.contrib.auth.models import AnonymousUser

from apps.notifications.repositories import NotificationRecordRepository

logger = logging.getLogger(__name__)


def _notification_group_name(user_id: int) -> str:
    """Возвращает имя группы channel layer для личных уведомлений пользователя."""
    return f"user_{user_id}"


@database_sync_to_async
def _get_unread_count(user_id: int) -> int:
    """Возвращает количество непрочитанных in-app уведомлений пользователя."""
    return NotificationRecordRepository().get_in_app_unread_count(user_id)


@database_sync_to_async
def _mark_read(record_id: int, user_id: int) -> tuple[bool, int]:
    """Помечает одно уведомление прочитанным; возвращает (успех, новый счётчик непрочитанных)."""
    repo = NotificationRecordRepository()
    success = repo.mark_in_app_read(record_id, user_id)
    count = repo.get_in_app_unread_count(user_id)
    return success, count


@database_sync_to_async
def _mark_all_read(user_id: int) -> int:
    """Помечает все уведомления прочитанными; возвращает обновлённый счётчик (всегда 0)."""
    repo = NotificationRecordRepository()
    repo.mark_all_in_app_read(user_id)
    return repo.get_in_app_unread_count(user_id)


class NotificationConsumer(AsyncWebsocketConsumer):
    """WebSocket-консьюмер уведомлений: реалтайм-доставка и управление прочитанностью."""

    async def connect(self) -> None:
        """Аутентифицирует пользователя, добавляет в личную группу и отправляет начальный счётчик."""
        user = self.scope.get("user")
        if not user or isinstance(user, AnonymousUser):
            await self.close(code=4001)
            return

        self.user_id: int = user.pk
        self.group_name = _notification_group_name(self.user_id)

        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

        unread_count = await _get_unread_count(self.user_id)
        await self.send(text_data=json.dumps({"type": "init", "unreadCount": unread_count}))
        logger.debug("WS notifications connected: user=%d", self.user_id)

    async def disconnect(self, code: int) -> None:
        """Удаляет соединение из группы при отключении.

        Args:
            code: Код закрытия соединения.

        """
        group_name = getattr(self, "group_name", None)
        if group_name:
            await self.channel_layer.group_discard(group_name, self.channel_name)
            logger.debug("WS notifications disconnected: user=%d code=%d", getattr(self, "user_id", -1), code)

    async def receive(self, text_data: str | None = None, bytes_data: bytes | None = None) -> None:  # noqa: ARG002
        """Обрабатывает команды клиента: mark_read и mark_all_read.

        Args:
            text_data: Текст JSON-сообщения от клиента.
            bytes_data: Двоичное сообщение, если его передал клиент.

        """
        if not text_data:
            return

        try:
            payload = json.loads(text_data)
        except json.JSONDecodeError, AttributeError:
            return

        msg_type: str = payload.get("type", "")

        if msg_type == "mark_read":
            await self._handle_mark_read(payload)
        elif msg_type == "mark_all_read":
            await self._handle_mark_all_read()

    async def _handle_mark_read(self, payload: dict) -> None:
        """Помечает одно уведомление прочитанным и отправляет обновлённый счётчик клиенту."""
        record_id = payload.get("id")
        if not isinstance(record_id, int):
            return
        _success, unread_count = await _mark_read(record_id, self.user_id)
        await self.send(text_data=json.dumps({"type": "unreadCount", "unreadCount": unread_count}))

    async def _handle_mark_all_read(self) -> None:
        """Помечает все уведомления прочитанными и отправляет обновлённый счётчик клиенту."""
        unread_count = await _mark_all_read(self.user_id)
        await self.send(text_data=json.dumps({"type": "unreadCount", "unreadCount": unread_count}))

    async def notification_new(self, event: dict) -> None:
        """Обработчик группового события — доставляет новое уведомление клиенту через WS.

        Args:
            event: Событие, полученное из группы Channels.

        """
        await self.send(text_data=json.dumps({"type": "notification.new", "notification": event["notification"]}))
