"""Сервис управления in-app уведомлениями пользователей."""

from __future__ import annotations

from typing import Any

from django.core.exceptions import ObjectDoesNotExist
from django.http import Http404
from rest_framework.exceptions import PermissionDenied

from apps.notifications.repositories import ChannelConfigRepository, ScheduleRepository


class InAppSubscriptionService:
    """Управление in-app уведомлениями через канал NotificationChannel.IN_APP (opt-out, активен по умолчанию)."""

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

    def get_status(self, user: Any) -> bool:
        """Возвращает True, если in-app уведомления включены для пользователя (True по умолчанию).

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            True, если in-app уведомления включены для пользователя (True по умолчанию).

        """
        return self._repo.is_in_app_active(user)

    def enable(self, user: Any) -> None:
        """Включает in-app уведомления для пользователя.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        """
        self._repo.enable_in_app(user)

    def disable(self, user: Any) -> None:
        """Отключает in-app уведомления для пользователя.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        """
        self._repo.disable_in_app(user)
