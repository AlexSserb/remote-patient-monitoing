"""Сервис управления серией последовательных дней ведения дневника."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from django.db import transaction

from apps.diagnoses.models import PatientStreak

if TYPE_CHECKING:
    from apps.users.models import User

logger = logging.getLogger(__name__)


class StreakService:
    """Сервис для обновления и сброса серий последовательных дней ведения дневника."""

    def update_streak(self, patient: User, entry_created_at: datetime) -> PatientStreak:
        """Обновляет серию пациента после создания записи в дневнике.

        Args:
            patient: Пациент, к которому относится операция.
            entry_created_at: Момент создания записи дневника.

        Returns:
            Сохранённая серия пациента.

        """
        patient_tz = ZoneInfo(patient.timezone)
        entry_date = entry_created_at.astimezone(patient_tz).date()

        # Повторная запись за уже учтенный день не меняет серию и не требует блокировки.
        existing = PatientStreak.objects.filter(patient=patient, last_entry_date=entry_date).first()
        if existing is not None:
            return existing

        with transaction.atomic():
            streak, _ = PatientStreak.objects.select_for_update().get_or_create(patient=patient)

            if streak.last_entry_date is None:
                streak.current_streak = 1
            elif entry_date == streak.last_entry_date:
                return streak
            elif (entry_date - streak.last_entry_date).days == 1:
                streak.current_streak += 1
            else:
                streak.current_streak = 1

            streak.last_entry_date = entry_date
            streak.max_streak = max(streak.max_streak, streak.current_streak)
            streak.save()

        logger.debug(
            "Streak updated for patient %d: current=%d, max=%d",
            patient.pk,
            streak.current_streak,
            streak.max_streak,
        )
        return streak

    def reset_expired_streaks(self) -> int:
        """Сбрасывает серии пациентов, не заполнявших дневник более одного дня.

        Returns:
            Количество сброшенных серий.

        """
        active_streaks = PatientStreak.objects.filter(current_streak__gt=0).select_related("patient")

        ids_to_reset = []
        for streak in active_streaks:
            patient_tz = ZoneInfo(streak.patient.timezone)
            today_local = datetime.now(tz=patient_tz).date()
            # серия считается живой, пока пациент не пропустил вчерашний и сегодняшний день
            if streak.last_entry_date is not None and (today_local - streak.last_entry_date).days > 1:
                ids_to_reset.append(streak.pk)

        if not ids_to_reset:
            return 0

        count = PatientStreak.objects.filter(pk__in=ids_to_reset).update(current_streak=0)
        logger.info("reset_expired_streaks: reset %d streak(s)", count)
        return count
