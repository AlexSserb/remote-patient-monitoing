"""Проверки выбора времени и защиты от повторной отправки D-UCB."""

from datetime import UTC, datetime, time, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

from apps.notifications.models import AdaptiveReminder, NotificationSchedule
from apps.notifications.services.adaptive_reminders import get_due_hour
from apps.notifications.services.notification_dispatch_service import NotificationDispatchService
from apps.users.models import User
from core.discounted_ucb import select_hour


def test_ducb_updates_choice() -> None:
    """После отрицательных откликов предпочтительный час меняется."""
    assert select_hour(12, []) == 12
    assert select_hour(12, [(12, 0.0)] * 8) == 11
    assert select_hour(12, [(12, 1.0)] * 8) == 12


@pytest.mark.django_db
def test_dispatches_at_preferred_hour_once(user: User) -> None:
    """Сканер и воркер используют одно местное время и одно решение в день."""
    user.timezone = "Asia/Bangkok"
    user.save(update_fields=["timezone"])
    schedule = NotificationSchedule.objects.create(
        recipient=user,
        patient=user,
        times=[time(12, 15)],
        days_of_week=[0],
        is_enabled=True,
        strategy="discounted_ucb",
    )
    scanned = datetime(2026, 12, 21, 5, tzinfo=UTC)
    service = NotificationDispatchService()
    assert service.get_due_schedule_ids(scanned) == [schedule.pk]
    with (
        patch("apps.notifications.services.notification_dispatch_service.timezone.now", return_value=scanned),
        patch("apps.notifications.services.notification_dispatch_service.get_channel_layer", return_value=None),
    ):
        assert len(service.send_for_schedule(schedule.pk, scanned)) == 1
        assert service.send_for_schedule(schedule.pk, scanned) == []
    assert AdaptiveReminder.objects.get(schedule=schedule).sent
    assert service.get_due_schedule_ids(scanned) == []


@pytest.mark.django_db
def test_demo_schedule() -> None:
    """Контрольный расчёт времени на демонстрационных данных."""
    from django.core.management import call_command  # noqa: PLC0415

    call_command("loaddata", "fixtures/seed_data.json", verbosity=0)
    now = datetime(2026, 12, 21, 12, tzinfo=ZoneInfo("Europe/Moscow")).astimezone(UTC)
    assert NotificationDispatchService().get_due_schedule_ids(now) == [1]


@pytest.mark.django_db
def test_ignored_reminder_changes_the_next_hour(user: User) -> None:
    """История из PostgreSQL меняет час, когда отклика на предыдущую отправку нет."""
    schedule = NotificationSchedule.objects.create(
        recipient=user,
        patient=user,
        times=[time(12)],
        days_of_week=list(range(7)),
        strategy="discounted_ucb",
        is_enabled=True,
    )
    now = datetime(2026, 12, 21, 11, tzinfo=ZoneInfo("Europe/Moscow"))
    for days_ago in range(1, 9):
        previous = now - timedelta(days=days_ago)
        reminder = AdaptiveReminder.objects.create(
            schedule=schedule,
            local_date=previous.date(),
            strategy="discounted_ucb",
            hour=12,
            sent=True,
        )
        AdaptiveReminder.objects.filter(pk=reminder.pk).update(dispatched_at=previous.replace(hour=12))
    assert NotificationDispatchService().get_due_schedule_ids(now) == [schedule.pk]


def test_heuristic_shifts_after_seven_low_rewards() -> None:
    """Эвристическая стратегия меняет час после полного окна слабого отклика."""
    from core.discounted_ucb import select_heuristic_hour  # noqa: PLC0415

    assert select_heuristic_hour(12, [(12, 0.0)] * 7) == 13



@pytest.mark.django_db
def test_adaptive_history_includes_day_180_but_excludes_day_181(user: User) -> None:
    """Граница истории в 180 местных дней включается в расчёт."""
    now = datetime(2026, 12, 21, 12, tzinfo=ZoneInfo("Europe/Moscow"))
    schedule = NotificationSchedule.objects.create(
        recipient=user,
        patient=user,
        times=[time(12)],
        days_of_week=[now.weekday()],
        strategy="discounted_ucb",
        is_enabled=True,
    )
    for days_ago, hour in [(180, 12), (181, 13)]:
        dispatched_at = (now - timedelta(days=days_ago)).replace(hour=hour)
        reminder = AdaptiveReminder.objects.create(
            schedule=schedule,
            local_date=dispatched_at.date(),
            strategy=schedule.strategy,
            hour=hour,
            sent=True,
        )
        AdaptiveReminder.objects.filter(pk=reminder.pk).update(dispatched_at=dispatched_at)

    with patch("apps.notifications.services.adaptive_reminders.select_hour", return_value=12) as select:
        assert get_due_hour(schedule, now) == 12

    select.assert_called_once_with(12.0, [(12, 0.0)])
