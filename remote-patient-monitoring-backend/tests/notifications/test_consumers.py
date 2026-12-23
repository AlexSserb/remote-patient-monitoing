"""Проверки доставки in-app уведомлений через WebSocket."""

from datetime import time
from typing import Any

import pytest
from channels.db import database_sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator

from apps.notifications.models import NotificationSchedule
from apps.notifications.routing import websocket_urlpatterns
from apps.notifications.services.notification_dispatch_service import NotificationDispatchService
from apps.users.models import User


@pytest.mark.django_db(transaction=True)
async def test_dispatch_sends_notification_new(user: User, settings: Any) -> None:
    """Отправка по расписанию доставляет новое уведомление в WebSocket получателя."""
    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    schedule = await NotificationSchedule.objects.acreate(
        recipient=user,
        patient=user,
        times=[time(12)],
        days_of_week=[0],
        is_enabled=True,
    )
    communicator = WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/ws/notifications/")
    communicator.scope["user"] = user
    connected, _ = await communicator.connect()
    assert connected

    try:
        assert await communicator.receive_json_from() == {"type": "init", "unreadCount": 0}
        record_ids = await database_sync_to_async(NotificationDispatchService().send_for_schedule)(schedule.pk)

        event = await communicator.receive_json_from()
        assert event["type"] == "notification.new"
        assert [event["notification"]["id"]] == record_ids
        assert event["notification"]["isRead"] is False
    finally:
        await communicator.disconnect()
