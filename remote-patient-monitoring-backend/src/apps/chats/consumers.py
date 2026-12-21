"""WebSocket-консьюмер для обмена сообщениями в чате в реальном времени."""

from __future__ import annotations

import json
import logging
from typing import Any

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.contrib.auth.models import AnonymousUser
from djangorestframework_camel_case.util import camelize

from apps.chats.serializers import MessageSerializer
from apps.chats.services import ChatService

logger = logging.getLogger(__name__)


def _channel_group_name(chat_id: int | str) -> str:
    """Возвращает имя группы канала для чата по его id."""
    return f"chat_{chat_id}"


@database_sync_to_async
def _get_chat_if_participant(chat_id: int, user_id: int) -> Any:
    """Возвращает чат, если пользователь является его участником, иначе None."""
    return ChatService().get_chat_if_participant(chat_id, user_id)


@database_sync_to_async
def _create_message(chat: Any, user: Any, content: str) -> dict:
    """Создаёт сообщение и возвращает его сериализованное представление."""
    message = ChatService().send_message(chat, user, content)
    message.sender = user
    return camelize(MessageSerializer(message).data)


@database_sync_to_async
def _edit_message(message_id: int, chat: Any, user_id: int, content: str) -> bool:
    """Редактирует сообщение через сервисный слой."""
    return ChatService().edit_message(message_id, chat, user_id, content)


@database_sync_to_async
def _delete_message(message_id: int, chat: Any, user_id: int) -> bool:
    """Помечает сообщение удалённым, если оно принадлежит пользователю и чату.

    Возвращает True при успехе, False если сообщение не найдено или чужое.
    """
    return ChatService().delete_message(message_id, chat, user_id)


class ChatConsumer(AsyncWebsocketConsumer):
    """WebSocket-консьюмер чата: подключение, получение и рассылка сообщений."""

    async def connect(self) -> None:
        """Проверяет аутентификацию и членство в чате, добавляет в группу канала."""
        user = self.scope.get("user")
        if not user or isinstance(user, AnonymousUser):
            await self.close(code=4001)
            return

        chat_id: int = self.scope["url_route"]["kwargs"]["chat_id"]
        chat = await _get_chat_if_participant(chat_id, user.pk)
        if chat is None:
            await self.close(code=4003)
            return

        self.chat = chat
        self.group_name = _channel_group_name(chat_id)

        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()
        logger.debug("WS connected: user=%d chat=%d", user.pk, chat_id)

    async def disconnect(self, code: int) -> None:
        """Удаляет соединение из группы канала при отключении.

        Args:
            code: Код закрытия соединения.

        """
        group_name = getattr(self, "group_name", None)
        if group_name:
            await self.channel_layer.group_discard(group_name, self.channel_name)
            logger.debug("WS disconnected: code=%d channel=%s", code, self.channel_name)

    async def receive(self, text_data: str | None = None, bytes_data: bytes | None = None) -> None:  # noqa: ARG002
        """Принимает сообщение от клиента, сохраняет и рассылает всем участникам чата.

        Args:
            text_data: Текст JSON-сообщения от клиента.
            bytes_data: Двоичное сообщение, если его передал клиент.

        """
        if not text_data:
            return

        try:
            payload = json.loads(text_data)
        except (json.JSONDecodeError, AttributeError):  # fmt: skip
            await self._send_error("invalid_json", "Некорректный формат сообщения.")
            return

        msg_type: str = payload.get("type", "message")
        user = self.scope["user"]

        if msg_type == "delete":
            await self._handle_delete(payload, user)
        elif msg_type == "edit":
            await self._handle_edit(payload, user)
        else:
            await self._handle_send(payload, user)

    async def _handle_send(self, payload: dict, user: Any) -> None:
        """Валидирует и отправляет новое сообщение в чат."""
        content: str = payload.get("content", "").strip()
        if not content:
            await self._send_error("empty_content", "Сообщение не может быть пустым.")
            return
        if len(content) > 10_000:  # noqa: PLR2004
            await self._send_error("too_long", "Сообщение превышает допустимую длину.")
            return

        message_data = await _create_message(self.chat, user, content)
        await self.channel_layer.group_send(
            self.group_name,
            {"type": "chat.message", "message": message_data},
        )

    async def _handle_delete(self, payload: dict, user: Any) -> None:
        """Помечает сообщение удалённым и рассылает событие участникам чата."""
        message_id = payload.get("messageId", payload.get("message_id"))
        if not isinstance(message_id, int):
            await self._send_error("invalid_message_id", "message_id должен быть целым числом.")
            return

        deleted = await _delete_message(message_id, self.chat, user.pk)
        if not deleted:
            await self._send_error("not_found", "Сообщение не найдено или недоступно.")
            return

        await self.channel_layer.group_send(
            self.group_name,
            {"type": "chat.message_deleted", "message_id": message_id},
        )

    async def _handle_edit(self, payload: dict, user: Any) -> None:
        """Валидирует и применяет редактирование сообщения, рассылает событие участникам."""
        message_id = payload.get("messageId", payload.get("message_id"))
        if not isinstance(message_id, int):
            await self._send_error("invalid_message_id", "message_id должен быть целым числом.")
            return

        content: str = payload.get("content", "").strip()
        if not content:
            await self._send_error("empty_content", "Сообщение не может быть пустым.")
            return
        if len(content) > 10_000:  # noqa: PLR2004
            await self._send_error("too_long", "Сообщение превышает допустимую длину.")
            return

        edited = await _edit_message(message_id, self.chat, user.pk, content)
        if not edited:
            await self._send_error("not_found", "Сообщение не найдено или недоступно.")
            return

        await self.channel_layer.group_send(
            self.group_name,
            {"type": "chat.message_edited", "message_id": message_id, "content": content},
        )

    async def chat_message(self, event: dict) -> None:
        """Обработчик группового события — доставляет сообщение клиенту через WS.

        Args:
            event: Событие, полученное из группы Channels.

        """
        await self.send(text_data=json.dumps({"type": "chat.message", "message": event["message"]}))

    async def chat_message_deleted(self, event: dict) -> None:
        """Обработчик группового события — уведомляет клиента об удалении сообщения.

        Args:
            event: Событие, полученное из группы Channels.

        """
        await self.send(text_data=json.dumps({"type": "chat.messageDeleted", "messageId": event["message_id"]}))

    async def chat_message_edited(self, event: dict) -> None:
        """Обработчик группового события — уведомляет клиента о редактировании сообщения.

        Args:
            event: Событие, полученное из группы Channels.

        """
        await self.send(
            text_data=json.dumps(
                {"type": "chat.messageEdited", "messageId": event["message_id"], "content": event["content"]}
            )
        )

    async def _send_error(self, code: str, detail: str) -> None:
        """Отправляет клиенту сообщение об ошибке без закрытия соединения."""
        await self.send(text_data=json.dumps({"type": "error", "code": code, "detail": detail}))
