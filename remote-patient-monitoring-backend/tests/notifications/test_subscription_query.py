"""Проверки параметров управления подписками."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.users.models import User


@pytest.mark.parametrize(
    ("route", "method"),
    [
        ("notification-email-subscription", "get"),
        ("notification-email-subscription", "post"),
        ("notification-email-subscription", "delete"),
        ("notification-in-app-subscription", "get"),
        ("notification-in-app-subscription", "post"),
        ("notification-in-app-subscription", "delete"),
        ("notification-vk-subscription", "get"),
        ("notification-vk-subscription", "delete"),
        ("notification-vk-generate-token", "post"),
    ],
)
@pytest.mark.parametrize("value", ["abc", ""])
def test_invalid_subscription_user_id_returns_400(route: str, method: str, value: str) -> None:
    """Некорректный параметр отклоняется до обращения к базе."""
    client = APIClient()
    client.force_authenticate(user=User(pk=1))
    response = getattr(client, method)(f"{reverse(route)}?user_id={value}")
    assert response.status_code == 400
    assert response.json() == {"userId": ["Укажите целое число."]}
