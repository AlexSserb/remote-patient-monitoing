"""Репозиторий записей истории отправленных уведомлений."""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.utils import timezone

from apps.notifications.models import NotificationChannel, NotificationRecord, NotificationStatus

if TYPE_CHECKING:
    from datetime import datetime

    from django.db.models import QuerySet

    from apps.notifications.models import NotificationSchedule


class NotificationRecordRepository:
    """Репозиторий создания и обновления записей истории уведомлений."""

    def has_recent_notification(self, schedule: NotificationSchedule, since: datetime) -> bool:
        """Возвращает True, если уведомление по расписанию уже отправлялось после указанного момента.

        Args:
            schedule: Расписание напоминаний.
            since: Нижняя граница времени отправки.

        Returns:
            True, если уведомление по расписанию уже отправлялось после указанного момента.

        """
        return NotificationRecord.objects.filter(
            schedule=schedule,
            sent_at__gte=since,
        ).exists()

    def create_record(
        self,
        schedule: NotificationSchedule,
        channel: str,
        target: str,
    ) -> NotificationRecord:
        """Создаёт запись об успешно отправленном уведомлении с денормализованными recipient и patient.

        Args:
            schedule: Расписание напоминаний.
            channel: Канал доставки.
            target: Адрес или идентификатор доставки.

        Returns:
            Запись истории об отправленном уведомлении.

        """
        return NotificationRecord.objects.create(
            schedule=schedule,
            recipient=schedule.recipient,
            patient=schedule.patient,
            channel=channel,
            channel_target=target,
            status=NotificationStatus.SENT,
        )

    def create_in_app_record(
        self,
        schedule: NotificationSchedule,
        title: str,
        body: str,
    ) -> NotificationRecord:
        """Создаёт запись in-app уведомления с заголовком и текстом в метаданных.

        Args:
            schedule: Расписание напоминаний.
            title: Заголовок уведомления.
            body: Текст уведомления.

        Returns:
            Созданная запись уведомления внутри приложения.

        """
        return NotificationRecord.objects.create(
            schedule=schedule,
            recipient=schedule.recipient,
            patient=schedule.patient,
            channel=NotificationChannel.IN_APP,
            channel_target=str(schedule.recipient_id),  # ty: ignore[unresolved-attribute]
            status=NotificationStatus.SENT,
            is_read=False,
            metadata={"title": title, "body": body},
        )

    def get_in_app_for_user(
        self,
        user_id: int,
        limit: int = 20,
        offset: int = 0,
    ) -> QuerySet[NotificationRecord]:
        """Возвращает страницу in-app уведомлений пользователя, отсортированных от новых к старым.

        Args:
            user_id: Идентификатор пользователя.
            limit: Максимальное количество записей.
            offset: Количество пропускаемых записей.

        Returns:
            Страницу in-app уведомлений пользователя, отсортированных от новых к старым.

        """
        return NotificationRecord.objects.filter(
            recipient_id=user_id,
            channel=NotificationChannel.IN_APP,
        ).order_by("-sent_at")[offset : offset + limit]

    def get_in_app_total_count(self, user_id: int) -> int:
        """Возвращает общее количество in-app уведомлений пользователя.

        Args:
            user_id: Идентификатор пользователя.

        Returns:
            Общее количество in-app уведомлений пользователя.

        """
        return NotificationRecord.objects.filter(
            recipient_id=user_id,
            channel=NotificationChannel.IN_APP,
        ).count()

    def get_in_app_unread_count(self, user_id: int) -> int:
        """Возвращает количество непрочитанных in-app уведомлений пользователя.

        Args:
            user_id: Идентификатор пользователя.

        Returns:
            Количество непрочитанных in-app уведомлений пользователя.

        """
        return NotificationRecord.objects.filter(
            recipient_id=user_id,
            channel=NotificationChannel.IN_APP,
            is_read=False,
        ).count()

    def mark_in_app_read(self, record_id: int, user_id: int) -> bool:
        """Помечает in-app уведомление прочитанным; возвращает True при успехе.

        Args:
            record_id: Идентификатор записи уведомления.
            user_id: Идентификатор пользователя.

        Returns:
            True при успешном выполнении операции.

        """
        updated = NotificationRecord.objects.filter(
            pk=record_id,
            recipient_id=user_id,
            channel=NotificationChannel.IN_APP,
            is_read=False,
        ).update(is_read=True, status=NotificationStatus.OPENED, opened_at=timezone.now())
        return (
            bool(updated)
            or NotificationRecord.objects.filter(
                pk=record_id,
                recipient_id=user_id,
                channel=NotificationChannel.IN_APP,
                is_read=True,
            ).exists()
        )

    def mark_all_in_app_read(self, user_id: int) -> None:
        """Помечает все непрочитанные in-app уведомления пользователя прочитанными.

        Args:
            user_id: Идентификатор пользователя.

        """
        NotificationRecord.objects.filter(
            recipient_id=user_id,
            channel=NotificationChannel.IN_APP,
            is_read=False,
        ).update(is_read=True, status=NotificationStatus.OPENED, opened_at=timezone.now())

    def mark_ignored(self, record_id: int) -> None:
        """Переводит запись уведомления в статус 'проигнорировано', если пользователь её не открыл.

        Args:
            record_id: Идентификатор записи уведомления.

        """
        # in-app уведомления не переводятся в ignored — они остаются в истории для чтения
        NotificationRecord.objects.filter(
            pk=record_id,
            status=NotificationStatus.SENT,
        ).exclude(channel=NotificationChannel.IN_APP).update(status=NotificationStatus.IGNORED)
