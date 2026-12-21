"""Модели диагнозов, метрик и дневников пациентов."""

from __future__ import annotations

from typing import ClassVar

from django.conf import settings
from django.db import models

from apps.users.models import Role


class MetricType(models.TextChoices):
    """Типы значений метрики для дневниковых записей."""

    NUMBER = "number", "Число"
    BOOLEAN = "boolean", "Да/Нет"
    TEXT = "text", "Текст"


class Diagnosis(models.Model):
    """Медицинский диагноз, используемый для группировки метрик наблюдения.

    Attributes:
        name: Название.
        code: Код (МКБ).
        description: Описание.

    """

    name = models.CharField(max_length=255, verbose_name="Название")
    code = models.CharField(max_length=50, unique=True, verbose_name="Код (МКБ)")
    description = models.TextField(blank=True, verbose_name="Описание")

    class Meta:
        """Метаданные модели диагноза."""

        verbose_name = "Диагноз"
        verbose_name_plural = "Диагнозы"

    def __str__(self) -> str:
        """Возвращает строковое представление диагноза в виде кода и названия."""
        return f"{self.code} — {self.name}"


class PatientDiagnosis(models.Model):
    """Назначение диагноза конкретному пациенту лечащим врачом.

    Attributes:
        patient: Пациент.
        diagnosis: Диагноз.
        assigned_by: Назначил.
        created_at: Дата назначения.

    """

    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="diagnoses",
        limit_choices_to={"role": Role.PATIENT},
        verbose_name="Пациент",
    )
    diagnosis = models.ForeignKey(
        Diagnosis,
        on_delete=models.CASCADE,
        related_name="patient_diagnoses",
        verbose_name="Диагноз",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="assigned_diagnoses",
        limit_choices_to={"role": Role.DOCTOR},
        verbose_name="Назначил",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Дата назначения")

    class Meta:
        """Метаданные модели назначения диагноза."""

        verbose_name = "Диагноз пациента"
        verbose_name_plural = "Диагнозы пациентов"
        unique_together = ("patient", "diagnosis")

    def __str__(self) -> str:
        """Возвращает строковое представление назначения диагноза."""
        return f"{self.patient} — {self.diagnosis}"


class Metric(models.Model):
    """Показатель здоровья, отслеживаемый в дневнике пациента.

    Attributes:
        name: Название.
        code: Код.
        unit: Единица измерения.
        type: Тип значения.

    """

    name = models.CharField(max_length=255, verbose_name="Название")
    code = models.CharField(max_length=50, unique=True, verbose_name="Код")
    unit = models.CharField(max_length=50, blank=True, verbose_name="Единица измерения")
    type = models.CharField(
        max_length=50,
        choices=MetricType.choices,
        verbose_name="Тип значения",
    )

    class Meta:
        """Метаданные модели метрики."""

        verbose_name = "Метрика"
        verbose_name_plural = "Метрики"

    def __str__(self) -> str:
        """Возвращает строковое представление метрики."""
        return f"{self.name} ({self.unit})" if self.unit else self.name


class DiagnosisMetric(models.Model):
    """Привязка метрики к диагнозу с параметрами допустимых значений.

    Attributes:
        diagnosis: Диагноз.
        metric: Метрика.
        is_required: Обязательная.
        min_value: Минимум.
        max_value: Максимум.

    """

    diagnosis = models.ForeignKey(
        Diagnosis,
        on_delete=models.CASCADE,
        related_name="metrics",
        verbose_name="Диагноз",
    )
    metric = models.ForeignKey(
        Metric,
        on_delete=models.CASCADE,
        related_name="diagnosis_metrics",
        verbose_name="Метрика",
    )
    is_required = models.BooleanField(default=False, verbose_name="Обязательная")
    min_value = models.FloatField(null=True, blank=True, verbose_name="Минимум")
    max_value = models.FloatField(null=True, blank=True, verbose_name="Максимум")

    class Meta:
        """Метаданные модели привязки метрики к диагнозу."""

        verbose_name = "Метрика диагноза"
        verbose_name_plural = "Метрики диагнозов"
        unique_together = ("diagnosis", "metric")

    def __str__(self) -> str:
        """Возвращает строковое представление привязки метрики к диагнозу."""
        return f"{self.diagnosis.code} / {self.metric.code}"


class DiaryEntry(models.Model):
    """Запись в дневнике самонаблюдения пациента за один момент времени.

    Attributes:
        patient: Пациент.
        author: Автор.
        created_at: Дата записи.
        measured_at: Время измерения.

    """

    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="diary_entries",
        limit_choices_to={"role": Role.PATIENT},
        verbose_name="Пациент",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="authored_diary_entries",
        verbose_name="Автор",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Дата записи")
    measured_at = models.DateTimeField(null=True, blank=True, verbose_name="Время измерения")

    class Meta:
        """Метаданные модели записи дневника."""

        verbose_name = "Запись дневника"
        verbose_name_plural = "Записи дневника"
        ordering: ClassVar = ["-created_at"]
        indexes: ClassVar = [
            # основной паттерн запроса: все записи пациента в хронологии
            models.Index(fields=["patient", "-created_at"], name="diaryentry_patient_date_idx"),
        ]

    def __str__(self) -> str:
        """Возвращает строковое представление записи дневника."""
        return f"DiaryEntry(patient={self.patient_id}, created_at={self.created_at})"  # ty: ignore[unresolved-attribute]


class DiaryEntryValue(models.Model):
    """Значение конкретной метрики в рамках одной дневниковой записи.

    Attributes:
        entry: Запись.
        metric: Метрика.
        value_number: Числовое значение.
        value_text: Текстовое значение.
        value_boolean: Булево значение.

    """

    entry = models.ForeignKey(
        DiaryEntry,
        on_delete=models.CASCADE,
        related_name="values",
        verbose_name="Запись",
    )
    metric = models.ForeignKey(
        Metric,
        on_delete=models.CASCADE,
        related_name="diary_values",
        verbose_name="Метрика",
    )
    value_number = models.FloatField(null=True, blank=True, verbose_name="Числовое значение")
    value_text = models.TextField(blank=True, verbose_name="Текстовое значение")
    value_boolean = models.BooleanField(null=True, blank=True, verbose_name="Булево значение")

    class Meta:
        """Метаданные модели значения метрики в дневнике."""

        verbose_name = "Значение метрики"
        verbose_name_plural = "Значения метрик"
        unique_together = ("entry", "metric")

    def __str__(self) -> str:
        """Возвращает строковое представление значения метрики."""
        return f"DiaryEntryValue(entry={self.entry_id}, metric={self.metric.code})"  # ty: ignore[unresolved-attribute]


class PatientStreak(models.Model):
    """Серия подряд идущих дней с записью в дневнике состояния пациента.

    Attributes:
        patient: Пациент.
        current_streak: Текущая серия.
        max_streak: Максимальная серия.
        last_entry_date: Дата последней записи.

    """

    patient = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="streak",
        limit_choices_to={"role": Role.PATIENT},
        verbose_name="Пациент",
    )
    current_streak = models.PositiveIntegerField(default=0, verbose_name="Текущая серия")
    max_streak = models.PositiveIntegerField(default=0, verbose_name="Максимальная серия")
    last_entry_date = models.DateField(null=True, blank=True, verbose_name="Дата последней записи")

    class Meta:
        """Метаданные модели серии пациента."""

        verbose_name = "Серия пациента"
        verbose_name_plural = "Серии пациентов"

    def __str__(self) -> str:
        """Возвращает строковое представление серии пациента."""
        return f"PatientStreak(patient={self.patient_id}, current={self.current_streak})"  # ty: ignore[unresolved-attribute]
