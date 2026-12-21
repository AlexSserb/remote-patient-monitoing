"""Сигналы приложения diagnoses."""

from __future__ import annotations

import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.diagnoses.models import DiaryEntry
from apps.diagnoses.services.streak_service import StreakService

logger = logging.getLogger(__name__)


@receiver(post_save, sender=DiaryEntry)
def update_streak_on_diary_entry(
    sender: type[DiaryEntry],  # noqa: ARG001
    instance: DiaryEntry,
    created: bool,  # noqa: FBT001
    **_kwargs: object,
) -> None:
    """Обновляет серию пациента при создании новой записи в дневнике.

    Args:
        sender: Класс модели записи дневника.
        instance: Сохранённый экземпляр модели.
        created: Признак создания нового экземпляра.
        **_kwargs: Дополнительные аргументы сигнала Django.

    """
    if not created:
        return

    StreakService().update_streak(instance.patient, instance.created_at)
