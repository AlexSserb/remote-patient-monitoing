"""Расширение OpenAPI описанием WebSocket-сообщений."""

from typing import Any


def _event(event_type: str, example: dict[str, Any], **fields: dict[str, Any]) -> dict[str, Any]:
    """Описывает JSON-сообщение с фиксированным полем type."""
    return {
        "type": "object",
        "required": ["type", *fields],
        "properties": {"type": {"type": "string", "enum": [event_type]}, **fields},
        "example": {"type": event_type, **example},
    }


def add_websocket_contract(result: dict[str, Any], **_: Any) -> dict[str, Any]:
    """Добавляет схемы сообщений чата и уведомлений к выгружаемой спецификации.

    Args:
        result: Документ OpenAPI, собранный генератором.
        **_: Дополнительные параметры вызова хука OpenAPI.

    Returns:
        Спецификация с добавленным расширением x-websockets.

    """
    authentication = "JWT access token в параметре запроса token"
    message_id = {"type": "integer"}
    content = {"type": "string", "minLength": 1, "maxLength": 10_000}
    unread_count = {"type": "integer", "minimum": 0}
    result["x-websockets"] = {
        "/ws/chats/{chatId}/": {
            "description": "Обмен сообщениями между участниками чата. История доступна по REST.",
            "authentication": authentication,
            "clientEvents": {
                "message": {
                    **_event("message", {"content": "Здравствуйте!"}, content=content),
                    "required": ["content"],
                    "description": "При отсутствии type сервер считает сообщение командой message.",
                },
                "edit": _event(
                    "edit", {"messageId": 42, "content": "Новый текст"}, messageId=message_id, content=content
                ),
                "delete": _event("delete", {"messageId": 42}, messageId=message_id),
            },
            "serverEvents": {
                "chat.message": _event(
                    "chat.message",
                    {
                        "message": {
                            "id": 42,
                            "sender": {"id": 5, "firstName": "Иван", "lastName": "Иванов"},
                            "content": "Здравствуйте!",
                            "isDeleted": False,
                            "edited": False,
                            "createdAt": "2026-12-21T12:00:00+03:00",
                        },
                    },
                    message={
                        "allOf": [
                            {"$ref": "#/components/schemas/Message"},
                            {"type": "object", "required": ["isDeleted"], "properties": {"content": content}},
                        ],
                    },
                ),
                "chat.messageEdited": _event(
                    "chat.messageEdited",
                    {"messageId": 42, "content": "Новый текст"},
                    messageId=message_id,
                    content=content,
                ),
                "chat.messageDeleted": _event("chat.messageDeleted", {"messageId": 42}, messageId=message_id),
                "error": _event(
                    "error",
                    {"code": "not_found", "detail": "Сообщение не найдено или недоступно."},
                    code={
                        "type": "string",
                        "enum": ["invalid_json", "empty_content", "too_long", "invalid_message_id", "not_found"],
                    },
                    detail={"type": "string"},
                ),
            },
        },
        "/ws/notifications/": {
            "description": "Новые уведомления и счётчик непрочитанных для текущего пользователя.",
            "authentication": authentication,
            "clientEvents": {
                "mark_read": _event("mark_read", {"id": 42}, id={"type": "integer"}),
                "mark_all_read": _event("mark_all_read", {}),
            },
            "serverEvents": {
                "init": {
                    **_event("init", {"unreadCount": 3}, unreadCount=unread_count),
                    "description": "Начальный счётчик непрочитанных при подключении.",
                },
                "unreadCount": {
                    **_event("unreadCount", {"unreadCount": 3}, unreadCount=unread_count),
                    "description": "Обновлённый счётчик после команды mark_read или mark_all_read.",
                },
                "notification.new": _event(
                    "notification.new",
                    {
                        "notification": {
                            "id": 42,
                            "title": "Напоминание о дневнике",
                            "body": "Заполните дневник.",
                            "isRead": False,
                            "sentAt": "2026-12-21T09:00:00+00:00",
                        },
                    },
                    notification={
                        "allOf": [
                            {"$ref": "#/components/schemas/InAppNotification"},
                            {"type": "object", "required": ["isRead"], "properties": {"isRead": {"type": "boolean"}}},
                        ],
                    },
                ),
            },
        },
    }
    return result
