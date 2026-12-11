"""Виртуальные дуэли и ставки зрителей. Все суммы хранятся в центах."""

import logging
from datetime import datetime, timezone

import psycopg
from psycopg.rows import dict_row

logger = logging.getLogger(__name__)
MOVES = ("rock", "paper", "scissors")
BEATS = {"rock": "scissors", "scissors": "paper", "paper": "rock"}
MAX_CENTS = 100_000_000
DRAW_SIDE_ID = 0


def winner(challenger_id, opponent_id, challenger_move, opponent_move):
    if challenger_move == opponent_move:
        return None
    return challenger_id if BEATS[challenger_move] == opponent_move else opponent_id


class RpsStore:
    def __init__(self, database):
        self.db = database

    @staticmethod
    def _group(cursor, group_id):
        cursor.execute("SELECT 1 FROM groups WHERE group_id = %s FOR UPDATE", (group_id,))
        return bool(cursor.fetchone())

    def _wallet(self, cursor, group_id, user_id):
        if not self.db.ensure_wallet_row(cursor, group_id, user_id):
            return None
        cursor.execute("""
            SELECT balance_cents FROM game_wallets
            WHERE group_id = %s AND user_id = %s FOR UPDATE
        """, (group_id, user_id))
        row = cursor.fetchone()
        return row["balance_cents"] if isinstance(row, dict) else row[0]

    @staticmethod
    def _credit(cursor, group_id, user_id, cents):
        cursor.execute("""
            UPDATE game_wallets SET balance_cents = balance_cents + %s
            WHERE group_id = %s AND user_id = %s
        """, (cents, group_id, user_id))

    def get_match(self, group_id, match_id):
        try:
            with self.db.get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cursor:
                    cursor.execute("SELECT * FROM rps_matches WHERE group_id = %s AND id = %s",
                                   (group_id, match_id))
                    return cursor.fetchone()
        except psycopg.Error as exc:
            logger.error("Could not read duel: %s", exc)
            return None

    def get_matches(self, group_id, user_id):
        try:
            with self.db.get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cursor:
                    cursor.execute("""
                        SELECT * FROM rps_matches WHERE group_id = %s
                          AND (challenger_id = %s OR opponent_id = %s
                               OR status IN ('betting', 'active')
                               OR id IN (SELECT match_id FROM rps_bets WHERE bettor_id = %s))
                        ORDER BY created_at DESC LIMIT 25
                    """, (group_id, user_id, user_id, user_id))
                    return cursor.fetchall()
        except psycopg.Error as exc:
            logger.error("Could not list duels: %s", exc)
            return []

    def get_bet(self, match_id, user_id):
        try:
            with self.db.get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cursor:
                    cursor.execute("SELECT * FROM rps_bets WHERE match_id = %s AND bettor_id = %s",
                                   (match_id, user_id))
                    return cursor.fetchone()
        except psycopg.Error as exc:
            logger.error("Could not read duel bet: %s", exc)
            return None

    def get_bets(self, match_id):
        """Current spectator stakes for the public duel card."""
        try:
            with self.db.get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cursor:
                    cursor.execute("""
                        SELECT bettor_id, side_id, amount_cents FROM rps_bets
                        WHERE match_id = %s ORDER BY created_at, bettor_id
                    """, (match_id,))
                    return cursor.fetchall()
        except psycopg.Error as exc:
            logger.error("Could not list duel bets: %s", exc)
            return []

    def create(self, group_id, challenger_id, opponent_id, stake_cents):
        if challenger_id == opponent_id or not 1 <= stake_cents <= MAX_CENTS:
            return "invalid", None
        try:
            with self.db.get_connection() as conn:
                with conn.cursor() as cursor:
                    if not self._group(cursor, group_id):
                        return "invalid", None
                    cursor.execute("""
                        SELECT user_id FROM participants WHERE group_id = %s
                          AND user_id IN (%s, %s)
                    """, (group_id, challenger_id, opponent_id))
                    if len(cursor.fetchall()) != 2:
                        return "invalid", None
                    cursor.execute("""
                        SELECT 1 FROM rps_matches WHERE group_id = %s
                          AND status IN ('betting', 'active')
                          AND (challenger_id IN (%s, %s) OR opponent_id IN (%s, %s)) LIMIT 1
                    """, (group_id, challenger_id, opponent_id, challenger_id, opponent_id))
                    if cursor.fetchone():
                        return "busy", None
                    cursor.execute("""
                        SELECT count(*) FROM rps_matches WHERE group_id = %s
                          AND challenger_id = %s AND status = 'pending'
                          AND expires_at > CURRENT_TIMESTAMP
                    """, (group_id, challenger_id))
                    if cursor.fetchone()[0] >= 3:
                        return "limit", None
                    balance = self._wallet(cursor, group_id, challenger_id)
                    if balance is None or balance < stake_cents:
                        return "funds", None
                    cursor.execute("""
                        INSERT INTO rps_matches (group_id, challenger_id, opponent_id, stake_cents)
                        VALUES (%s, %s, %s, %s) RETURNING id
                    """, (group_id, challenger_id, opponent_id, stake_cents))
                    match_id = cursor.fetchone()[0]
                    conn.commit()
                    return "created", match_id
        except psycopg.Error as exc:
            logger.error("Could not create duel: %s", exc)
            return "error", None

    def answer(self, group_id, match_id, user_id, accept):
        try:
            with self.db.get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cursor:
                    if not self._group(cursor, group_id):
                        return "invalid"
                    cursor.execute("SELECT * FROM rps_matches WHERE group_id = %s AND id = %s FOR UPDATE",
                                   (group_id, match_id))
                    match = cursor.fetchone()
                    if not match or match["status"] != "pending":
                        return "closed"
                    if match["expires_at"] <= datetime.now(timezone.utc):
                        cursor.execute("UPDATE rps_matches SET status = 'expired', resolved_at = CURRENT_TIMESTAMP WHERE id = %s", (match_id,))
                        conn.commit()
                        return "invite_expired"
                    if user_id != match["opponent_id"]:
                        return "forbidden"
                    if not accept:
                        cursor.execute("UPDATE rps_matches SET status = 'declined' WHERE id = %s", (match_id,))
                        conn.commit()
                        return "declined"
                    cursor.execute("""
                        SELECT 1 FROM rps_matches WHERE group_id = %s AND id <> %s
                          AND status IN ('betting', 'active')
                          AND (challenger_id IN (%s, %s) OR opponent_id IN (%s, %s)) LIMIT 1
                    """, (group_id, match_id, match["challenger_id"], match["opponent_id"],
                           match["challenger_id"], match["opponent_id"]))
                    if cursor.fetchone():
                        return "busy"
                    for player_id in (match["challenger_id"], match["opponent_id"]):
                        balance = self._wallet(cursor, group_id, player_id)
                        if balance is None or balance < match["stake_cents"]:
                            return "funds"
                    for player_id in (match["challenger_id"], match["opponent_id"]):
                        self._credit(cursor, group_id, player_id, -match["stake_cents"])
                    cursor.execute("""
                        UPDATE rps_matches SET status = 'betting',
                            betting_until = CURRENT_TIMESTAMP + INTERVAL '60 seconds',
                            expires_at = CURRENT_TIMESTAMP + INTERVAL '1 hour'
                        WHERE id = %s
                    """, (match_id,))
                    conn.commit()
                    return "accepted"
        except psycopg.Error as exc:
            logger.error("Could not answer duel: %s", exc)
            return "error"

    def cancel(self, group_id, match_id, user_id):
        try:
            with self.db.get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cursor:
                    if not self._group(cursor, group_id):
                        return "invalid"
                    cursor.execute("SELECT * FROM rps_matches WHERE group_id = %s AND id = %s FOR UPDATE",
                                   (group_id, match_id))
                    match = cursor.fetchone()
                    if not match or match["status"] != "pending":
                        return "closed"
                    if match["challenger_id"] != user_id:
                        return "forbidden"
                    cursor.execute("UPDATE rps_matches SET status = 'cancelled' WHERE id = %s", (match_id,))
                    conn.commit()
                    return "cancelled"
        except psycopg.Error as exc:
            logger.error("Could not cancel duel: %s", exc)
            return "error"

    def bet(self, group_id, match_id, user_id, side_id, amount_cents):
        if not 0 <= amount_cents <= MAX_CENTS:
            return "invalid"
        try:
            with self.db.get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cursor:
                    if not self._group(cursor, group_id):
                        return "invalid"
                    cursor.execute("SELECT * FROM rps_matches WHERE group_id = %s AND id = %s FOR UPDATE",
                                   (group_id, match_id))
                    match = cursor.fetchone()
                    if not match or match["status"] not in ("betting", "active") \
                            or match["expires_at"] <= datetime.now(timezone.utc):
                        return "closed"
                    allowed_sides = (match["challenger_id"], match["opponent_id"])
                    if match["draw_bets_enabled"]:
                        allowed_sides += (DRAW_SIDE_ID,)
                    if user_id in (match["challenger_id"], match["opponent_id"]) or side_id not in allowed_sides:
                        return "invalid"
                    balance = self._wallet(cursor, group_id, user_id)
                    if balance is None:
                        return "invalid"
                    cursor.execute("SELECT amount_cents, side_id FROM rps_bets WHERE match_id = %s AND bettor_id = %s",
                                   (match_id, user_id))
                    old = cursor.fetchone()
                    old_amount = old["amount_cents"] if old else 0
                    if amount_cents == old_amount and (amount_cents == 0 or old["side_id"] == side_id):
                        return "already"
                    delta = amount_cents - old_amount
                    if delta > balance:
                        return "funds"
                    self._credit(cursor, group_id, user_id, -delta)
                    if amount_cents:
                        cursor.execute("""
                            INSERT INTO rps_bets (match_id, bettor_id, side_id, amount_cents)
                            VALUES (%s, %s, %s, %s)
                            ON CONFLICT (match_id, bettor_id) DO UPDATE
                            SET side_id = EXCLUDED.side_id, amount_cents = EXCLUDED.amount_cents
                        """, (match_id, user_id, side_id, amount_cents))
                        status = "saved"
                    else:
                        cursor.execute("DELETE FROM rps_bets WHERE match_id = %s AND bettor_id = %s",
                                       (match_id, user_id))
                        status = "removed"
                    conn.commit()
                    return status
        except psycopg.Error as exc:
            logger.error("Could not place duel bet: %s", exc)
            return "error"

    def _refund(self, cursor, match):
        for player_id in (match["challenger_id"], match["opponent_id"]):
            self._credit(cursor, match["group_id"], player_id, match["stake_cents"])
        cursor.execute("SELECT bettor_id, amount_cents FROM rps_bets WHERE match_id = %s", (match["id"],))
        for bet in cursor.fetchall():
            self._credit(cursor, match["group_id"], bet["bettor_id"], bet["amount_cents"])
            cursor.execute("UPDATE rps_bets SET payout_cents = %s WHERE match_id = %s AND bettor_id = %s",
                           (bet["amount_cents"], match["id"], bet["bettor_id"]))

    def move(self, group_id, match_id, user_id, move):
        if move not in MOVES:
            return "invalid", None
        try:
            with self.db.get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cursor:
                    if not self._group(cursor, group_id):
                        return "invalid", None
                    cursor.execute("SELECT * FROM rps_matches WHERE group_id = %s AND id = %s FOR UPDATE",
                                   (group_id, match_id))
                    match = cursor.fetchone()
                    if not match or user_id not in (match["challenger_id"], match["opponent_id"]):
                        return "forbidden", None
                    if match["status"] != "active":
                        return "wait" if match["status"] == "betting" else "closed", None
                    if match["expires_at"] <= datetime.now(timezone.utc):
                        self._refund(cursor, match)
                        cursor.execute("UPDATE rps_matches SET status = 'expired', resolved_at = CURRENT_TIMESTAMP WHERE id = %s",
                                       (match_id,))
                        conn.commit()
                        return "expired", None
                    column = "challenger_move" if user_id == match["challenger_id"] else "opponent_move"
                    if match[column]:
                        return "already", None
                    cursor.execute(f"UPDATE rps_matches SET {column} = %s WHERE id = %s", (move, match_id))
                    match[column] = move
                    if not match["challenger_move"] or not match["opponent_move"]:
                        conn.commit()
                        return "moved", None
                    victor = winner(match["challenger_id"], match["opponent_id"],
                                    match["challenger_move"], match["opponent_move"])
                    if victor is None:
                        if match["draw_bets_enabled"]:
                            for player_id in (match["challenger_id"], match["opponent_id"]):
                                self._credit(cursor, group_id, player_id, match["stake_cents"])
                        else:
                            self._refund(cursor, match)
                    else:
                        self._credit(cursor, group_id, victor, match["stake_cents"] * 2)
                    winning_side = victor if victor is not None else DRAW_SIDE_ID
                    if victor is not None or match["draw_bets_enabled"]:
                        cursor.execute("SELECT bettor_id, side_id, amount_cents FROM rps_bets WHERE match_id = %s",
                                       (match_id,))
                        for bet in cursor.fetchall():
                            if bet["side_id"] == winning_side:
                                payout = bet["amount_cents"] * 2
                                self._credit(cursor, group_id, bet["bettor_id"], payout)
                                cursor.execute("""
                                    UPDATE rps_bets SET payout_cents = %s
                                    WHERE match_id = %s AND bettor_id = %s
                                """, (payout, match_id, bet["bettor_id"]))
                    cursor.execute("""
                        UPDATE rps_matches SET status = 'resolved', winner_id = %s,
                            resolved_at = CURRENT_TIMESTAMP WHERE id = %s
                    """, (victor, match_id))
                    conn.commit()
                    return "resolved", victor
        except psycopg.Error as exc:
            logger.error("Could not record duel move: %s", exc)
            return "error", None

    def advance_due(self, group_id):
        events = []
        try:
            with self.db.get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cursor:
                    if not self._group(cursor, group_id):
                        return events
                    cursor.execute("""
                        SELECT * FROM rps_matches WHERE group_id = %s AND (
                            (status = 'pending' AND expires_at <= CURRENT_TIMESTAMP) OR
                            (status = 'betting' AND betting_until <= CURRENT_TIMESTAMP) OR
                            (status IN ('betting', 'active') AND expires_at <= CURRENT_TIMESTAMP))
                        ORDER BY id FOR UPDATE
                    """, (group_id,))
                    for match in cursor.fetchall():
                        if match["expires_at"] <= datetime.now(timezone.utc):
                            if match["status"] != "pending":
                                self._refund(cursor, match)
                            status = "expired"
                            event_status = "invite_expired" if match["status"] == "pending" else "expired"
                        else:
                            status = "active"
                            event_status = "active"
                        cursor.execute("""
                            UPDATE rps_matches SET status = %s,
                                resolved_at = CASE WHEN %s = 'expired' THEN CURRENT_TIMESTAMP ELSE resolved_at END
                            WHERE id = %s
                        """, (status, status, match["id"]))
                        events.append((match["id"], event_status,
                                       match["challenger_id"], match["opponent_id"]))
                    conn.commit()
                    return events
        except psycopg.Error as exc:
            logger.error("Could not advance duels: %s", exc)
            return []
