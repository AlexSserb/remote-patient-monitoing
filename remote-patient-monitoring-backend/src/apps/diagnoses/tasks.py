"""Задачи Celery приложения diagnoses."""

from __future__ import annotations

import logging

from celery import shared_task

from apps.diagnoses.services.streak_service import StreakService

logger = logging.getLogger(__name__)


@shared_task
def reset_expired_streaks() -> None:
    """Сбрасывает серии пациентов, не заполнявших дневник более одного дня."""
    StreakService().reset_expired_streaks()
