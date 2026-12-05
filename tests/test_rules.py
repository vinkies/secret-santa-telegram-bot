"""Проверки правил, не требующие Telegram или PostgreSQL."""

import unittest
from decimal import Decimal

from bot.oracle import cents, parse_stake
from bot.rps import winner


class RulesTest(unittest.TestCase):
    def test_money_input(self):
        self.assertEqual(parse_stake("1000,25"), Decimal("1000.25"))
        self.assertEqual(cents(parse_stake("1000,25")), 100025)
        for value in ("-1", "1.234", "1000000.01", "nan", "1e3"):
            self.assertIsNone(parse_stake(value))

    def test_all_move_pairs(self):
        self.assertEqual(winner(1, 2, "rock", "scissors"), 1)
        self.assertEqual(winner(1, 2, "scissors", "paper"), 1)
        self.assertEqual(winner(1, 2, "paper", "rock"), 1)
        self.assertEqual(winner(1, 2, "scissors", "rock"), 2)
        self.assertIsNone(winner(1, 2, "paper", "paper"))


if __name__ == "__main__":
    unittest.main()
