"""Модели системы уведомлений о заполнении дневника."""

from __future__ import annotations

from typing import ClassVar

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.users.models import Role


class NotificationChannel(models.TextChoices):
    """Канал доставки уведомления пользователю."""

    EMAIL = "email", "Email"
    WEB_PUSH = "web_push", "Web Push"
    IN_APP = "in_app", "In-App"
    VK = "vk", "VK"


class NotificationStatus(models.TextChoices):
    """Статус уведомления в истории отправок."""

    SENT = "sent", "Отправлено"
    OPENED = "opened", "Открыто"
    COMPLETED = "completed", "Выполнено"
    IGNORED = "ignored", "Проигнорировано"


class ReminderStrategy(models.TextChoices):
    """Способ выбора времени отправки."""

    STATIC = "static", "По расписанию"
    HEURISTIC = "heuristic", "Эвристический"
    DISCOUNTED_UCB = "discounted_ucb", "Адаптивный (D-UCB)"


class NotificationSchedule(models.Model):
    """Расписание напоминаний получателя о заполнении дневника конкретного пациента.

    Attributes:
        recipient: Получатель.
        patient: Пациент.
        is_enabled: Включено.
        created_at: Создано.
        updated_at: Обновлено.

    """

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_schedules",
        limit_choices_to={"role__in": [Role.PATIENT, Role.CAREGIVER]},
        verbose_name="Получатель",
    )
    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="patient_notification_schedules",
        limit_choices_to={"role": Role.PATIENT},
        verbose_name="Пациент",
    )
    # 0 — понедельник, 6 — воскресенье; соответствует datetime.weekday()
    days_of_week = ArrayField(
        models.SmallIntegerField(
            validators=[MinValueValidator(0), MaxValueValidator(6)],
        ),
        verbose_name="Дни недели",
    )
    times = ArrayField(
        models.TimeField(),
        verbose_name="Время отправки",
    )
    is_enabled = models.BooleanField(default=True, verbose_name="Включено")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Создано")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Обновлено")

    strategy = models.CharField(max_length=20, choices=ReminderStrategy.choices, default=ReminderStrategy.STATIC)

    class Meta:
        """Метаданные модели расписания уведомлений."""

        verbose_name = "Расписание уведомлений"
        verbose_name_plural = "Расписания уведомлений"
        unique_together = ("recipient", "patient")

    def __str__(self) -> str:
        """Возвращает строковое представление расписания уведомлений."""
        return f"NotificationSchedule(recipient={self.recipient_id}, patient={self.patient_id})"  # ty: ignore[unresolved-attribute]


