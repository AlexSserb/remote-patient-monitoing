"""Общие HTTP-обработчики проекта."""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.http import HttpResponseNotAllowed, JsonResponse

if TYPE_CHECKING:
    from django.http import HttpRequest


def health_check(request: HttpRequest) -> JsonResponse | HttpResponseNotAllowed:
    """Подтверждает доступность HTTP-сервера Django."""
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    return JsonResponse({"status": "ok"})
