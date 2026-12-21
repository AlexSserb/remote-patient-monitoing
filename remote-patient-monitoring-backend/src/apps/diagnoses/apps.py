"""Конфигурация приложения диагнозов и дневников пациентов."""

from __future__ import annotations

from django.apps import AppConfig


class DiagnosesConfig(AppConfig):
    """Конфигурация приложения diagnoses — диагнозы, метрики и дневники пациентов."""

    name = "apps.diagnoses"
    verbose_name = "Диагнозы"

    def ready(self) -> None:
        """Подключает обработчики сигналов при старте приложения."""
        import apps.diagnoses.signals  # noqa: F401, PLC0415
