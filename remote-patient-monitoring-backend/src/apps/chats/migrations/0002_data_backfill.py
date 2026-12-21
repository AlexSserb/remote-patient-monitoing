"""Дата-миграция: создание чатов для всех существующих связей доктор-пациент и опекун-пациент."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from django.db import migrations

if TYPE_CHECKING:
    from django.apps.registry import Apps
    from django.db.backends.base.schema import BaseDatabaseSchemaEditor

    from apps.chats.models import Chat
    from apps.users.models import CaregiverPatient, DoctorPatient, User


def _get_or_create_direct_chat(Chat: type[Chat], user_a: User, user_b: User, patient: User) -> None:
    """Создаёт чат между двумя пользователями в контексте пациента, если он ещё не существует."""
    from django.db.models import Count

    existing = (
        Chat.objects.filter(participants=user_a)
        .filter(participants=user_b)
        .filter(patient=patient)
        .annotate(n=Count("participants"))
        .filter(n=2)
        .first()
    )
    if existing:
        return
    chat = Chat.objects.create(patient=patient)
    chat.participants.add(user_a, user_b)


def create_chats(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    """Создаёт чаты для всех существующих связей доктор-пациент и опекун-пациент."""
    Chat = cast("type[Chat]", apps.get_model("chats", "Chat"))
    DoctorPatient = cast("type[DoctorPatient]", apps.get_model("users", "DoctorPatient"))
    CaregiverPatient = cast("type[CaregiverPatient]", apps.get_model("users", "CaregiverPatient"))

    # Чаты доктор ↔ пациент и доктор ↔ опекуны пациента
    for dp in DoctorPatient.objects.select_related("doctor", "patient"):
        _get_or_create_direct_chat(Chat, dp.doctor, dp.patient, dp.patient)
        for cp in CaregiverPatient.objects.filter(patient=dp.patient).select_related("caregiver"):
            _get_or_create_direct_chat(Chat, dp.doctor, cp.caregiver, dp.patient)

    # Чаты опекун ↔ пациент, опекун ↔ доктора и опекун ↔ другие опекуны
    for cp in CaregiverPatient.objects.select_related("caregiver", "patient"):
        _get_or_create_direct_chat(Chat, cp.caregiver, cp.patient, cp.patient)
        for dp in DoctorPatient.objects.filter(patient=cp.patient).select_related("doctor"):
            _get_or_create_direct_chat(Chat, cp.caregiver, dp.doctor, cp.patient)
        for other_cp in (
            CaregiverPatient.objects.filter(patient=cp.patient)
            .exclude(caregiver=cp.caregiver)
            .select_related("caregiver")
        ):
            _get_or_create_direct_chat(Chat, cp.caregiver, other_cp.caregiver, cp.patient)


def delete_chats(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    """Удаляет все чаты (откат миграции)."""
    Chat = cast("type[Chat]", apps.get_model("chats", "Chat"))
    Chat.objects.all().delete()


class Migration(migrations.Migration):
    """Дата-миграция для создания чатов по существующим связям."""

    dependencies = [
        ("chats", "0001_initial"),
        ("users", "0002_add_doctor_patient_caregiver_patient"),
    ]

    operations = [
        migrations.RunPython(create_chats, reverse_code=delete_chats),
    ]
