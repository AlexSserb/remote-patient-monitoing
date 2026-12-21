"""Выбор часа отправки по алгоритму D-UCB из эксперимента."""

from math import exp, log, sqrt

SLOTS = tuple(range(8, 22))
GAMMA = 0.99
EXPLORATION = 0.1
PRIOR_WIDTH = 2.0


def select_hour(preferred_hour: float, observations: list[tuple[int, float]]) -> int:
    """Выбрать час по предпочтению и наблюдениям в хронологическом порядке.

    Args:
        preferred_hour: Среднее предпочтительное местное время в часах.
        observations: Пары из часа доставки и награды от 0 до 1.

    Returns:
        Час отправки в диапазоне 8–21.

    """
    rewards = [exp(-((hour - preferred_hour) ** 2) / (2 * PRIOR_WIDTH**2)) for hour in SLOTS]
    weights = [1.0] * len(SLOTS)
    visits = [0] * len(SLOTS)
    for hour, reward in observations:
        index = SLOTS.index(hour)
        rewards = [value * GAMMA for value in rewards]
        weights = [value * GAMMA for value in weights]
        rewards[index] += reward
        weights[index] += 1
        visits[index] += 1

    exploration = log(max(1, len(observations)))
    index = max(
        range(len(SLOTS)),
        key=lambda i: rewards[i] / max(weights[i], 1e-9) + EXPLORATION * sqrt(exploration / max(1, visits[i])),
    )
    return SLOTS[index]


def select_heuristic_hour(preferred_hour: float, observations: list[tuple[int, float]]) -> int:
    """Воспроизвести эвристический выбор часа из эксперимента по журналу наблюдений.

    Args:
        preferred_hour: Среднее предпочтительное местное время в часах.
        observations: Пары часа отправки и награды в хронологическом порядке.

    Returns:
        Выбранный местный час в диапазоне 08–21.

    """
    slot = min(SLOTS, key=lambda hour: abs(hour - preferred_hour))
    direction = 1
    window: list[float] = []
    period: dict[int, list[float]] = {}
    previous_mean = 0.0
    evaluating = False
    window_size = 7
    period_size = 30
    shift_threshold = 0.3

    for number, (observed_hour, reward) in enumerate(observations, 1):
        slot = observed_hour
        window.append(reward)
        period.setdefault(slot, []).append(reward)
        if number % period_size == 0:
            slot = max(period, key=lambda hour: sum(period[hour]) / len(period[hour]))
            window.clear()
            period.clear()
            evaluating = False
            continue
        if len(window) < window_size:
            continue
        window = window[-window_size:]
        mean = sum(window) / window_size
        if evaluating:
            evaluating = False
            if mean >= previous_mean:
                continue
            direction *= -1
        elif mean < shift_threshold:
            previous_mean = mean
            evaluating = True
        else:
            continue
        if slot + direction not in SLOTS:
            direction *= -1
        slot += direction
        window.clear()
    return slot
