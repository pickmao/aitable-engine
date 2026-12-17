from __future__ import annotations

import math


def percentile_inc(numbers: list[float], percentile: float) -> float | None:
    if not numbers or percentile < 0 or percentile > 1:
        return None
    ordered = sorted(numbers)
    if len(ordered) == 1:
        return ordered[0]
    position = percentile * (len(ordered) - 1)
    lower_index, upper_index = math.floor(position), math.ceil(position)
    if lower_index == upper_index:
        return ordered[lower_index]
    fraction = position - lower_index
    return ordered[lower_index] + (ordered[upper_index] - ordered[lower_index]) * fraction


def percentile_exc(numbers: list[float], percentile: float) -> float | None:
    if not numbers or percentile <= 0 or percentile >= 1:
        return None
    ordered = sorted(numbers)
    position = percentile * (len(ordered) + 1)
    if position < 1 or position > len(ordered):
        return None
    lower_index, upper_index = math.floor(position), math.ceil(position)
    if lower_index == upper_index:
        return ordered[lower_index - 1]
    lower_value, upper_value = ordered[lower_index - 1], ordered[upper_index - 1]
    return lower_value + (upper_value - lower_value) * (position - lower_index)


def truncate_percent_rank(value: float, significance: int) -> float:
    factor = 10 ** significance
    return math.trunc(value * factor + 1e-12) / factor


def percent_rank(numbers: list[float], x_value: float, *, exclusive: bool, significance: int) -> float | None:
    if not numbers or significance < 1:
        return None
    ordered = sorted(numbers)
    if x_value < ordered[0] or x_value > ordered[-1]:
        return None
    if len(ordered) == 1:
        if x_value != ordered[0]:
            return None
        return truncate_percent_rank(0.5 if exclusive else 0.0, significance)

    def rank_for_index(index: int) -> float:
        return (index + 1) / (len(ordered) + 1) if exclusive else index / (len(ordered) - 1)

    for index, number in enumerate(ordered):
        if x_value == number:
            return truncate_percent_rank(rank_for_index(index), significance)
    for index in range(len(ordered) - 1):
        lower_value, upper_value = ordered[index], ordered[index + 1]
        if lower_value < x_value < upper_value:
            lower_rank, upper_rank = rank_for_index(index), rank_for_index(index + 1)
            fraction = (x_value - lower_value) / (upper_value - lower_value)
            return truncate_percent_rank(lower_rank + (upper_rank - lower_rank) * fraction, significance)
    return None


def mode_single(numbers: list[float]) -> float | None:
    counts: dict[float, int] = {}
    for number in numbers:
        counts[number] = counts.get(number, 0) + 1
    if not counts:
        return None
    highest_count = max(counts.values())
    if highest_count < 2:
        return None
    return next((number for number in numbers if counts[number] == highest_count), None)


def trimmean(numbers: list[float], percent: float) -> float | None:
    if not numbers or percent < 0 or percent >= 1:
        return None
    trim_each_side = int(len(numbers) * percent) // 2
    ordered = sorted(numbers)
    trimmed = ordered[trim_each_side:len(ordered) - trim_each_side] if trim_each_side else ordered
    return sum(trimmed) / len(trimmed) if trimmed else None


def skew_sample(numbers: list[float]) -> float | None:
    count = len(numbers)
    if count < 3:
        return None
    mean = sum(numbers) / count
    sample_variance = sum((number - mean) ** 2 for number in numbers) / (count - 1)
    if sample_variance == 0:
        return None
    sample_stdev = math.sqrt(sample_variance)
    return count / ((count - 1) * (count - 2)) * sum(((number - mean) / sample_stdev) ** 3 for number in numbers)


def skew_population(numbers: list[float]) -> float | None:
    if not numbers:
        return None
    mean = sum(numbers) / len(numbers)
    population_variance = sum((number - mean) ** 2 for number in numbers) / len(numbers)
    if population_variance == 0:
        return None
    population_stdev = math.sqrt(population_variance)
    return sum(((number - mean) / population_stdev) ** 3 for number in numbers) / len(numbers)


def kurt_sample(numbers: list[float]) -> float | None:
    count = len(numbers)
    if count < 4:
        return None
    mean = sum(numbers) / count
    sample_variance = sum((number - mean) ** 2 for number in numbers) / (count - 1)
    if sample_variance == 0:
        return None
    sample_stdev = math.sqrt(sample_variance)
    fourth_moment = sum(((number - mean) / sample_stdev) ** 4 for number in numbers)
    scale = count * (count + 1) / ((count - 1) * (count - 2) * (count - 3))
    correction = 3 * (count - 1) ** 2 / ((count - 2) * (count - 3))
    return scale * fourth_moment - correction
