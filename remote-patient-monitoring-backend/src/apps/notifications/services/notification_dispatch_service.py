"""Сервис диспетчеризации и отправки уведомлений по каналам."""

from __future__ import annotations

import json
import logging
import random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import vk_api
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone
from pywebpush import WebPushException, webpush

from apps.notifications.models import (
    AdaptiveReminder,
    NotificationChannel,
    NotificationChannelConfig,
    NotificationRecord,
    NotificationSchedule,
)
from apps.notifications.repositories import ChannelConfigRepository, NotificationRecordRepository, ScheduleRepository
from apps.notifications.services.adaptive_reminders import get_due_hour, is_adaptive

logger = logging.getLogger(__name__)


class NotificationDispatchService:
    """Диспетчеризация и отправка уведомлений: выборка расписаний и рассылка по каналам."""

    def __init__(
        self,
        schedule_repo: ScheduleRepository | None = None,
        config_repo: ChannelConfigRepository | None = None,
        record_repo: NotificationRecordRepository | None = None,
    ) -> None:
        """Инициализирует сервис с переданными или дефолтными репозиториями.

        Args:
            schedule_repo: Репозиторий расписаний. При None используется стандартная реализация.
            config_repo: Репозиторий каналов доставки. При None используется стандартная реализация.
            record_repo: Репозиторий истории уведомлений. При None используется стандартная реализация.

        """
        self._schedule_repo = schedule_repo or ScheduleRepository()
        self._config_repo = config_repo or ChannelConfigRepository()
        self._record_repo = record_repo or NotificationRecordRepository()

    def get_due_schedule_ids(self, now_utc: datetime) -> list[int]:
        """Возвращает PK расписаний, совпадающих с текущим временем в часовом поясе получателя.

        Args:
            now_utc: Текущее время в UTC.

        Returns:
            PK расписаний, совпадающих с текущим временем в часовом поясе получателя.

        """
        schedules = list(self._schedule_repo.get_active_schedules())
        logger.info("scan_and_dispatch: checking %d active schedules", len(schedules))
        due: list[int] = []
        for schedule in schedules:
            tz = self._resolve_tz(schedule.recipient.timezone)
            local_now = now_utc.astimezone(tz)
            if is_adaptive(schedule):
                if get_due_hour(schedule, local_now) is not None:
                    due.append(schedule.pk)
                continue
            if local_now.weekday() not in schedule.days_of_week:
                continue
            if local_now.strftime("%H:%M") not in [t.strftime("%H:%M") for t in schedule.times]:
                continue
            # Защита от повторной отправки при двойном срабатывании Beat в одну минуту
            if self._record_repo.has_recent_notification(schedule, now_utc - timedelta(minutes=2)):
                logger.debug("scan_and_dispatch: schedule %s skipped - already sent recently", schedule.pk)
                continue
            due.append(schedule.pk)
        logger.info("scan_and_dispatch: %d schedules due for dispatch", len(due))
        return due

    def send_for_schedule(self, schedule_id: int, scanned_at: datetime | None = None) -> list[int]:
        """Отправляет уведомление по всем активным каналам получателя; возвращает PK созданных записей.

        Args:
            schedule_id: Идентификатор расписания.
            scanned_at: Момент проверки расписания в UTC, если он передан.

        Returns:
            Первичные ключи созданных записей истории отправки.

        """
        try:
            schedule = self._schedule_repo.get_enabled_by_id(schedule_id)
        except NotificationSchedule.DoesNotExist:
            logger.warning("send_notification: schedule %s not found or disabled", schedule_id)
            return []

        reminder = None
        if is_adaptive(schedule):
            reminder = self._claim_reminder(schedule, scanned_at)
            if reminder is None:
                return []

        record_ids = self._send_to_channels(schedule)
        if reminder is not None and record_ids:
            AdaptiveReminder.objects.filter(pk=reminder.pk).update(sent=True)
        return record_ids

    def _claim_reminder(
        self,
        schedule: NotificationSchedule,
        scanned_at: datetime | None,
    ) -> AdaptiveReminder | None:
        """Резервирует единственную попытку доставки для местного дня."""
        now = timezone.now()
        if scanned_at is None or not timedelta() <= now - scanned_at < timedelta(minutes=5):
            return None
        tz = self._resolve_tz(schedule.recipient.timezone)
        local_scan = scanned_at.astimezone(tz)
        if local_scan.date() != now.astimezone(tz).date():
            return None
        hour = get_due_hour(schedule, local_scan)
        if hour is None:
            return None
        reminder, created = AdaptiveReminder.objects.get_or_create(
            schedule=schedule,
            local_date=local_scan.date(),
            defaults={"hour": hour, "strategy": schedule.strategy},
        )
        return reminder if created else None

    def _send_to_channels(self, schedule: NotificationSchedule) -> list[int]:
        """Отправляет напоминание по активным каналам расписания."""
        schedule_id = schedule.pk
        configs = list(self._config_repo.get_active_configs_for_user(schedule.recipient))
        patient_name: str = schedule.patient.get_full_name()
        is_self = schedule.recipient_id == schedule.patient_id  # ty: ignore[unresolved-attribute]
        message_body = self._build_message_body(patient_name, is_self=is_self)
        logger.info(
            "send_notification: schedule=%s recipient=%s patient=%r channels=%d",
            schedule_id,
            schedule.recipient_id,  # ty: ignore[unresolved-attribute]
            patient_name,
            len(configs),
        )

        record_ids: list[int] = []
        for config in configs:
            try:
                target = self._dispatch_channel(config, message_body, schedule, schedule_id)
            except Exception:
                logger.exception(
                    "Failed to send %s notification for schedule %s",
                    config.channel,
                    schedule_id,
                )
                continue
            if target is None:
                continue

            record = self._record_repo.create_record(schedule, config.channel, target)
            record_ids.append(record.pk)
            logger.info(
                "send_notification: sent %s => %s (record=%s)",
                config.channel,
                target,
                record.pk,
            )

        # in-app — opt-out канал: активен по умолчанию, не требует явной подписки
        if self._config_repo.is_in_app_active(schedule.recipient):
            try:
                record = self._send_in_app(schedule, message_body)
                record_ids.append(record.pk)
            except Exception:
                logger.exception(
                    "Failed to send in_app notification for schedule %s",
                    schedule_id,
                )

        return record_ids

    def mark_record_ignored(self, record_id: int) -> None:
        """Переводит запись уведомления в статус 'проигнорировано'.

        Args:
            record_id: Идентификатор записи уведомления.

        """
        self._record_repo.mark_ignored(record_id)

    def _dispatch_channel(  # noqa: PLR0911
        self,
        config: NotificationChannelConfig,
        message_body: str,
        schedule: NotificationSchedule,
        schedule_id: int,
    ) -> str | None:
        """Отправляет уведомление по каналу config; возвращает адрес доставки или None при пропуске."""
        if config.channel == NotificationChannel.EMAIL:
            # config может переопределять адрес; иначе берём email аккаунта
            email: str = config.config.get("email") or schedule.recipient.email
            self._send_email(email, message_body)
            return email
        if config.channel == NotificationChannel.WEB_PUSH:
            subscription: dict = config.config
            if not subscription.get("endpoint"):
                return None
            if not self._try_send_web_push(subscription, message_body, schedule, schedule_id):
                return None
            return subscription["endpoint"]
        if config.channel == NotificationChannel.VK:
            vk_user_id: int | None = config.config.get("vk_user_id")
            if not vk_user_id:
                return None
            self._send_vk(vk_user_id, message_body)
            return str(vk_user_id)
        return None

    @staticmethod
    def _resolve_tz(timezone_str: str) -> ZoneInfo:
        """Возвращает объект часового пояса или московский часовой пояс при невалидном значении."""
        try:
            return ZoneInfo(timezone_str)
        except ZoneInfoNotFoundError, KeyError:
            return ZoneInfo(settings.TIME_ZONE)

    def _send_in_app(self, schedule: NotificationSchedule, message_body: str) -> NotificationRecord:
        """Сохраняет in-app уведомление в БД и доставляет его через channel layer, если пользователь онлайн."""
        title = "Напоминание о дневнике"
        body = message_body
        record = self._record_repo.create_in_app_record(schedule, title, body)

        channel_layer = get_channel_layer()
        if channel_layer is not None:
            try:
                async_to_sync(channel_layer.group_send)(
                    f"user_{schedule.recipient_id}",  # ty: ignore[unresolved-attribute]
                    {
                        "type": "notification.new",
                        "notification": {
                            "id": record.pk,
                            "title": title,
                            "body": body,
                            "isRead": False,
                            "sentAt": record.sent_at.isoformat(),
                        },
                    },
                )
            except Exception:
                # Пуш в channel layer некритичен — запись уже сохранена в БД
                logger.exception("Failed to push in-app notification to channel layer for record %s", record.pk)
        else:
            logger.warning("Channel layer not configured — in-app push skipped for record %s", record.pk)

        logger.info("send_notification: sent in_app for schedule %s (record=%s)", schedule.pk, record.pk)
        return record

    _HTTP_GONE: int = 410

    def _try_send_web_push(
        self,
        subscription: dict,
        message_body: str,
        schedule: NotificationSchedule,
        schedule_id: int,
    ) -> bool:
        """Отправляет web push и возвращает True при успехе; при 410 деактивирует подписку и возвращает False."""
        try:
            self._send_web_push(subscription, message_body)
        except WebPushException as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code == self._HTTP_GONE:
                # 410 Gone — подписка отозвана браузером, дальнейшие попытки бессмысленны
                self._config_repo.deactivate_push_subscription(schedule.recipient)
                logger.warning(
                    "Deactivated stale push subscription for user %s (schedule %s)",
                    schedule.recipient_id,  # ty: ignore[unresolved-attribute]
                    schedule_id,
                )
                return False
            raise
        else:
            return True

    @staticmethod
    def _build_message_body(patient_name: str, *, is_self: bool) -> str:
        """Возвращает текст уведомления: личное для пациента, с именем пациента для опекуна."""
        if is_self:
            return "Заполните свой дневник здоровья."
        return f"Заполните дневник здоровья пациента {patient_name}."

    @staticmethod
    def _send_email(recipient_email: str, message_body: str) -> None:
        """Отправляет email-напоминание о необходимости заполнить дневник здоровья."""
        send_mail(
            subject="Напоминание о заполнении дневника",
            message=f"Пожалуйста, {message_body.lower()}",
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient_email],
            fail_silently=False,
        )

    @staticmethod
    def _send_vk(vk_user_id: int, message_body: str) -> None:
        """Отправляет личное сообщение в VK через API сообщества."""
        session = vk_api.VkApi(token=settings.VK_API_KEY)
        vk = session.get_api()
        vk.messages.send(
            user_id=vk_user_id,
            message=f"Пожалуйста, {message_body.lower()}",
            random_id=random.getrandbits(31),
        )

    @staticmethod
    def _send_web_push(subscription: dict, message_body: str) -> None:
        """Отправляет web push уведомление через протокол Web Push с VAPID-подписью."""
        payload = json.dumps(
            {
                "title": "Напоминание о дневнике",
                "body": message_body,
                "url": "/",
            },
            ensure_ascii=False,
        )
        try:
            webpush(
                subscription_info=subscription,
                data=payload,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={"sub": f"mailto:{settings.VAPID_CLAIMS_EMAIL}"},
            )
        except WebPushException as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", "?")
            logger.exception("Web push failed (status %s)", status_code)
            raise
