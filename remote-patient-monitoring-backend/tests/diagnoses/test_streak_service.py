"""Тесты сервиса управления серией последовательных дней ведения дневника."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from apps.diagnoses.models import DiaryEntry, PatientStreak
from apps.diagnoses.services.streak_service import StreakService
from apps.users.models import User

# ---------------------------------------------------------------------------
# update_streak
# ---------------------------------------------------------------------------


class TestUpdateStreak:
    """Тесты метода StreakService.update_streak."""

    def test_first_entry_creates_streak(self, patient: User) -> None:
        """Первая запись создаёт страйк с current=1, max=1."""
        now = timezone.localtime()
        StreakService().update_streak(patient, now)
        streak = PatientStreak.objects.get(patient=patient)
        assert streak.current_streak == 1
        assert streak.max_streak == 1
        assert streak.last_entry_date == now.date()

    def test_same_day_entry_does_not_change_streak(self, patient: User) -> None:
        """Повторный вызов в тот же день не меняет страйк."""
        now = timezone.localtime().replace(hour=10)
        service = StreakService()
        service.update_streak(patient, now)
        service.update_streak(patient, now + timedelta(hours=2))
        assert PatientStreak.objects.get(patient=patient).current_streak == 1

    def test_next_day_entry_increments_streak(self, patient: User) -> None:
        """Запись на следующий день увеличивает current_streak."""
        now = timezone.localtime()
        service = StreakService()
        service.update_streak(patient, now - timedelta(days=1))
        service.update_streak(patient, now)
        streak = PatientStreak.objects.get(patient=patient)
        assert streak.current_streak == 2
        assert streak.max_streak == 2

    def test_gap_resets_current_streak(self, patient: User) -> None:
        """Пропуск двух и более дней сбрасывает current_streak до 1."""
        now = timezone.localtime()
        service = StreakService()
        service.update_streak(patient, now - timedelta(days=3))
        service.update_streak(patient, now - timedelta(days=2))
        # пропуск вчера → сброс
        service.update_streak(patient, now)
        assert PatientStreak.objects.get(patient=patient).current_streak == 1

    def test_max_streak_preserved_after_reset(self, patient: User) -> None:
        """max_streak не уменьшается при сбросе current_streak."""
        now = timezone.localtime()
        service = StreakService()
        for days_ago in (4, 3, 2):
            service.update_streak(patient, now - timedelta(days=days_ago))
        # пропуск вчера — сброс
        service.update_streak(patient, now)
        streak = PatientStreak.objects.get(patient=patient)
        assert streak.current_streak == 1
        assert streak.max_streak == 3

    def test_streaks_isolated_between_patients(self, patient: User, patient2: User) -> None:
        """Страйки разных пациентов не влияют друг на друга."""
        now = timezone.localtime()
        service = StreakService()
        service.update_streak(patient, now - timedelta(days=1))
        service.update_streak(patient, now)
        service.update_streak(patient2, now)
        assert PatientStreak.objects.get(patient=patient).current_streak == 2
        assert PatientStreak.objects.get(patient=patient2).current_streak == 1

    def test_streak_updates_max_on_new_record(self, patient: User) -> None:
        """max_streak обновляется, когда current_streak превышает предыдущий максимум."""
        now = timezone.localtime()
        service = StreakService()
        for days_ago in (4, 3, 2, 1):
            service.update_streak(patient, now - timedelta(days=days_ago))
        service.update_streak(patient, now)
        streak = PatientStreak.objects.get(patient=patient)
        assert streak.current_streak == 5
        assert streak.max_streak == 5


# ---------------------------------------------------------------------------
# reset_expired_streaks
# ---------------------------------------------------------------------------


class TestResetExpiredStreaks:
    """Тесты метода StreakService.reset_expired_streaks."""

    def test_resets_streak_with_gap_more_than_one_day(self, patient: User) -> None:
        """Страйк сбрасывается, если последняя запись была более одного дня назад."""
        PatientStreak.objects.create(
            patient=patient,
            current_streak=5,
            max_streak=5,
            last_entry_date=(timezone.localtime() - timedelta(days=3)).date(),
        )
        StreakService().reset_expired_streaks()
        streak = PatientStreak.objects.get(patient=patient)
        assert streak.current_streak == 0
        # максимум не меняется при сбросе
        assert streak.max_streak == 5

    def test_does_not_reset_streak_with_entry_yesterday(self, patient: User) -> None:
        """Страйк не сбрасывается, если последняя запись была вчера."""
        PatientStreak.objects.create(
            patient=patient,
            current_streak=3,
            max_streak=3,
            last_entry_date=(timezone.localtime() - timedelta(days=1)).date(),
        )
        StreakService().reset_expired_streaks()
        assert PatientStreak.objects.get(patient=patient).current_streak == 3

    def test_does_not_reset_streak_with_entry_today(self, patient: User) -> None:
        """Страйк не сбрасывается, если последняя запись была сегодня."""
        PatientStreak.objects.create(
            patient=patient,
            current_streak=7,
            max_streak=7,
            last_entry_date=timezone.localtime().date(),
        )
        StreakService().reset_expired_streaks()
        assert PatientStreak.objects.get(patient=patient).current_streak == 7

    def test_returns_count_of_reset_streaks(self, patient: User, patient2: User) -> None:
        """Метод возвращает количество сброшенных страйков."""
        stale_date = (timezone.localtime() - timedelta(days=5)).date()
        PatientStreak.objects.create(patient=patient, current_streak=3, max_streak=3, last_entry_date=stale_date)
        PatientStreak.objects.create(patient=patient2, current_streak=2, max_streak=2, last_entry_date=stale_date)
        count = StreakService().reset_expired_streaks()
        assert count == 2

    def test_does_not_reset_already_zero_streak(self, patient: User) -> None:
        """Уже сброшенный страйк не попадает в выборку и не учитывается в счётчике."""
        PatientStreak.objects.create(
            patient=patient,
            current_streak=0,
            max_streak=5,
            last_entry_date=(timezone.localtime() - timedelta(days=10)).date(),
        )
        count = StreakService().reset_expired_streaks()
        assert count == 0

    def test_resets_only_expired_among_multiple(self, patient: User, patient2: User) -> None:
        """Сбрасываются только просроченные страйки, активные остаются нетронутыми."""
        now = timezone.localtime()
        PatientStreak.objects.create(
            patient=patient,
            current_streak=4,
            max_streak=4,
            last_entry_date=(now - timedelta(days=3)).date(),
        )
        PatientStreak.objects.create(
            patient=patient2,
            current_streak=2,
            max_streak=2,
            last_entry_date=(now - timedelta(days=1)).date(),
        )
        StreakService().reset_expired_streaks()
        assert PatientStreak.objects.get(patient=patient).current_streak == 0
        assert PatientStreak.objects.get(patient=patient2).current_streak == 2


# ---------------------------------------------------------------------------
# Интеграционные тесты: сигнал → страйк
# ---------------------------------------------------------------------------


class TestSignalIntegration:
    """Интеграционные тесты: создание DiaryEntry обновляет PatientStreak."""

    def test_diary_entry_create_creates_streak(self, patient: User) -> None:
        """Создание DiaryEntry автоматически создаёт PatientStreak через сигнал."""
        DiaryEntry.objects.create(patient=patient)
        assert PatientStreak.objects.filter(patient=patient).exists()
        assert PatientStreak.objects.get(patient=patient).current_streak == 1

    def test_diary_entry_update_does_not_affect_streak(self, patient: User) -> None:
        """Сохранение существующей DiaryEntry не изменяет страйк."""
        entry = DiaryEntry.objects.create(patient=patient)
        streak_before = PatientStreak.objects.get(patient=patient).current_streak
        entry.save()
        assert PatientStreak.objects.get(patient=patient).current_streak == streak_before


# ---------------------------------------------------------------------------
# Тесты с готовыми фикстурами
# ---------------------------------------------------------------------------


class TestFixtures:
    """Проверяет согласованность фикстурных данных пациентов со страйками."""

    def test_patient_with_streak_has_three_entries(self, patient_with_streak: User) -> None:
        """Пациент из фикстуры patient_with_streak имеет 3 записи в дневнике."""
        assert DiaryEntry.objects.filter(patient=patient_with_streak).count() == 3

    def test_patient_with_streak_has_correct_streak(self, patient_with_streak: User) -> None:
        """Страйк пациента из фикстуры patient_with_streak равен 3."""
        streak = PatientStreak.objects.get(patient=patient_with_streak)
        assert streak.current_streak == 3
        assert streak.max_streak == 3

    def test_patient2_with_streak_has_two_entries(self, patient2_with_streak: User) -> None:
        """Пациент из фикстуры patient2_with_streak имеет 2 записи в дневнике."""
        assert DiaryEntry.objects.filter(patient=patient2_with_streak).count() == 2

    def test_patient2_with_streak_has_correct_streak(self, patient2_with_streak: User) -> None:
        """Страйк пациента из фикстуры patient2_with_streak равен 2, последняя запись — вчера."""
        now = timezone.localtime()
        streak = PatientStreak.objects.get(patient=patient2_with_streak)
        assert streak.current_streak == 2
        assert streak.last_entry_date == (now - timedelta(days=1)).date()

    def test_streaks_of_both_fixture_patients_are_independent(
        self, patient_with_streak: User, patient2_with_streak: User
    ) -> None:
        """Страйки двух пациентов из фикстур не зависят друг от друга."""
        s1 = PatientStreak.objects.get(patient=patient_with_streak)
        s2 = PatientStreak.objects.get(patient=patient2_with_streak)
        assert s1.current_streak != s2.current_streak
