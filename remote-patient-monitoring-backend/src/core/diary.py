"""Правила проверки значений дневника."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class FieldRule:
    """Тип значения, обязательность и границы метрики.

    Attributes:
        kind: Тип допустимого значения.
        required: Обязательность поля дневника.
        minimum: Минимальное числовое значение, если оно задано.
        maximum: Максимальное числовое значение, если оно задано.

    """

    kind: str
    required: bool
    minimum: float | None
    maximum: float | None

    def error(self, value: dict) -> str | None:
        """Возвращает причину, по которой значение не подходит для поля.

        Args:
            value: Значение поля или метрики, которое нужно проверить.

        Returns:
            Причину, по которой значение не подходит для поля.

        """
        number, text, boolean = value.get("value_number"), value.get("value_text") or "", value.get("value_boolean")
        present = {"number": number is not None, "text": bool(text.strip()), "boolean": boolean is not None}
        if not present[self.kind] or sum(present.values()) != 1:
            return "Укажите одно значение, соответствующее типу метрики."
        if number is not None and (
            not isfinite(number)
            or (self.minimum is not None and number < self.minimum)
            or (self.maximum is not None and number > self.maximum)
        ):
            return "Число выходит за допустимые границы."
        return None


def diary_errors(rules: dict[int, FieldRule], submitted: list[dict], stored: dict[int, dict]) -> dict[str, str]:
    """Проверяет переданные значения и обязательные поля итоговой записи.

    Args:
        rules: Правила полей, сгруппированные по идентификатору метрики.
        submitted: Значения, полученные в запросе.
        stored: Сохранённые значения метрик по идентификатору.

    Returns:
        Сообщения об ошибках по идентификаторам метрик.

    """
    errors: dict[str, str] = {}
    seen: set[int] = set()
    for value in submitted:
        metric_id = value["metric_id"]
        rule = rules.get(metric_id)
        if metric_id in seen:
            errors[str(metric_id)] = "Метрика повторяется."
        elif rule is None:
            errors[str(metric_id)] = "Метрика отсутствует в дневнике пациента."
        elif error := rule.error(value):
            errors[str(metric_id)] = error
        seen.add(metric_id)

    for metric_id, rule in rules.items():
        if rule.required and metric_id not in seen and rule.error(stored.get(metric_id, {})):
            errors[str(metric_id)] = "Обязательное поле должно содержать допустимое значение."
    return errors
