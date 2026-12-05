"""Транзакционные проверки на отдельной тестовой PostgreSQL."""

import os
import secrets
import unittest
from decimal import Decimal

from bot.database import Database
from bot.rps import RpsStore


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Задайте TEST_DATABASE_URL для интеграционных проверок")
class GameDatabaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
        cls.db = Database()
        cls.rps = RpsStore(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.pool.close()

    def setUp(self):
        self.group_id = -secrets.randbelow(10**15) - 1
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("INSERT INTO groups (group_id, admin_id) VALUES (%s, 101)", (self.group_id,))
                cursor.executemany("""
                    INSERT INTO participants (group_id, user_id, ready) VALUES (%s, %s, TRUE)
                """, [(self.group_id, uid) for uid in (101, 102, 103, 104)])
            conn.commit()

    def tearDown(self):
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM groups WHERE group_id = %s", (self.group_id,))
            conn.commit()

    def close_betting(self, match_id):
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    UPDATE rps_matches SET betting_until = CURRENT_TIMESTAMP - INTERVAL '1 second'
                    WHERE id = %s AND group_id = %s
                """, (match_id, self.group_id))
            conn.commit()
        self.rps.advance_due(self.group_id)

    def test_duel_spectator_payout_and_shared_oracle_wallet(self):
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("1000"))
        status, match_id = self.rps.create(self.group_id, 101, 102, 10000)
        self.assertEqual(status, "created")
        self.assertEqual(self.rps.answer(self.group_id, match_id, 102, True), "accepted")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 101, 2500), "saved")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 104, 102, 4000), "saved")
        self.assertEqual(self.rps.move(self.group_id, match_id, 101, "rock")[0], "wait")
        self.close_betting(match_id)
        self.assertEqual(self.rps.move(self.group_id, match_id, 101, "rock"), ("moved", None))
        self.assertEqual(self.rps.move(self.group_id, match_id, 102, "scissors"), ("resolved", 101))
        self.assertEqual(self.rps.move(self.group_id, match_id, 102, "paper")[0], "closed")
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("1100"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 102), Decimal("900"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 103), Decimal("1025"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 104), Decimal("960"))
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("UPDATE groups SET is_assigned = TRUE, draw_generation = 1 WHERE group_id = %s",
                               (self.group_id,))
                cursor.executemany("""
                    UPDATE participants SET assigned_to = %s WHERE group_id = %s AND user_id = %s
                """, [(102, self.group_id, 101), (103, self.group_id, 102),
                       (104, self.group_id, 103), (101, self.group_id, 104)])
            conn.commit()
        self.assertEqual(self.db.set_oracle_bet(self.group_id, 101, 104, Decimal("50"), 1), "saved")
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("1050"))
        self.assertEqual(self.db.reveal_oracle(self.group_id, 101), "revealed")
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("1200"))
        self.assertEqual(self.db.reveal_oracle(self.group_id, 101), "already")

    def test_tie_and_timeout_refund_everyone(self):
        status, match_id = self.rps.create(self.group_id, 101, 102, 5000)
        self.assertEqual(status, "created")
        self.assertEqual(self.rps.answer(self.group_id, match_id, 102, True), "accepted")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 101, 1000), "saved")
        self.close_betting(match_id)
        self.assertEqual(self.rps.move(self.group_id, match_id, 101, "paper")[0], "moved")
        self.assertEqual(self.rps.move(self.group_id, match_id, 102, "paper"), ("resolved", None))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("1000"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 102), Decimal("1000"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 103), Decimal("1000"))
        status, match_id = self.rps.create(self.group_id, 101, 102, 5000)
        self.assertEqual(status, "created")
        self.assertEqual(self.rps.answer(self.group_id, match_id, 102, True), "accepted")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 101, 1000), "saved")
        self.close_betting(match_id)
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    UPDATE rps_matches SET expires_at = CURRENT_TIMESTAMP - INTERVAL '1 second'
                    WHERE id = %s
                """, (match_id,))
            conn.commit()
        self.rps.advance_due(self.group_id)
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("1000"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 102), Decimal("1000"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 103), Decimal("1000"))

    def test_existing_oracle_bet_migrates_once(self):
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    UPDATE groups SET is_assigned = TRUE, draw_generation = 7,
                        wallet_migrated = FALSE WHERE group_id = %s
                """, (self.group_id,))
                cursor.execute("""
                    INSERT INTO oracle_bets (group_id,draw_generation,bettor_id,candidate_id,amount)
                    VALUES (%s,7,101,104,100)
                """, (self.group_id,))
            conn.commit()
        self.db.init_db()
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("900"))
        self.db.init_db()
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("900"))

    def test_cancelled_draw_refunds_oracle_bets(self):
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    UPDATE groups SET is_assigned = TRUE, draw_generation = 1 WHERE group_id = %s
                """, (self.group_id,))
        self.assertEqual(self.db.set_oracle_bet(self.group_id, 101, 104, Decimal("100"), 1), "saved")
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("900"))
        self.db.single_game_id = self.group_id
        try:
            self.assertTrue(self.db.reset_single_game_draw(101))
        finally:
            self.db.single_game_id = None
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("1000"))


if __name__ == "__main__":
    unittest.main()
