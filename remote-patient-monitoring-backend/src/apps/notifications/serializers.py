"""Сериализаторы системы уведомлений."""

from __future__ import annotations

from typing import ClassVar

from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.notifications.models import NotificationRecord, NotificationSchedule, ReminderStrategy

UserModel = get_user_model()


class RecipientBriefSerializer(serializers.ModelSerializer):
    """Краткое представление получателя уведомления для вложенных ответов."""

    class Meta:
        """Метаданные сериализатора."""

        model = UserModel
        fields: ClassVar[list[str]] = ["id", "first_name", "last_name", "role"]


class NotificationScheduleSerializer(serializers.ModelSerializer):
    """Расписание уведомлений с вложенными данными получателя для чтения."""

    recipient = RecipientBriefSerializer(read_only=True)
    days_of_week = serializers.ListField(child=serializers.IntegerField(), read_only=True)
    times = serializers.ListField(
        child=serializers.TimeField(format="%H:%M"),
        read_only=True,
    )

    class Meta:
        """Метаданные сериализатора."""

        model = NotificationSchedule
        fields: ClassVar[list[str]] = [
            "id",
            "recipient",
            "days_of_week",
            "times",
            "strategy",
            "is_enabled",
            "updated_at",
        ]


class NotificationScheduleCreateSerializer(serializers.Serializer):
    """Сериализатор создания расписания уведомлений: проверяет пациента и параметры расписания."""

    patient_id = serializers.IntegerField()
    recipient_id = serializers.IntegerField(required=False)
    days_of_week = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6),
        allow_empty=True,
    )
    times = serializers.ListField(
        child=serializers.TimeField(format="%H:%M", input_formats=["%H:%M", "%H:%M:%S"]),
        allow_empty=True,
    )
    is_enabled = serializers.BooleanField(default=True)
    strategy = serializers.ChoiceField(choices=ReminderStrategy.choices, required=False)

    def validate_patient_id(self, value: int) -> int:
        """Проверяет существование пользователя с ролью пациента.

        Args:
            value: Значение поля или метрики, которое нужно проверить.

        Returns:
            Проверенный идентификатор пациента.

        Raises:
            serializers.ValidationError: Пользователь с указанным идентификатором и ролью пациента отсутствует.

        """
        from apps.users.models import Role  # noqa: PLC0415

        if not UserModel.objects.filter(pk=value, role=Role.PATIENT).exists():
            msg = "Patient not found."
            raise serializers.ValidationError(msg)
        return value


class PushSubscriptionKeysSerializer(serializers.Serializer):
    """Криптографические ключи push-подписки браузера (P-256 DH и auth-секрет)."""

    p_256dh = serializers.CharField()
    auth = serializers.CharField()

    def to_internal_value(self, data: dict) -> dict:
        """Нормализует p_256dh обратно в p256dh, ожидаемый pywebpush.

        Args:
            data: Подготовленные данные операции.

        Returns:
            Словарь с результатом операции.

        """
        result = super().to_internal_value(data)
        result["p256dh"] = result.pop("p_256dh")
        return result


class PushSubscriptionSerializer(serializers.Serializer):
    """Push-подписка браузера для хранения в NotificationChannelConfig."""

    endpoint = serializers.URLField()
    keys = PushSubscriptionKeysSerializer()


class NotificationSubscriptionStatusSerializer(serializers.Serializer):
    """Состояние подписки на канал уведомлений."""

    is_active = serializers.BooleanField()


class InAppNotificationSerializer(serializers.ModelSerializer):
    """In-app уведомление для отображения в ленте колокольчика на фронтенде."""

    title = serializers.SerializerMethodField()
    body = serializers.SerializerMethodField()

    class Meta:
        """Метаданные сериализатора."""

        model = NotificationRecord
        fields: ClassVar[list[str]] = ["id", "title", "body", "is_read", "sent_at"]

    def get_title(self, obj: NotificationRecord) -> str:
        """Извлекает заголовок уведомления из поля metadata.

        Args:
            obj: Объект, переданный Django для обработки.

        Returns:
            Строка с результатом операции.

        """
        return str(obj.metadata.get("title", ""))

    def get_body(self, obj: NotificationRecord) -> str:
        """Извлекает текст уведомления из поля metadata.

        Args:
            obj: Объект, переданный Django для обработки.

        Returns:
            Строка с результатом операции.

        """
        return str(obj.metadata.get("body", ""))


class InAppNotificationListSerializer(serializers.Serializer):
    """Пагинированный ответ со списком in-app уведомлений и счётчиком непрочитанных."""

    results = InAppNotificationSerializer(many=True)
    count = serializers.IntegerField()
    unread_count = serializers.IntegerField()
    has_more = serializers.BooleanField()


class NotificationScheduleUpdateSerializer(serializers.Serializer):
    """Сериализатор обновления расписания: дни недели, время и признак активности."""

    days_of_week = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6),
        required=False,
        allow_empty=True,
    )
    times = serializers.ListField(
        child=serializers.TimeField(format="%H:%M", input_formats=["%H:%M", "%H:%M:%S"]),
        required=False,
        allow_empty=True,
    )
    is_enabled = serializers.BooleanField(required=False)
    strategy = serializers.ChoiceField(choices=ReminderStrategy.choices, required=False)
