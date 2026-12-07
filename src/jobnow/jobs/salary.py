from collections.abc import Mapping
from typing import Final

SALARY_CURRENCY: Final = "PLN"
"""minSalary compares salaries in this currency only."""

MONTHLY_MULTIPLIER: Final[Mapping[str, float]] = {"month": 1, "day": 20, "hour": 160, "year": 1 / 12}
"""Converts a salary period to a month. 160 h = 20 days x 8 h (a typical B2B month in Poland).
Periods not listed here never match the salary filter."""
