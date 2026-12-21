"""Сервис управления VK-подписками и привязкой VK-аккаунтов пользователей."""

from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any

from django.core.exceptions import ObjectDoesNotExist
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.notifications.models import VkLinkToken
from apps.notifications.repositories import ChannelConfigRepository, ScheduleRepository

_TOKEN_TTL_SECONDS = 900


class VkSubscriptionService:
    """Генерация токенов привязки VK и управление VK-каналом уведомлений."""

    def __init__(
        self,
        repo: ChannelConfigRepository | None = None,
        schedule_repo: ScheduleRepository | None = None,
    ) -> None:
        """Инициализирует сервис с переданными или дефолтными репозиториями.

        Args:
            repo: Репозиторий сервиса. При None используется стандартная реализация.
            schedule_repo: Репозиторий расписаний. При None используется стандартная реализация.

        """
        self._repo = repo or ChannelConfigRepository()
        self._schedule_repo = schedule_repo or ScheduleRepository()

    def resolve_target(self, requester: Any, target_user_id: int | None) -> Any:
        """Возвращает целевого пользователя; проверяет доступ, если цель — не сам запрашивающий.

        Args:
            requester: Пользователь, запрашивающий операцию.
            target_user_id: Идентификатор получателя, если он задан.

        Returns:
            Целевого пользователя.

        Raises:
            PermissionDenied: У текущего пользователя нет доступа к запрошенному объекту или операции.
            Http404: Запрошенный объект недоступен или отсутствует.

        """
        if target_user_id is None or target_user_id == requester.pk:
            return requester
        try:
            target = self._schedule_repo.get_patient(target_user_id)
        except ObjectDoesNotExist as e:
            raise Http404 from e
        if not (
            self._schedule_repo.has_caregiver_access(requester, target_user_id)
            or self._schedule_repo.has_doctor_access(requester, target_user_id)
        ):
            raise PermissionDenied
        return target

    def generate_link_token(self, user: Any) -> tuple[str, int]:
        """Создаёт одноразовый токен привязки; возвращает (token, ttl_seconds).

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            Токен и срок его действия в секундах.

        """
        # Инвалидируем ранее выданные неиспользованные токены этого пользователя
        VkLinkToken.objects.filter(user=user, is_used=False).update(is_used=True)

        token = secrets.token_hex(6).upper()
        VkLinkToken.objects.create(
            user=user,
            token=token,
            expires_at=timezone.now() + timedelta(seconds=_TOKEN_TTL_SECONDS),
        )
        return token, _TOKEN_TTL_SECONDS

    def link_vk_user(self, token: str, vk_user_id: int) -> bool:
        """Привязывает vk_user_id к пользователю по токену; возвращает True при успехе.

        Args:
            token: Токен для проверки или привязки.
            vk_user_id: Идентификатор пользователя VK.

        Returns:
            True при успешном выполнении операции.

        """
        now = timezone.now()
        link = (
            VkLinkToken.objects.filter(
                token=token,
                is_used=False,
                expires_at__gt=now,
            )
            .select_related("user")
            .first()
        )

        if link is None:
            return False

        self._repo.upsert_vk_subscription(link.user, vk_user_id)
        link.is_used = True
        link.save(update_fields=["is_used"])
        return True

    def get_status(self, user: Any) -> bool:
        """Возвращает True, если VK-канал уведомлений активен для пользователя.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            True, если VK-канал уведомлений активен для пользователя.

        """
        return self._repo.is_vk_active(user)

    def disable(self, user: Any) -> None:
        """Деактивирует VK-канал уведомлений пользователя.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        """
        self._repo.deactivate_vk_subscription(user)
