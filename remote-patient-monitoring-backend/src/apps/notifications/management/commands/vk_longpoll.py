"""Management command для запуска Long Poll цикла VK-сообщества."""

from __future__ import annotations

import logging
import random
import re
from typing import Any

import vk_api
import vk_api.longpoll
from django.conf import settings
from django.core.management.base import BaseCommand
from requests.exceptions import ReadTimeout

from apps.notifications.services import VkSubscriptionService

logger = logging.getLogger(__name__)

_CONNECT_RE = re.compile(r"^/connect\s+([A-F0-9]{12})$", re.IGNORECASE)

# Коды событий VK Long Poll
_EVENT_NEW_MESSAGE = 4

# Флаг входящего сообщения в VK Long Poll
_FLAG_OUTBOX = 2


class Command(BaseCommand):
    """Запускает Long Poll цикл для обработки входящих VK-сообщений сообщества."""

    help = "Запускает Long Poll цикл для приёма VK-сообщений"

    def handle(self, *args: object, **options: object) -> None:  # noqa: ARG002
        """Инициализирует VK-сессию и запускает бесконечный цикл опроса событий.

        Args:
            *args: Позиционные аргументы команды.
            **options: Параметры команды Django.

        """
        self.stdout.write("Starting VK Long Poll...")
        session = vk_api.VkApi(token=settings.VK_API_KEY)
        vk = session.get_api()
        service = VkSubscriptionService()

        long_poll = vk_api.longpoll.VkLongPoll(session, mode=2, group_id=settings.VK_GROUP_ID)

        while True:
            try:
                for event in long_poll.listen():
                    self._handle_event(event, vk, service)
            except ReadTimeout:
                # Long Poll вернул таймаут без событий — штатная ситуация, продолжаем опрос
                logger.debug("VK Long Poll timeout, restarting listen loop")

    def _handle_event(
        self,
        event: Any,
        vk: Any,
        service: VkSubscriptionService,
    ) -> None:
        """Обрабатывает одно событие Long Poll: проверяет тип и текст сообщения."""
        if event.type != vk_api.longpoll.VkEventType.MESSAGE_NEW:
            return
        if not event.to_me:
            return

        text: str = (event.text or "").strip()
        match = _CONNECT_RE.match(text)
        if match is None:
            self._reply(vk, event.user_id, "Отправьте /connect TOKEN для привязки аккаунта.")
            return

        token = match.group(1).upper()
        if service.link_vk_user(token, event.user_id):
            logger.info("VK linked: vk_user_id=%s token=%s", event.user_id, token)
            self._reply(vk, event.user_id, "VK-аккаунт успешно привязан. Вы будете получать уведомления здесь.")
        else:
            logger.warning("VK link failed: vk_user_id=%s token=%s", event.user_id, token)
            self._reply(vk, event.user_id, "Токен недействителен или истёк. Сгенерируйте новый в приложении.")

    @staticmethod
    def _reply(vk: Any, user_id: int, text: str) -> None:
        """Отправляет ответное сообщение пользователю VK."""
        try:
            vk.messages.send(user_id=user_id, message=text, random_id=random.getrandbits(31))
        except Exception:
            logger.exception("Failed to send reply to VK user %s", user_id)
