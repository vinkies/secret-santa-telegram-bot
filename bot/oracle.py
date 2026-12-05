"""Виртуальные ставки Оракула. Реальные деньги не используются."""

import re
from decimal import Decimal, InvalidOperation

BANK = Decimal("1000.00")
MAX_STAKE = Decimal("1000000.00")
STAKE_PATTERN = re.compile(r"^\d{1,7}(?:[.,]\d{1,2})?$")


def parse_stake(value):
    value = value.strip()
    if not STAKE_PATTERN.fullmatch(value):
        return None
    try:
        amount = Decimal(value.replace(",", "."))
    except InvalidOperation:
        return None
    return amount if Decimal("0") <= amount <= MAX_STAKE else None


def cents(value):
    return int(Decimal(value) * 100)


def money(value):
    return f"{Decimal(value):.2f}".rstrip("0").rstrip(".")
