"""Представления системы уведомлений."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from django.conf import settings
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.notifications.repositories import NotificationRecordRepository
from apps.notifications.serializers import (
    InAppNotificationListSerializer,
    InAppNotificationSerializer,
    NotificationScheduleCreateSerializer,
    NotificationScheduleSerializer,
    NotificationScheduleUpdateSerializer,
    NotificationSubscriptionStatusSerializer,
    PushSubscriptionSerializer,
)
from apps.notifications.services import (
    EmailSubscriptionService,
    InAppSubscriptionService,
    PushSubscriptionService,
    ScheduleService,
    VkSubscriptionService,
)

if TYPE_CHECKING:
    from rest_framework.request import Request

logger = logging.getLogger(__name__)


SUBSCRIPTION_USER_ID = OpenApiParameter(
    name="user_id",
    type=int,
    location=OpenApiParameter.QUERY,
    required=False,
    description="ID получателя при наличии доступа. По умолчанию используется текущий пользователь.",
)


INVALID_SUBSCRIPTION_USER_ID = OpenApiResponse(
    response=inline_serializer(
        name="SubscriptionUserIdError",
        fields={"user_id": serializers.ListField(child=serializers.CharField())},
    ),
    description="Параметр user_id должен быть целым числом.",
)


def _subscription_user_id(request: Request) -> int | None:
    """Разбирает необязательный идентификатор получателя подписки."""
    value = request.query_params.get("user_id")
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        raise ValidationError({"user_id": ["Укажите целое число."]}) from None


@extend_schema(
    parameters=[
        OpenApiParameter(
            name="patient_id",
            type=int,
            location=OpenApiParameter.QUERY,
            required=True,
            description="ID пациента, чьи расписания запрашиваются",
        ),
    ],
    responses={
        200: NotificationScheduleSerializer(many=True),
        400: OpenApiResponse(description="Не передан patient_id"),
        403: OpenApiResponse(description="Нет доступа к расписаниям пациента"),
        404: OpenApiResponse(description="Пациент не найден"),
    },
    summary="Список расписаний уведомлений для пациента",
    tags=["notifications"],
    methods=["GET"],
)
@extend_schema(
    request=NotificationScheduleCreateSerializer,
    responses={
        200: NotificationScheduleSerializer,
        201: NotificationScheduleSerializer,
        400: OpenApiResponse(description="Ошибка валидации"),
        403: OpenApiResponse(description="Нет доступа к пациенту"),
    },
    summary="Создать или обновить расписание уведомлений",
    tags=["notifications"],
    methods=["POST"],
)
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def schedules_list_create(request: Request) -> Response:
    """Возвращает расписания для пациента или создаёт расписание для текущего пользователя.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 со списком или обновлённым расписанием, HTTP 201 с новым расписанием.

    Raises:
        ValidationError: Получены некорректные данные или нарушены правила операции.

    """
    service = ScheduleService()

    if request.method == "GET":
        patient_id = request.query_params.get("patient_id")
        if not patient_id:
            return Response({"detail": "patient_id is required."}, status=status.HTTP_400_BAD_REQUEST)
        schedules = service.list_schedules(request.user, int(patient_id))
        return Response(NotificationScheduleSerializer(schedules, many=True).data)

    serializer = NotificationScheduleCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    schedule, created = service.upsert_schedule(request.user, serializer.validated_data)
    response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return Response(NotificationScheduleSerializer(schedule).data, status=response_status)


@extend_schema(
    request=NotificationScheduleUpdateSerializer,
    responses={
        200: NotificationScheduleSerializer,
        400: OpenApiResponse(description="Ошибка валидации"),
        403: OpenApiResponse(description="Нет прав на изменение расписания"),
        404: OpenApiResponse(description="Расписание не найдено"),
    },
    summary="Обновить параметры расписания уведомлений",
    tags=["notifications"],
)
@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def schedule_detail(request: Request, schedule_id: int) -> Response:
    """Обновляет дни, время и статус активности расписания уведомлений.

    Args:
        request: HTTP-запрос с данными текущего пользователя.
        schedule_id: Идентификатор расписания.

    Returns:
        HTTP 200 с обновлённым расписанием.

    Raises:
        ValidationError: Получены некорректные данные или нарушены правила операции.

    """
    serializer = NotificationScheduleUpdateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    schedule = ScheduleService().patch_schedule(request.user, schedule_id, serializer.validated_data)
    return Response(NotificationScheduleSerializer(schedule).data)


@extend_schema(
    responses={
        200: inline_serializer(name="VapidPublicKey", fields={"public_key": serializers.CharField()}),
    },
    summary="Публичный VAPID-ключ для web push",
    tags=["notifications"],
    auth=[],
)
@api_view(["GET"])
@permission_classes([AllowAny])
def vapid_public_key(_request: Request) -> Response:
    """Возвращает публичный VAPID-ключ для создания push-подписки в браузере.

    Args:
        _request: HTTP-запрос к открытому эндпоинту.

    Returns:
        HTTP 200 с открытым ключом VAPID.

    """
    return Response({"publicKey": settings.VAPID_PUBLIC_KEY})


@extend_schema(
    parameters=[SUBSCRIPTION_USER_ID],
    responses={200: NotificationSubscriptionStatusSerializer, 400: INVALID_SUBSCRIPTION_USER_ID},
    summary="Статус in-app уведомлений текущего пользователя",
    tags=["notifications"],
    methods=["GET"],
)
@extend_schema(
    parameters=[SUBSCRIPTION_USER_ID],
    request=None,
    responses={204: OpenApiResponse(description="In-app уведомления включены"), 400: INVALID_SUBSCRIPTION_USER_ID},
    summary="Включить in-app уведомления",
    tags=["notifications"],
    methods=["POST"],
)
@extend_schema(
    parameters=[SUBSCRIPTION_USER_ID],
    responses={204: OpenApiResponse(description="In-app уведомления отключены"), 400: INVALID_SUBSCRIPTION_USER_ID},
    summary="Отключить in-app уведомления",
    tags=["notifications"],
    methods=["DELETE"],
)
@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsAuthenticated])
def in_app_subscription(request: Request) -> Response:
    """Возвращает статус или меняет активность in-app уведомлений; user_id позволяет управлять настройками пациента.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 со статусом подписки при GET или HTTP 204 при изменении.

    """
    service = InAppSubscriptionService()
    target = service.resolve_target(request.user, _subscription_user_id(request))

    if request.method == "GET":
        return Response({"is_active": service.get_status(target)})
    if request.method == "POST":
        service.enable(target)
        return Response(status=status.HTTP_204_NO_CONTENT)
    service.disable(target)
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    parameters=[SUBSCRIPTION_USER_ID],
    responses={200: NotificationSubscriptionStatusSerializer, 400: INVALID_SUBSCRIPTION_USER_ID},
    summary="Статус email-уведомлений текущего пользователя",
    tags=["notifications"],
    methods=["GET"],
)
@extend_schema(
    parameters=[SUBSCRIPTION_USER_ID],
    request=None,
    responses={204: OpenApiResponse(description="Email-уведомления включены"), 400: INVALID_SUBSCRIPTION_USER_ID},
    summary="Включить email-уведомления",
    tags=["notifications"],
    methods=["POST"],
)
@extend_schema(
    parameters=[SUBSCRIPTION_USER_ID],
    responses={204: OpenApiResponse(description="Email-уведомления отключены"), 400: INVALID_SUBSCRIPTION_USER_ID},
    summary="Отключить email-уведомления",
    tags=["notifications"],
    methods=["DELETE"],
)
@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsAuthenticated])
def email_subscription(request: Request) -> Response:
    """Возвращает статус или меняет активность email-уведомлений; user_id позволяет управлять настройками пациента.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 со статусом подписки при GET или HTTP 204 при изменении.

    """
    service = EmailSubscriptionService()
    target = service.resolve_target(request.user, _subscription_user_id(request))

    if request.method == "GET":
        return Response({"is_active": service.get_status(target)})
    if request.method == "POST":
        service.enable(target)
        return Response(status=status.HTTP_204_NO_CONTENT)
    service.disable(target)
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    responses={200: InAppNotificationListSerializer},
    parameters=[
        OpenApiParameter(name="limit", type=int, location=OpenApiParameter.QUERY, description="Размер страницы"),
        OpenApiParameter(name="offset", type=int, location=OpenApiParameter.QUERY, description="Смещение"),
    ],
    summary="Список in-app уведомлений текущего пользователя",
    tags=["notifications"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def in_app_notifications_list(request: Request) -> Response:
    """Возвращает пагинированный список in-app уведомлений с количеством непрочитанных.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 со страницей уведомлений, общим и непрочитанным количеством.

    """
    repo = NotificationRecordRepository()
    try:
        limit = max(1, min(100, int(request.query_params.get("limit", 20))))
        offset = max(0, int(request.query_params.get("offset", 0)))
    except ValueError, TypeError:
        return Response({"detail": "limit и offset должны быть целыми числами."}, status=status.HTTP_400_BAD_REQUEST)

    user_id = int(request.user.pk)  # ty: ignore[invalid-argument-type]
    records = repo.get_in_app_for_user(user_id, limit=limit, offset=offset)
    total = repo.get_in_app_total_count(user_id)
    unread_count = repo.get_in_app_unread_count(user_id)

    return Response(
        {
            "results": InAppNotificationSerializer(records, many=True).data,
            "count": total,
            "unread_count": unread_count,
            "has_more": offset + limit < total,
        }
    )


@extend_schema(
    request=None,
    responses={
        204: OpenApiResponse(description="Уведомление помечено прочитанным"),
        404: OpenApiResponse(description="Уведомление не найдено"),
    },
    summary="Пометить in-app уведомление прочитанным",
    tags=["notifications"],
)
@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def in_app_notification_read(request: Request, notification_id: int) -> Response:
    """Переводит одно in-app уведомление в статус «прочитано».

    Args:
        request: HTTP-запрос с данными текущего пользователя.
        notification_id: Идентификатор уведомления.

    Returns:
        HTTP 204 при успешной отметке или HTTP 404, если уведомление недоступно.

    """
    success = NotificationRecordRepository().mark_in_app_read(notification_id, int(request.user.pk))  # ty: ignore[invalid-argument-type]
    if not success:
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    request=None,
    responses={204: OpenApiResponse(description="Все уведомления помечены прочитанными")},
    summary="Пометить все in-app уведомления прочитанными",
    tags=["notifications"],
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def in_app_notifications_read_all(request: Request) -> Response:
    """Переводит все непрочитанные in-app уведомления пользователя в статус «прочитано».

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 204 после отметки всех доступных уведомлений.

    """
    NotificationRecordRepository().mark_all_in_app_read(int(request.user.pk))  # ty: ignore[invalid-argument-type]
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    request=PushSubscriptionSerializer,
    responses={
        204: OpenApiResponse(description="Подписка сохранена"),
        400: OpenApiResponse(description="Ошибка валидации"),
    },
    summary="Сохранить web push подписку",
    tags=["notifications"],
    methods=["POST"],
)
@extend_schema(
    responses={204: OpenApiResponse(description="Подписка отключена")},
    summary="Отключить web push подписку",
    tags=["notifications"],
    methods=["DELETE"],
)
@api_view(["POST", "DELETE"])
@permission_classes([IsAuthenticated])
def push_subscription(request: Request) -> Response:
    """Сохраняет push-подписку браузера или деактивирует её для текущего пользователя.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 204 после сохранения или отключения подписки.

    Raises:
        ValidationError: Получены некорректные данные или нарушены правила операции.

    """
    service = PushSubscriptionService()

    if request.method == "DELETE":
        service.remove_subscription(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

    serializer = PushSubscriptionSerializer(data=request.data)
    if not serializer.is_valid():
        logger.error("push_subscription 400: data=%s errors=%s", request.data, serializer.errors)
        raise ValidationError(serializer.errors)
    service.save_subscription(request.user, serializer.validated_data)
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    responses={200: NotificationSubscriptionStatusSerializer, 400: INVALID_SUBSCRIPTION_USER_ID},
    summary="Статус VK-уведомлений пользователя",
    tags=["notifications"],
    parameters=[SUBSCRIPTION_USER_ID],
    methods=["GET"],
)
@extend_schema(
    responses={204: OpenApiResponse(description="VK-уведомления отключены"), 400: INVALID_SUBSCRIPTION_USER_ID},
    summary="Отключить VK-уведомления",
    tags=["notifications"],
    parameters=[SUBSCRIPTION_USER_ID],
    methods=["DELETE"],
)
@api_view(["GET", "DELETE"])
@permission_classes([IsAuthenticated])
def vk_subscription(request: Request) -> Response:
    """Возвращает статус VK-канала или отключает его; user_id позволяет управлять настройками пациента.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 со статусом подписки при GET или HTTP 204 при отключении.

    """
    service = VkSubscriptionService()
    target = service.resolve_target(request.user, _subscription_user_id(request))

    if request.method == "GET":
        return Response({"is_active": service.get_status(target)})
    service.disable(target)
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    request=None,
    responses={
        200: inline_serializer(
            name="VkLinkTokenResponse",
            fields={"token": serializers.CharField(), "expires_in": serializers.IntegerField()},
        ),
        400: INVALID_SUBSCRIPTION_USER_ID,
    },
    summary="Сгенерировать токен для привязки VK-аккаунта",
    tags=["notifications"],
    parameters=[SUBSCRIPTION_USER_ID],
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def vk_generate_link_token(request: Request) -> Response:
    """Генерирует токен для пользователя (или пациента по user_id) для отправки команды /connect TOKEN.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 с токеном привязки и сроком действия в секундах.

    """
    service = VkSubscriptionService()
    target = service.resolve_target(request.user, _subscription_user_id(request))
    token, expires_in = service.generate_link_token(target)
    return Response({"token": token, "expires_in": expires_in})
