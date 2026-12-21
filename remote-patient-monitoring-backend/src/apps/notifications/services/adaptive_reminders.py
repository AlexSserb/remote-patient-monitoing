"""Планирование адаптивного напоминания и оценка отклика в дневнике."""

from collections import defaultdict
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING

from apps.diagnoses.models import DiaryEntry
from apps.diagnoses.repositories.diagnosis_repository import DiagnosisRepository
from apps.notifications.models import AdaptiveReminder, NotificationRecord, NotificationSchedule, ReminderStrategy
from core.discounted_ucb import SLOTS, select_heuristic_hour, select_hour

if TYPE_CHECKING:
    from datetime import date

HISTORY_DAYS = 180


def is_adaptive(schedule: NotificationSchedule) -> bool:
    """Проверить, что режим включён и получатель ведёт собственный дневник.

    Args:
        schedule: Расписание напоминаний.

    Returns:
        Результат проверки в виде булева значения.

    """
    return (
        schedule.strategy in (ReminderStrategy.DISCOUNTED_UCB, ReminderStrategy.HEURISTIC)
        and schedule.patient.pk == schedule.recipient.pk
        and bool(schedule.times)
    )


def get_due_hour(schedule: NotificationSchedule, local_now: datetime) -> int | None:
    """Вернуть выбранный час, если наступило время первой отправки за день.

    Args:
        schedule: Расписание напоминаний.
        local_now: Текущее время в часовом поясе получателя.

    Returns:
        Найденный объект либо None при отсутствии результата.

    """
    if local_now.hour not in SLOTS or local_now.minute != 0 or local_now.weekday() not in schedule.days_of_week:
        return None

    today = local_now.date()
    history = AdaptiveReminder.objects.filter(schedule=schedule, local_date__gte=today - timedelta(days=HISTORY_DAYS))
    if history.filter(local_date=today).exists():
        return None

    previous = list(history.filter(sent=True, local_date__lt=today, strategy=schedule.strategy).order_by("local_date"))
    observations = _observations(schedule, previous, local_now) if previous else []
    preferred = sum(value.hour + value.minute / 60 for value in schedule.times) / len(schedule.times)
    select = select_heuristic_hour if schedule.strategy == ReminderStrategy.HEURISTIC else select_hour
    hour = select(preferred, observations)
    return hour if hour == local_now.hour else None


def _observations(
    schedule: NotificationSchedule,
    history: list[AdaptiveReminder],
    local_now: datetime,
) -> list[tuple[int, float]]:
    """Оценить открытие и заполнение дневника до конца каждого местного дня."""
    tz = local_now.tzinfo
    start = history[0].dispatched_at
    end = datetime.combine(local_now.date(), time.min, tzinfo=tz)
    metric_ids = set(DiagnosisRepository().get_diary_fields(schedule.patient).values_list("pk", flat=True))
    opened_by_day: dict[date, list[datetime]] = defaultdict(list)
    for sent, opened in NotificationRecord.objects.filter(
        schedule=schedule,
        sent_at__gte=start,
        sent_at__lt=end,
        opened_at__gte=start,
        opened_at__lt=end,
    ).values_list("sent_at", "opened_at"):
        day = sent.astimezone(tz).date()
        if opened.astimezone(tz).date() == day:
            opened_by_day[day].append(sent)

    entries_by_day: dict[date, list[DiaryEntry]] = defaultdict(list)
    for entry in (
        DiaryEntry.objects.filter(
            patient=schedule.patient,
            author=schedule.recipient,
            created_at__gte=start,
            created_at__lt=end,
        )
        .prefetch_related("values")
        .order_by("created_at", "pk")
    ):
        entries_by_day[entry.created_at.astimezone(tz).date()].append(entry)

    observations = []
    for reminder in history:
        day = reminder.local_date
        opened = any(sent >= reminder.dispatched_at for sent in opened_by_day[day])
        entry = next((entry for entry in entries_by_day[day] if entry.created_at >= reminder.dispatched_at), None)
        observations.append((reminder.hour, 0.2 * opened + _diary_reward(entry, metric_ids)))
    return observations


def _diary_reward(entry: DiaryEntry | None, metric_ids: set[int]) -> float:
    """Учесть наличие записи и долю заполненных полей."""
    if entry is None:
        return 0.0
    filled = {
        value.metric_id
        for value in entry.values.all()  # ty: ignore[unresolved-attribute]
        if value.value_number is not None or value.value_boolean is not None or value.value_text.strip()
    }
    ratio = len(filled & metric_ids) / len(metric_ids) if metric_ids else 0.0
    return 0.3 + 0.5 * ratio
