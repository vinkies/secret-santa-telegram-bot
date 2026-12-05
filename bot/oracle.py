"""Виртуальные ставки Оракула. Реальные деньги не используются."""

import re
from decimal import Decimal, InvalidOperation

BANK = Decimal("1000.00")
STAKE_PATTERN = re.compile(r"^\d{1,4}(?:[.,]\d{1,2})?$")


def parse_stake(value):
    value = value.strip()
    if not STAKE_PATTERN.fullmatch(value):
        return None
    try:
        amount = Decimal(value.replace(",", "."))
    except InvalidOperation:
        return None
    return amount if Decimal("0") <= amount <= BANK else None


def money(value):
    return f"{Decimal(value):.2f}".rstrip("0").rstrip(".")


def oracle_balance(bets, actual_santa_id, candidate_count):
    spent = sum(bets.values(), Decimal("0"))
    correct = bets.get(actual_santa_id, Decimal("0"))
    payout = correct * candidate_count
    return BANK - spent + payout, correct, payout
