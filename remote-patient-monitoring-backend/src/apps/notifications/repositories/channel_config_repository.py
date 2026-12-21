"""Репозиторий конфигураций каналов доставки уведомлений."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from apps.notifications.models import NotificationChannel, NotificationChannelConfig

if TYPE_CHECKING:
    from django.db.models import QuerySet


class ChannelConfigRepository:
    """Репозиторий конфигураций каналов доставки уведомлений."""

    def upsert_push_subscription(self, user: Any, config: dict) -> None:
        """Создаёт или обновляет активную web push подписку пользователя.

        Args:
            user: Пользователь, от имени которого выполняется операция.
            config: Параметры подписки на канал.

        """
        NotificationChannelConfig.objects.update_or_create(
            user=user,
            channel=NotificationChannel.WEB_PUSH,
            defaults={"config": config, "is_active": True},
        )

    def deactivate_push_subscription(self, user: Any) -> None:
        """Деактивирует web push подписку пользователя без удаления записи.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        """
        NotificationChannelConfig.objects.filter(
            user=user,
            channel=NotificationChannel.WEB_PUSH,
        ).update(is_active=False)

    def get_email_is_active(self, user: Any) -> bool:
        """Возвращает True, если email-канал уведомлений активен для пользователя.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            True, если email-канал уведомлений активен для пользователя.

        """
        config = NotificationChannelConfig.objects.filter(
            user=user,
            channel=NotificationChannel.EMAIL,
        ).first()
        return bool(config and config.is_active)

    def enable_email_subscription(self, user: Any) -> None:
        """Создаёт или активирует email-канал уведомлений для пользователя.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        """
        NotificationChannelConfig.objects.update_or_create(
            user=user,
            channel=NotificationChannel.EMAIL,
            defaults={"config": {}, "is_active": True},
        )

    def get_active_configs_for_user(self, user: Any) -> QuerySet[NotificationChannelConfig]:
        """Возвращает все активные конфигурации каналов пользователя.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            Все активные конфигурации каналов пользователя.

        """
        return NotificationChannelConfig.objects.filter(user=user, is_active=True)

    def disable_email_subscription(self, user: Any) -> None:
        """Деактивирует email-канал уведомлений пользователя без удаления записи.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        """
        NotificationChannelConfig.objects.filter(
            user=user,
            channel=NotificationChannel.EMAIL,
        ).update(is_active=False)

    def is_in_app_active(self, user: Any) -> bool:
        """Возвращает True, если in-app уведомления активны (включены по умолчанию, если конфиг не создан).

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            True, если in-app уведомления активны (включены по умолчанию, если конфиг не создан).

        """
        config = NotificationChannelConfig.objects.filter(
            user=user,
            channel=NotificationChannel.IN_APP,
        ).first()
        # отсутствие конфига означает «включено» — канал opt-out, а не opt-in
        return config is None or config.is_active

    def enable_in_app(self, user: Any) -> None:
        """Активирует in-app канал уведомлений для пользователя.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        """
        NotificationChannelConfig.objects.update_or_create(
            user=user,
            channel=NotificationChannel.IN_APP,
            defaults={"config": {}, "is_active": True},
        )

    def disable_in_app(self, user: Any) -> None:
        """Деактивирует in-app канал уведомлений пользователя без удаления записи.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        """
        NotificationChannelConfig.objects.update_or_create(
            user=user,
            channel=NotificationChannel.IN_APP,
            defaults={"config": {}, "is_active": False},
        )

    def upsert_vk_subscription(self, user: Any, vk_user_id: int) -> None:
        """Создаёт или обновляет активную VK-подписку с сохранённым vk_user_id.

        Args:
            user: Пользователь, от имени которого выполняется операция.
            vk_user_id: Идентификатор пользователя VK.

        """
        NotificationChannelConfig.objects.update_or_create(
            user=user,
            channel=NotificationChannel.VK,
            defaults={"config": {"vk_user_id": vk_user_id}, "is_active": True},
        )

    def get_vk_user_id(self, user: Any) -> int | None:
        """Возвращает vk_user_id из активной VK-конфигурации или None.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            Vk_user_id из активной VK-конфигурации или None.

        """
        config = NotificationChannelConfig.objects.filter(
            user=user,
            channel=NotificationChannel.VK,
            is_active=True,
        ).first()
        if config is None:
            return None
        return config.config.get("vk_user_id")

    def is_vk_active(self, user: Any) -> bool:
        """Возвращает True, если VK-канал уведомлений активен для пользователя.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            True, если VK-канал уведомлений активен для пользователя.

        """
        config = NotificationChannelConfig.objects.filter(
            user=user,
            channel=NotificationChannel.VK,
        ).first()
        return bool(config and config.is_active)

    def deactivate_vk_subscription(self, user: Any) -> None:
        """Деактивирует VK-канал уведомлений пользователя без удаления записи.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        """
        NotificationChannelConfig.objects.filter(
            user=user,
            channel=NotificationChannel.VK,
        ).update(is_active=False)