class NotificationChannelConfig(models.Model):
    """Параметры конкретного канала доставки уведомлений для пользователя.

    Attributes:
        user: Пользователь.
        channel: Канал.
        is_active: Активен.
        config: Конфигурация канала.
        created_at: Создано.
        updated_at: Обновлено.

    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_channel_configs",
        verbose_name="Пользователь",
    )
    channel = models.CharField(
        max_length=20,
        choices=NotificationChannel.choices,
        verbose_name="Канал",
    )
    is_active = models.BooleanField(default=True, verbose_name="Активен")
    # структура зависит от канала: для web_push — endpoint/ключи, для email — переопределение адреса
    config = models.JSONField(default=dict, verbose_name="Конфигурация канала")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Создано")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Обновлено")

    class Meta:
        """Метаданные модели конфигурации канала уведомлений."""

        verbose_name = "Канал уведомлений"
        verbose_name_plural = "Каналы уведомлений"
        unique_together = ("user", "channel")

    def __str__(self) -> str:
        """Возвращает строковое представление конфигурации канала."""
        return f"{self.user} / {self.channel}"


class NotificationRecord(models.Model):
    """Запись об отправленном уведомлении с историей статусов и реакцией пользователя.

    Attributes:
        schedule: Расписание.
        recipient: Получатель.
        patient: Пациент.
        channel: Канал.
        channel_target: Адрес доставки.
        status: Статус.
        reaction_score: Оценка реакции.
        sent_at: Отправлено.
        opened_at: Открыто.
        completed_at: Выполнено.
        diary_entry: Запись дневника.
        metadata: Метаданные.
        is_read: Прочитано.

    """

    # SET_NULL сохраняет историю при удалении расписания (нужно для ML-обучения)
    schedule = models.ForeignKey(
        NotificationSchedule,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="records",
        verbose_name="Расписание",
    )
    # recipient и patient денормализованы из расписания: история не теряется при SET_NULL выше
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_records",
        verbose_name="Получатель",
    )
    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="patient_notification_records",
        limit_choices_to={"role": Role.PATIENT},
        verbose_name="Пациент",
    )
    channel = models.CharField(
        max_length=20,
        choices=NotificationChannel.choices,
        verbose_name="Канал",
    )
    channel_target = models.CharField(
        max_length=500,
        verbose_name="Адрес доставки",
    )
    status = models.CharField(
        max_length=20,
        choices=NotificationStatus.choices,
        default=NotificationStatus.SENT,
        verbose_name="Статус",
    )
    # явная оценка от пользователя; вычисляемые метрики считаются из временных меток
    reaction_score = models.SmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Оценка реакции",
    )
    sent_at = models.DateTimeField(auto_now_add=True, verbose_name="Отправлено")
    opened_at = models.DateTimeField(null=True, blank=True, verbose_name="Открыто")
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name="Выполнено")
    # ссылка на запись дневника, созданную после уведомления — ключевой признак для ML
    diary_entry = models.ForeignKey(
        "diagnoses.DiaryEntry",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="triggered_by",
        verbose_name="Запись дневника",
    )
    metadata = models.JSONField(default=dict, verbose_name="Метаданные")
    # поле актуально только для IN_APP: True — прочитано, False — непрочитано, None — не применимо
    is_read = models.BooleanField(null=True, blank=True, default=None, verbose_name="Прочитано")

    class Meta:
        """Метаданные модели истории уведомлений."""

        verbose_name = "Уведомление"
        verbose_name_plural = "Уведомления"
        ordering: ClassVar = ["-sent_at"]
        indexes: ClassVar = [
            # история получателя в хронологическом порядке
            models.Index(fields=["recipient", "-sent_at"], name="notifrecord_recipient_sent_idx"),
            # аналитика уведомлений в разрезе пациента
            models.Index(fields=["patient", "-sent_at"], name="notifrecord_patient_sent_idx"),
            # Celery-задача ищет записи в статусе sent для перевода в ignored по таймауту
            models.Index(fields=["status", "sent_at"], name="notifrecord_status_sent_idx"),
            # быстрый подсчёт непрочитанных in-app уведомлений
            models.Index(fields=["recipient", "channel", "is_read"], name="notifrecord_inapp_unread_idx"),
        ]

    def __str__(self) -> str:
        """Возвращает строковое представление записи уведомления."""
        return f"NotificationRecord(recipient={self.recipient_id}, channel={self.channel}, sent_at={self.sent_at})"  # ty: ignore[unresolved-attribute]


class VkLinkToken(models.Model):
    """Одноразовый токен для привязки VK-аккаунта пользователя к системному аккаунту.

    Attributes:
        user: Пользователь.
        token: Токен.
        expires_at: Истекает.
        is_used: Использован.
        created_at: Создано.

    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="vk_link_tokens",
        verbose_name="Пользователь",
    )
    token = models.CharField(max_length=16, unique=True, verbose_name="Токен")
    expires_at = models.DateTimeField(verbose_name="Истекает")
    is_used = models.BooleanField(default=False, verbose_name="Использован")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Создано")

    class Meta:
        """Метаданные модели одноразового VK-токена."""

        verbose_name = "VK-токен привязки"
        verbose_name_plural = "VK-токены привязки"
        indexes: ClassVar = [
            # поиск по токену при обработке входящего VK-сообщения
            models.Index(fields=["token", "is_used", "expires_at"], name="vklinktoken_lookup_idx"),
        ]

    def __str__(self) -> str:
        """Возвращает строковое представление токена."""
        return f"VkLinkToken(user={self.user_id}, token={self.token})"  # ty: ignore[unresolved-attribute]


class AdaptiveReminder(models.Model):
    """Одно решение об отправке по расписанию в местный день пациента."""

    schedule = models.ForeignKey(NotificationSchedule, on_delete=models.CASCADE)
    local_date = models.DateField()
    hour = models.PositiveSmallIntegerField()
    strategy = models.CharField(max_length=20, choices=ReminderStrategy.choices)
    dispatched_at = models.DateTimeField(auto_now_add=True)
    sent = models.BooleanField(default=False)

    class Meta:
        """Ограничение на повторную отправку при параллельной обработке."""

        constraints = (models.UniqueConstraint(fields=("schedule", "local_date"), name="unique_adaptive_reminder_day"),)

    def __str__(self) -> str:
        """Возвращает дату и выбранный час отправки."""
        return f"{self.local_date} / {self.hour:02d}:00"
