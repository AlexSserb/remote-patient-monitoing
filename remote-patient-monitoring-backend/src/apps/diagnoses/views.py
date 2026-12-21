"""Представления приложения diagnoses."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from django.db import transaction
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, renderer_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from apps.diagnoses.models import PatientStreak
from apps.diagnoses.serializers import (
    AnalyticsDataPointSerializer,
    AnalyticsMetricSerializer,
    AnalyticsQuerySerializer,
    AnalyticsResponseSerializer,
    DiagnosisShortSerializer,
    DiaryEntryCreateSerializer,
    DiaryEntryInfo,
    DiaryFieldSerializer,
    PatientStreakSerializer,
)
from apps.diagnoses.services import DiagnosisService
from config.permissions import IsDoctorOrCaregiver

if TYPE_CHECKING:
    from rest_framework.request import Request


@extend_schema(
    responses={
        200: DiagnosisShortSerializer(many=True),
        403: OpenApiResponse(description="Доступ запрещён — только для докторов и опекунов"),
    },
    summary="Список диагнозов",
    tags=["diagnoses"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated, IsDoctorOrCaregiver])
def list_diagnoses(request: Request) -> Response:
    """Возвращает все диагнозы системы для использования в фильтрах.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 со списком диагнозов.

    """
    diagnoses = DiagnosisService().list_diagnoses()
    return Response(DiagnosisShortSerializer(diagnoses, many=True).data, status=status.HTTP_200_OK)


@extend_schema(
    parameters=[
        OpenApiParameter(
            name="patient_id",
            type=int,
            location=OpenApiParameter.QUERY,
            description="ID пациента — обязателен для опекуна, игнорируется для пациента",
            required=False,
        ),
    ],
    responses={
        200: DiaryFieldSerializer(many=True),
        400: OpenApiResponse(description="Не передан patient_id (для опекуна)"),
        403: OpenApiResponse(description="Доступ запрещён или опекун не закреплён за пациентом"),
        404: OpenApiResponse(description="Пациент не найден"),
    },
    summary="Поля дневника для пациента",
    tags=["diagnoses"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def list_diary_fields(request: Request) -> Response:
    """Возвращает уникальные поля дневника, агрегированные по всем диагнозам пациента.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 с полями дневника, типами и ограничениями.

    """
    fields = DiagnosisService().get_diary_fields(request.user, request.query_params.get("patient_id"))
    return Response(DiaryFieldSerializer(fields, many=True).data, status=status.HTTP_200_OK)


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter(
                name="patient_id",
                type=int,
                location=OpenApiParameter.QUERY,
                description="ID пациента — обязателен для опекуна, игнорируется для пациента",
                required=False,
            ),
        ],
        responses={
            200: DiaryEntryInfo(many=True),
            400: OpenApiResponse(description="Не передан patient_id (для опекуна)"),
            403: OpenApiResponse(description="Доступ запрещён"),
        },
        summary="Список записей дневника",
        tags=["diagnoses"],
    ),
    create=extend_schema(
        parameters=[
            OpenApiParameter(
                name="patient_id",
                type=int,
                location=OpenApiParameter.QUERY,
                description="ID пациента — обязателен для опекуна",
                required=False,
            ),
        ],
        request=DiaryEntryCreateSerializer,
        responses={
            201: DiaryEntryInfo,
            400: OpenApiResponse(description="Ошибка валидации"),
            403: OpenApiResponse(description="Доступ запрещён"),
        },
        summary="Создание записи дневника",
        description="Передайте допустимые значения всех обязательных метрик пациента.",
        tags=["diagnoses"],
    ),
    partial_update=extend_schema(
        parameters=[
            OpenApiParameter(
                name="patient_id",
                type=int,
                location=OpenApiParameter.QUERY,
                description="ID пациента — обязателен для опекуна",
                required=False,
            ),
        ],
        request=DiaryEntryCreateSerializer,
        responses={
            200: DiaryEntryInfo,
            400: OpenApiResponse(description="Ошибка валидации"),
            403: OpenApiResponse(description="Доступ запрещён или запись принадлежит другому пациенту"),
            404: OpenApiResponse(description="Запись не найдена"),
        },
        summary="Обновление записи дневника",
        description=(
            "Переданные значения заменяют одноимённые метрики. "
            "Все обязательные поля итоговой записи должны быть заполнены."
        ),
        tags=["diagnoses"],
    ),
    destroy=extend_schema(
        parameters=[
            OpenApiParameter(
                name="patient_id",
                type=int,
                location=OpenApiParameter.QUERY,
                description="ID пациента — обязателен для опекуна",
                required=False,
            ),
        ],
        responses={
            204: OpenApiResponse(description="Запись удалена"),
            403: OpenApiResponse(description="Доступ запрещён или запись принадлежит другому пациенту"),
            404: OpenApiResponse(description="Запись не найдена"),
        },
        summary="Удаление записи дневника",
        tags=["diagnoses"],
    ),
)
class DiaryEntryViewSet(ViewSet):
    """CRUD-операции над записями дневника самонаблюдения пациента."""

    permission_classes: ClassVar = [IsAuthenticated]

    def list(self, request: Request) -> Response:
        """Возвращает все записи дневника пациента в обратном хронологическом порядке.

        Args:
            request: HTTP-запрос с данными текущего пользователя.

        Returns:
            HTTP 200 со списком записей дневника.

        """
        entries = DiagnosisService().list_diary_entries(request.user, request.query_params.get("patient_id"))
        return Response(DiaryEntryInfo(entries, many=True).data, status=status.HTTP_200_OK)

    @transaction.atomic
    def create(self, request: Request) -> Response:
        """Создаёт новую запись дневника с переданным набором значений метрик.

        Args:
            request: HTTP-запрос с данными текущего пользователя.

        Returns:
            HTTP 201 с созданной записью дневника.

        Raises:
            ValidationError: Получены некорректные данные или нарушены правила операции.

        """
        serializer = DiaryEntryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry = DiagnosisService().create_diary_entry(
            request.user, request.query_params.get("patient_id"), serializer.validated_data
        )
        return Response(DiaryEntryInfo(entry).data, status=status.HTTP_201_CREATED)

    @transaction.atomic
    def partial_update(self, request: Request, pk: int) -> Response:
        """Заменяет значения метрик в существующей записи дневника через upsert.

        Args:
            request: HTTP-запрос с данными текущего пользователя.
            pk: Первичный ключ записи.

        Returns:
            HTTP 200 с обновлённой записью дневника.

        Raises:
            ValidationError: Получены некорректные данные или нарушены правила операции.

        """
        serializer = DiaryEntryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry = DiagnosisService().update_diary_entry(
            request.user, request.query_params.get("patient_id"), pk, serializer.validated_data
        )
        return Response(DiaryEntryInfo(entry).data, status=status.HTTP_200_OK)

    def destroy(self, request: Request, pk: int) -> Response:
        """Удаляет запись дневника вместе со всеми её значениями метрик.

        Args:
            request: HTTP-запрос с данными текущего пользователя.
            pk: Первичный ключ записи.

        Returns:
            HTTP 204 после удаления записи.

        """
        DiagnosisService().delete_diary_entry(request.user, request.query_params.get("patient_id"), pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    parameters=[
        OpenApiParameter(
            name="patient_id",
            type=int,
            location=OpenApiParameter.QUERY,
            description="ID пациента — обязателен для доктора и опекуна, игнорируется для пациента",
            required=False,
        ),
    ],
    responses={
        200: PatientStreakSerializer,
        400: OpenApiResponse(description="Не передан patient_id (для доктора/опекуна)"),
        403: OpenApiResponse(description="Доступ запрещён"),
        404: OpenApiResponse(description="Пациент не найден"),
    },
    summary="Серия подряд идущих дней ведения дневника пациента",
    tags=["diagnoses"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_streak(request: Request) -> Response:
    """Возвращает серию пациента; для доктора и опекуна требует patient_id.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 с текущей и максимальной сериями пациента.

    """
    patient = DiagnosisService()._resolve_diary_patient(  # noqa: SLF001
        request.user, request.query_params.get("patient_id")
    )
    streak, _ = PatientStreak.objects.get_or_create(patient=patient)
    return Response(PatientStreakSerializer(streak).data, status=status.HTTP_200_OK)


@extend_schema(
    parameters=[
        OpenApiParameter(
            name="patient_id",
            type=int,
            location=OpenApiParameter.QUERY,
            description="ID пациента — обязателен для доктора и опекуна, игнорируется для пациента",
            required=False,
        ),
        OpenApiParameter(
            name="date_from",
            type=str,
            location=OpenApiParameter.QUERY,
            description="Начало диапазона дат (YYYY-MM-DD). По умолчанию — 7 дней назад",
            required=False,
        ),
        OpenApiParameter(
            name="date_to",
            type=str,
            location=OpenApiParameter.QUERY,
            description="Конец диапазона дат (YYYY-MM-DD). По умолчанию — сегодня",
            required=False,
        ),
        OpenApiParameter(
            name="metric_ids",
            type=str,
            location=OpenApiParameter.QUERY,
            description="Через запятую ID метрик для отображения на графике",
            required=False,
        ),
    ],
    responses={
        200: AnalyticsResponseSerializer,
        400: OpenApiResponse(description="Неверный формат параметров"),
        403: OpenApiResponse(description="Доступ запрещён"),
        404: OpenApiResponse(description="Пациент не найден"),
    },
    summary="Аналитика дневниковых метрик пациента",
    tags=["diagnoses"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_analytics(request: Request) -> Response:
    """Возвращает точки по времени замера или создания записи.

    Границы периода включительны и считаются по Москве.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 с доступными метриками и точками за запрошенный период.

    Raises:
        ValidationError: Получены некорректные данные или нарушены правила операции.

    """
    serializer = AnalyticsQuerySerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    available_metrics, data_points = DiagnosisService().get_analytics(request.user, **serializer.validated_data)
    return Response(
        {
            "available_metrics": AnalyticsMetricSerializer(available_metrics, many=True).data,
            "data_points": AnalyticsDataPointSerializer(data_points, many=True).data,
        },
        status=status.HTTP_200_OK,
    )


class FHIRJSONRenderer(JSONRenderer):
    """Возвращает JSON с типом содержимого FHIR."""

    media_type = "application/fhir+json"
    format = "fhir"


@extend_schema(
    request=None,
    parameters=[OpenApiParameter(name="patient_id", type=int)],
    responses={
        (200, "application/fhir+json"): {
            "type": "object",
            "required": [
                "resourceType",
                "status",
                "code",
                "subject",
                "valueQuantity",
            ],
            "properties": {
                "resourceType": {"type": "string", "enum": ["Observation"]},
                "status": {"type": "string", "enum": ["final"]},
                "code": {"type": "object"},
                "subject": {"type": "object"},
                "valueQuantity": {"type": "object"},
                "effectiveDateTime": {"type": "string", "format": "date-time"},
            },
        },
        400: OpenApiResponse(description="Не указан или некорректен patient_id"),
        401: OpenApiResponse(description="Требуется аутентификация"),
        403: OpenApiResponse(description="Нет доступа к пациенту"),
        404: OpenApiResponse(description="Запись или числовая метрика BG отсутствует"),
    },
    operation_id="diagnosesDiaryEntriesObservationRetrieve",
    summary="Получить измерение глюкозы в формате FHIR R5",
    tags=["diagnoses"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
@renderer_classes([FHIRJSONRenderer])
def get_glucose_observation(request: Request, id: int) -> Response:  # noqa: A002
    """Возвращает измерение глюкозы из доступной записи дневника.

    Args:
        request: HTTP-запрос с данными текущего пользователя.
        id: Идентификатор записи дневника.

    Returns:
        HTTP 200 с ресурсом FHIR Observation в формате application/fhir+json.

    """
    return Response(
        DiagnosisService().get_glucose_observation(
            request.user,
            request.query_params.get("patient_id"),
            id,
        )
    )
