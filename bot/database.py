import os
import psycopg
from psycopg.rows import tuple_row, dict_row
from psycopg_pool import ConnectionPool
from typing import Optional, List, Tuple
import logging
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from bot.matching import make_assignments
from bot.oracle import MAX_STAKE, cents
from bot.activity import install_activity_schema

logger = logging.getLogger(__name__)
PLAYER_EMOJIS = (
    "🦊", "🐼", "🐻", "🐨", "🐯", "🦁", "🐸", "🐙", "🦋", "🐝",
    "🦄", "🐲", "🌟", "🍀", "🍓", "🍉", "🍒", "🥑", "🍪", "🌙",
    "⚡", "🔥", "🎈", "🎀", "🪩", "🧸", "🎲", "🛸", "🚀", "🎻",
    "🎸", "🪁", "🧩", "🦖", "🦕", "🦦", "🦉", "🐧", "🦔", "🐢",
)


class Database:
    def __init__(self):
        self.single_game_id = None
        # Get database connection parameters from environment
        self.db_url = os.getenv(
            "DATABASE_URL",
            "postgresql://secretsanta:secretsanta@localhost:5432/secretsanta"
        )

        # Initialize connection pool
        try:
            self.pool = ConnectionPool(
                self.db_url,
                min_size=2,
                max_size=10,
                open=True,
                timeout=30,
                max_idle=300,  # 5 minutes
                max_lifetime=3600,  # 1 hour
            )
            logger.info("Database connection pool initialized")
            self.init_db()
        except Exception as e:
            logger.error(f"Failed to initialize database: {e}")
            raise

    def get_connection(self):
        """Get a connection from the pool"""
        return self.pool.connection()

    def init_db(self):
        """Initialize database tables"""
        with self.get_connection() as conn:
            with conn.cursor() as cursor:
                # Groups table
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS groups (
                        group_id BIGINT PRIMARY KEY,
                        admin_id BIGINT NOT NULL,
                        event_date TEXT,
                        max_price REAL,
                        language TEXT DEFAULT 'ru',
                        is_assigned BOOLEAN DEFAULT FALSE,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                # Existing games receive a link when an admin first opens /invite.
                cursor.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS invite_token TEXT")
                cursor.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS title TEXT")
                cursor.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS is_private_room BOOLEAN NOT NULL DEFAULT FALSE")
                cursor.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS readiness_deadline TIMESTAMPTZ")
                cursor.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS reminder_stage SMALLINT NOT NULL DEFAULT 0")
                cursor.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS draw_generation BIGINT NOT NULL DEFAULT 0")
                cursor.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS oracle_revealed BOOLEAN NOT NULL DEFAULT FALSE")
                cursor.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS wallet_migrated BOOLEAN NOT NULL DEFAULT FALSE")
                cursor.execute("CREATE SEQUENCE IF NOT EXISTS secret_santa_room_id_seq START WITH 1000000000000")
                cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS groups_invite_token_idx ON groups (invite_token)")

                # Participants table
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS participants (
                        id SERIAL PRIMARY KEY,
                        group_id BIGINT NOT NULL,
                        user_id BIGINT NOT NULL,
                        username TEXT,
                        first_name TEXT,
                        assigned_to BIGINT,
                        wish TEXT,
                        FOREIGN KEY (group_id) REFERENCES groups(group_id) ON DELETE CASCADE,
                        UNIQUE(group_id, user_id)
                    )
                """)

                # Add wish column if it doesn't exist (migration)
                cursor.execute("""
                    DO $$
                    BEGIN
                        IF NOT EXISTS (
                            SELECT 1 FROM information_schema.columns
                            WHERE table_name = 'participants' AND column_name = 'wish'
                        ) THEN
                            ALTER TABLE participants ADD COLUMN wish TEXT;
                        END IF;
                    END $$;
                """)
                # Previously enrolled participants remain ready after the migration.
                cursor.execute("ALTER TABLE participants ADD COLUMN IF NOT EXISTS ready BOOLEAN NOT NULL DEFAULT TRUE")
                cursor.execute("ALTER TABLE participants ADD COLUMN IF NOT EXISTS nickname TEXT")
                cursor.execute("ALTER TABLE participants ADD COLUMN IF NOT EXISTS avatar_emoji TEXT")
                cursor.execute("SELECT group_id, user_id, avatar_emoji FROM participants ORDER BY group_id, user_id")
                existing = cursor.fetchall()
                used_by_group = {}
                for group_id, _, emoji in existing:
                    if emoji:
                        used_by_group.setdefault(group_id, set()).add(emoji)
                for group_id, user_id, emoji in existing:
                    used = used_by_group.setdefault(group_id, set())
                    if emoji:
                        continue
                    choices = [item for item in PLAYER_EMOJIS if item not in used]
                    emoji = secrets.choice(choices or PLAYER_EMOJIS)
                    cursor.execute("""
                        UPDATE participants SET avatar_emoji = %s
                        WHERE group_id = %s AND user_id = %s
                    """, (emoji, group_id, user_id))
                    used.add(emoji)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS excluded_pairs (
                        group_id BIGINT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
                        user_a BIGINT NOT NULL,
                        user_b BIGINT NOT NULL,
                        PRIMARY KEY (group_id, user_a, user_b),
                        CHECK (user_a < user_b)
                    )
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS draw_notifications (
                        group_id BIGINT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
                        draw_generation BIGINT NOT NULL,
                        user_id BIGINT NOT NULL,
                        was_ready BOOLEAN NOT NULL,
                        status TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'sending', 'sent', 'failed', 'cancelled')),
                        attempts INTEGER NOT NULL DEFAULT 0,
                        next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        telegram_message_id BIGINT,
                        last_error TEXT,
                        sent_at TIMESTAMPTZ,
                        PRIMARY KEY (group_id, draw_generation, user_id)
                    )
                """)
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS draw_notifications_due_idx
                    ON draw_notifications (next_attempt_at, group_id)
                    WHERE status IN ('pending', 'sending')
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS wish_change_notices (
                        group_id BIGINT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
                        draw_generation BIGINT NOT NULL,
                        recipient_id BIGINT NOT NULL,
                        santa_id BIGINT NOT NULL,
                        revision BIGINT NOT NULL DEFAULT 1,
                        status TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'sending', 'sent', 'failed', 'cancelled')),
                        attempts INTEGER NOT NULL DEFAULT 0,
                        next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        telegram_message_id BIGINT,
                        last_error TEXT,
                        sent_at TIMESTAMPTZ,
                        PRIMARY KEY (group_id, draw_generation, recipient_id)
                    )
                """)
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS wish_change_notices_due_idx
                    ON wish_change_notices (next_attempt_at, group_id)
                    WHERE status IN ('pending', 'sending')
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS broadcasts (
                        id BIGSERIAL PRIMARY KEY,
                        group_id BIGINT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
                        admin_id BIGINT NOT NULL,
                        request_key TEXT NOT NULL,
                        body TEXT NOT NULL CHECK (char_length(body) BETWEEN 1 AND 3000),
                        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE (group_id, request_key)
                    )
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS broadcast_deliveries (
                        broadcast_id BIGINT NOT NULL REFERENCES broadcasts(id) ON DELETE CASCADE,
                        recipient_id BIGINT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'sending', 'sent', 'failed', 'cancelled')),
                        attempts INTEGER NOT NULL DEFAULT 0,
                        next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        telegram_message_id BIGINT,
                        last_error TEXT,
                        sent_at TIMESTAMPTZ,
                        PRIMARY KEY (broadcast_id, recipient_id)
                    )
                """)
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS broadcast_deliveries_due_idx
                    ON broadcast_deliveries (next_attempt_at, broadcast_id)
                    WHERE status IN ('pending', 'sending')
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS chat_messages (
                        id BIGSERIAL PRIMARY KEY,
                        group_id BIGINT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
                        sender_id BIGINT NOT NULL,
                        recipient_id BIGINT NOT NULL,
                        kind TEXT NOT NULL CHECK (kind IN ('text', 'reaction')),
                        body TEXT NOT NULL,
                        language TEXT NOT NULL DEFAULT 'ru',
                        draw_generation BIGINT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'sending'
                            CHECK (status IN ('pending', 'sending', 'sent', 'failed')),
                        attempts INTEGER NOT NULL DEFAULT 0,
                        next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT (CURRENT_TIMESTAMP + INTERVAL '60 seconds'),
                        telegram_message_id BIGINT,
                        reply_to_message_id BIGINT REFERENCES chat_messages(id),
                        source_message_id BIGINT,
                        can_react BOOLEAN NOT NULL DEFAULT FALSE,
                        last_error TEXT,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        sent_at TIMESTAMPTZ
                    )
                """)
                cursor.execute("""
                    ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS
                    reply_to_message_id BIGINT REFERENCES chat_messages(id)
                """)
                cursor.execute("""
                    ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS
                    can_react BOOLEAN NOT NULL DEFAULT FALSE
                """)
                cursor.execute("""
                    ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS source_message_id BIGINT
                """)
                cursor.execute("""
                    UPDATE chat_messages SET can_react = FALSE
                    WHERE kind = 'text' AND source_message_id IS NULL AND can_react = TRUE
                """)
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS chat_messages_delivery_idx
                    ON chat_messages (next_attempt_at, id)
                    WHERE status IN ('pending', 'sending')
                """)
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS chat_messages_sender_time_idx
                    ON chat_messages (group_id, sender_id, created_at DESC)
                """)
                cursor.execute("""
                    CREATE UNIQUE INDEX IF NOT EXISTS chat_messages_one_reaction_idx
                    ON chat_messages (reply_to_message_id)
                    WHERE kind = 'reaction' AND reply_to_message_id IS NOT NULL
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS oracle_bets (
                        group_id BIGINT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
                        draw_generation BIGINT NOT NULL,
                        bettor_id BIGINT NOT NULL,
                        candidate_id BIGINT NOT NULL,
                        amount NUMERIC(9,2) NOT NULL CONSTRAINT oracle_bets_amount_check CHECK (amount > 0 AND amount <= 1000000),
                        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (group_id, draw_generation, bettor_id, candidate_id),
                        CHECK (bettor_id <> candidate_id)
                    )
                """)
                cursor.execute("ALTER TABLE oracle_bets DROP CONSTRAINT IF EXISTS oracle_bets_amount_check")
                cursor.execute("""
                    ALTER TABLE oracle_bets ADD CONSTRAINT oracle_bets_amount_check
                    CHECK (amount > 0 AND amount <= 1000000)
                """)
                cursor.execute("ALTER TABLE oracle_bets ALTER COLUMN amount TYPE NUMERIC(9,2)")
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS game_wallets (
                        group_id BIGINT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
                        user_id BIGINT NOT NULL,
                        balance_cents BIGINT NOT NULL DEFAULT 100000 CHECK (balance_cents >= 0),
                        PRIMARY KEY (group_id, user_id)
                    )
                """)
                cursor.execute("""
                    INSERT INTO game_wallets (group_id, user_id)
                    SELECT group_id, user_id FROM participants
                    ON CONFLICT DO NOTHING
                """)
                cursor.execute("""
                    SELECT group_id, draw_generation, is_assigned, oracle_revealed
                    FROM groups WHERE wallet_migrated = FALSE FOR UPDATE
                """)
                for group_id, generation, assigned, revealed in cursor.fetchall():
                    if assigned:
                        cursor.execute("SELECT count(*) FROM participants WHERE group_id = %s AND assigned_to IS NOT NULL", (group_id,))
                        multiplier = max(0, cursor.fetchone()[0] - 1)
                        cursor.execute("""
                            SELECT b.bettor_id, SUM(b.amount),
                                   SUM(CASE WHEN santa.assigned_to = b.bettor_id THEN b.amount ELSE 0 END)
                            FROM oracle_bets b LEFT JOIN participants santa
                              ON santa.group_id = b.group_id AND santa.user_id = b.candidate_id
                            WHERE b.group_id = %s AND b.draw_generation = %s
                            GROUP BY b.bettor_id
                        """, (group_id, generation))
                        for bettor_id, total, correct in cursor.fetchall():
                            delta = cents(correct * multiplier if revealed else 0) - cents(total)
                            cursor.execute("""
                                UPDATE game_wallets SET balance_cents = balance_cents + %s
                                WHERE group_id = %s AND user_id = %s
                            """, (delta, group_id, bettor_id))
                    cursor.execute("UPDATE groups SET wallet_migrated = TRUE WHERE group_id = %s", (group_id,))
                cursor.execute("ALTER TABLE groups ALTER COLUMN wallet_migrated SET DEFAULT TRUE")
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS rps_matches (
                        id BIGSERIAL PRIMARY KEY,
                        group_id BIGINT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
                        challenger_id BIGINT NOT NULL,
                        opponent_id BIGINT NOT NULL,
                        stake_cents BIGINT NOT NULL CHECK (stake_cents > 0 AND stake_cents <= 100000000),
                        status TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'betting', 'active', 'resolved', 'declined', 'cancelled', 'expired')),
                        challenger_move TEXT CHECK (challenger_move IN ('rock', 'paper', 'scissors')),
                        opponent_move TEXT CHECK (opponent_move IN ('rock', 'paper', 'scissors')),
                        winner_id BIGINT,
                        draw_bets_enabled BOOLEAN NOT NULL DEFAULT TRUE,
                        betting_until TIMESTAMPTZ,
                        expires_at TIMESTAMPTZ NOT NULL DEFAULT (CURRENT_TIMESTAMP + INTERVAL '1 hour'),
                        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        resolved_at TIMESTAMPTZ,
                        CHECK (challenger_id <> opponent_id)
                    )
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS rps_bets (
                        match_id BIGINT NOT NULL REFERENCES rps_matches(id) ON DELETE CASCADE,
                        bettor_id BIGINT NOT NULL,
                        side_id BIGINT NOT NULL,
                        amount_cents BIGINT NOT NULL CHECK (amount_cents > 0 AND amount_cents <= 100000000),
                        payout_cents BIGINT NOT NULL DEFAULT 0,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (match_id, bettor_id)
                    )
                """)
                cursor.execute("CREATE INDEX IF NOT EXISTS rps_matches_group_status_idx ON rps_matches (group_id, status, created_at DESC)")
                cursor.execute("ALTER TABLE rps_matches ADD COLUMN IF NOT EXISTS draw_bets_enabled BOOLEAN NOT NULL DEFAULT FALSE")
                cursor.execute("ALTER TABLE rps_matches ALTER COLUMN draw_bets_enabled SET DEFAULT TRUE")
                cursor.execute("""
                    ALTER TABLE rps_matches ALTER COLUMN expires_at
                    SET DEFAULT (CURRENT_TIMESTAMP + INTERVAL '1 hour')
                """)
                cursor.execute("""
                    UPDATE rps_matches SET expires_at = CASE
                        WHEN status = 'pending' THEN created_at + INTERVAL '1 hour'
                        ELSE COALESCE(betting_until + INTERVAL '59 minutes',
                                      created_at + INTERVAL '1 hour')
                    END
                    WHERE status IN ('pending', 'betting', 'active')
                      AND expires_at > CASE
                          WHEN status = 'pending' THEN created_at + INTERVAL '1 hour'
                          ELSE COALESCE(betting_until + INTERVAL '59 minutes',
                                        created_at + INTERVAL '1 hour')
                      END
                """)

                install_activity_schema(cursor)

                conn.commit()
                logger.info("Database tables initialized")

    @staticmethod
    def pick_player_emoji(cursor, group_id: int) -> str:
        cursor.execute("SELECT avatar_emoji FROM participants WHERE group_id = %s", (group_id,))
        used = {row[0] for row in cursor.fetchall() if row[0]}
        choices = [item for item in PLAYER_EMOJIS if item not in used]
        return secrets.choice(choices or PLAYER_EMOJIS)

    def configure_single_game(self, admin_id: int) -> int:
        """Use the admin's oldest private game and retain entrants from old rooms."""
        with self.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT group_id FROM groups
                    WHERE is_private_room = TRUE AND admin_id = %s
                    ORDER BY created_at, group_id LIMIT 1 FOR UPDATE
                """, (admin_id,))
                row = cursor.fetchone()
                if row:
                    game_id = row[0]
                    cursor.execute("UPDATE groups SET title = %s WHERE group_id = %s",
                                   ("Тайный Санта", game_id))
                else:
                    cursor.execute("""
                        INSERT INTO groups (group_id, admin_id, title, is_private_room)
                        VALUES (nextval('secret_santa_room_id_seq'), %s, %s, TRUE)
                        RETURNING group_id
                    """, (admin_id, "Тайный Санта"))
                    game_id = cursor.fetchone()[0]
                cursor.execute("SELECT is_assigned FROM groups WHERE group_id = %s", (game_id,))
                if not cursor.fetchone()[0]:
                    cursor.execute("""
                        INSERT INTO participants (group_id, user_id, username, first_name, wish, nickname, ready, avatar_emoji)
                        SELECT %s, p.user_id, p.username, p.first_name, p.wish, p.nickname, p.ready, p.avatar_emoji
                        FROM participants p JOIN groups g ON g.group_id = p.group_id
                        WHERE g.is_private_room = TRUE AND g.group_id <> %s AND g.is_assigned = FALSE
                        ON CONFLICT (group_id, user_id) DO NOTHING
                    """, (game_id, game_id))
                conn.commit()
        self.single_game_id = game_id
        logger.info("Single game configured: %s", game_id)
        return game_id

    def join_single_game(self, user_id: int, username: Optional[str], first_name: Optional[str]) -> str:
        """Register a bot visitor as pending until they press Done."""
        game_id = self.single_game_id
        if game_id is None:
            return "error"
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT is_assigned FROM groups WHERE group_id = %s FOR UPDATE", (game_id,))
                    row = cursor.fetchone()
                    if not row:
                        return "error"
                    cursor.execute("SELECT 1 FROM participants WHERE group_id = %s AND user_id = %s",
                                   (game_id, user_id))
                    if cursor.fetchone():
                        cursor.execute("""
                            UPDATE participants SET username = %s, first_name = %s
                            WHERE group_id = %s AND user_id = %s
                        """, (username, first_name, game_id, user_id))
                        conn.commit()
                        return "already"
                    if row[0]:
                        return "closed"
                    cursor.execute("""
                        INSERT INTO participants (group_id, user_id, username, first_name, ready, avatar_emoji)
                        VALUES (%s, %s, %s, %s, FALSE, %s)
                    """, (game_id, user_id, username, first_name,
                          self.pick_player_emoji(cursor, game_id)))
                    cursor.execute("INSERT INTO game_wallets (group_id, user_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                                   (game_id, user_id))
                    conn.commit()
                    return "joined"
        except psycopg.Error as exc:
            logger.error("Could not register participant in single game: %s", exc)
            return "error"

    def create_group(self, group_id: int, admin_id: int) -> bool:
        """Create a new Secret Santa group"""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO groups (group_id, admin_id)
                        VALUES (%s, %s)
                        ON CONFLICT (group_id)
                        DO UPDATE SET admin_id = EXCLUDED.admin_id
                        """,
                        (group_id, admin_id)
                    )
                    conn.commit()
                    return True
        except psycopg.Error as e:
            logger.error(f"Error creating group {group_id}: {e}")
            return False

    def create_private_room(self, admin_id: int, username: Optional[str], first_name: Optional[str], title: str) -> Optional[int]:
        """Create a bot-only room; the organizer enters onboarding too."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    token = secrets.token_urlsafe(18)
                    cursor.execute("""
                        INSERT INTO groups (group_id, admin_id, title, is_private_room, invite_token)
                        VALUES (nextval('secret_santa_room_id_seq'), %s, %s, TRUE, %s)
                        RETURNING group_id
                    """, (admin_id, title, token))
                    group_id = cursor.fetchone()[0]
                    cursor.execute("""
                        INSERT INTO participants (group_id, user_id, username, first_name, ready, avatar_emoji)
                        VALUES (%s, %s, %s, %s, FALSE, %s)
                    """, (group_id, admin_id, username, first_name,
                          self.pick_player_emoji(cursor, group_id)))
                    conn.commit()
                    return group_id
        except psycopg.Error as e:
            logger.error("Error creating private room for %s: %s", admin_id, e)
            return None

    def get_room_meta(self, group_id: int) -> Optional[Tuple]:
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT title, is_private_room, admin_id FROM groups WHERE group_id = %s", (group_id,))
                    return cursor.fetchone()
        except psycopg.Error as e:
            logger.error("Error getting room metadata for %s: %s", group_id, e)
            return None

    def get_group(self, group_id: int) -> Optional[Tuple]:
        """Get group information"""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT group_id, admin_id, event_date, max_price, language, is_assigned
                        FROM groups WHERE group_id = %s
                        """,
                        (group_id,)
                    )
                    result = cursor.fetchone()
                    return result
        except psycopg.Error as e:
            logger.error(f"Error getting group {group_id}: {e}")
            return None

    def get_invite_token(self, group_id: int) -> Optional[str]:
        """Return a stable, unguessable invite token for an existing game."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT invite_token FROM groups WHERE group_id = %s FOR UPDATE", (group_id,))
                    row = cursor.fetchone()
                    if not row:
                        return None
                    token = row[0]
                    if not token:
                        token = secrets.token_urlsafe(18)
                        cursor.execute("UPDATE groups SET invite_token = %s WHERE group_id = %s", (token, group_id))
                    conn.commit()
                    return token
        except psycopg.Error as e:
            logger.error("Error creating invite token for group %s: %s", group_id, e)
            return None

    def rotate_invite_token(self, group_id: int) -> Optional[str]:
        """Invalidate the old link and return a new one."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    token = secrets.token_urlsafe(18)
                    cursor.execute("UPDATE groups SET invite_token = %s WHERE group_id = %s RETURNING invite_token", (token, group_id))
                    row = cursor.fetchone()
                    conn.commit()
                    return row[0] if row else None
        except psycopg.Error as e:
            logger.error("Error rotating invite token for group %s: %s", group_id, e)
            return None

    def join_by_token(self, token: str, user_id: int, username: Optional[str], first_name: Optional[str]) -> Tuple[str, Optional[int]]:
        """Join atomically with the draw. Returns joined/already/closed/invalid/error."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT group_id, is_assigned FROM groups WHERE invite_token = %s FOR UPDATE", (token,))
                    row = cursor.fetchone()
                    if not row:
                        return "invalid", None
                    group_id, assigned = row
                    cursor.execute("SELECT 1 FROM participants WHERE group_id = %s AND user_id = %s", (group_id, user_id))
                    if cursor.fetchone():
                        cursor.execute("""
                            UPDATE participants SET username = %s, first_name = %s
                            WHERE group_id = %s AND user_id = %s
                        """, (username, first_name, group_id, user_id))
                        conn.commit()
                        return "already", group_id
                    if assigned:
                        return "closed", group_id
                    cursor.execute("""
                        INSERT INTO participants (group_id, user_id, username, first_name, ready, avatar_emoji)
                        VALUES (%s, %s, %s, %s, FALSE, %s) ON CONFLICT (group_id, user_id) DO NOTHING
                        RETURNING user_id
                    """, (group_id, user_id, username, first_name,
                          self.pick_player_emoji(cursor, group_id)))
                    inserted = cursor.fetchone()
                    conn.commit()
                    return ("joined" if inserted else "already"), group_id
        except psycopg.Error as e:
            logger.error("Error joining by invite token: %s", e)
            return "error", None

    def get_participating_groups(self, user_id: int) -> List[Tuple]:
        """List all games for the private menu, including games before the draw."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT g.group_id, g.event_date, g.max_price, g.language, g.is_assigned,
                               p.wish, p.ready, p.nickname, p.avatar_emoji
                        FROM participants p JOIN groups g ON g.group_id = p.group_id
                        WHERE p.user_id = %s ORDER BY g.created_at DESC, g.group_id DESC
                    """, (user_id,))
                    return cursor.fetchall()
        except psycopg.Error as e:
            logger.error("Error listing games for user %s: %s", user_id, e)
            return []

    def get_room_participants(self, group_id: int) -> List[Tuple]:
        """Return the public roster with nicknames and readiness."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT user_id, username, first_name, nickname, ready, avatar_emoji
                        FROM participants WHERE group_id = %s
                        ORDER BY ready DESC, first_name, user_id
                    """, (group_id,))
                    return cursor.fetchall()
        except psycopg.Error as e:
            logger.error("Error listing room participants for %s: %s", group_id, e)
            return []

    def get_ready_participants(self, group_id: int) -> List[Tuple]:
        """Return participants who completed their gift preparation."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT user_id, username, first_name, assigned_to
                        FROM participants WHERE group_id = %s AND ready = TRUE
                    """, (group_id,))
                    return cursor.fetchall()
        except psycopg.Error as e:
            logger.error("Error listing ready participants for %s: %s", group_id, e)
            return []

    def get_excluded_pairs(self) -> List[Tuple[int, int]]:
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT user_a, user_b FROM excluded_pairs WHERE group_id = %s ORDER BY user_a, user_b",
                                   (self.single_game_id,))
                    return cursor.fetchall()
        except psycopg.Error as exc:
            logger.error("Could not list excluded pairs: %s", exc)
            return []

    def add_excluded_pair(self, admin_id: int, first: int, second: int) -> str:
        if first == second or self.single_game_id is None:
            return "invalid"
        a, b = sorted((first, second))
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT admin_id, is_assigned FROM groups WHERE group_id = %s FOR UPDATE",
                                   (self.single_game_id,))
                    state = cursor.fetchone()
                    if not state or state[0] != admin_id:
                        return "forbidden"
                    if state[1]:
                        return "closed"
                    cursor.execute("""
                        SELECT COUNT(*) FROM participants
                        WHERE group_id = %s AND user_id IN (%s, %s)
                    """, (self.single_game_id, a, b))
                    if cursor.fetchone()[0] != 2:
                        return "invalid"
                    cursor.execute("""
                        INSERT INTO excluded_pairs (group_id, user_a, user_b)
                        VALUES (%s, %s, %s) ON CONFLICT DO NOTHING
                    """, (self.single_game_id, a, b))
                    added = cursor.rowcount > 0
                    conn.commit()
                    return "added" if added else "already"
        except psycopg.Error as exc:
            logger.error("Could not add excluded pair: %s", exc)
            return "error"

    def remove_excluded_pair(self, admin_id: int, first: int, second: int) -> bool:
        a, b = sorted((first, second))
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT admin_id, is_assigned FROM groups WHERE group_id = %s FOR UPDATE",
                                   (self.single_game_id,))
                    state = cursor.fetchone()
                    if not state or state[0] != admin_id or state[1]:
                        return False
                    cursor.execute("DELETE FROM excluded_pairs WHERE group_id = %s AND user_a = %s AND user_b = %s",
                                   (self.single_game_id, a, b))
                    removed = cursor.rowcount > 0
                    conn.commit()
                    return removed
        except psycopg.Error as exc:
            logger.error("Could not remove excluded pair: %s", exc)
            return False

    def can_assign_single_game(self) -> bool:
        users = [row[0] for row in self.get_room_participants(self.single_game_id)]
        return make_assignments(users, self.get_excluded_pairs()) is not None

    def get_readiness_deadline(self):
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT readiness_deadline FROM groups WHERE group_id = %s",
                                   (self.single_game_id,))
                    row = cursor.fetchone()
                    return row[0] if row else None
        except psycopg.Error as exc:
            logger.error("Could not read readiness deadline: %s", exc)
            return None

    def set_readiness_deadline(self, admin_id: int, deadline) -> bool:
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        UPDATE groups SET readiness_deadline = %s, reminder_stage = 0
                        WHERE group_id = %s AND admin_id = %s AND is_assigned = FALSE
                    """, (deadline, self.single_game_id, admin_id))
                    changed = cursor.rowcount > 0
                    conn.commit()
                    return changed
        except psycopg.Error as exc:
            logger.error("Could not set readiness deadline: %s", exc)
            return False

    def claim_due_reminder(self):
        """Return (stage, deadline) once per stage, including across restarts."""
        if self.single_game_id is None:
            return None
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT readiness_deadline, reminder_stage, is_assigned
                        FROM groups WHERE group_id = %s FOR UPDATE
                    """, (self.single_game_id,))
                    row = cursor.fetchone()
                    if not row or not row[0] or row[2]:
                        return None
                    deadline, current_stage, _ = row
                    now = datetime.now(timezone.utc)
                    stage = 2 if now >= deadline else 1 if now >= deadline - timedelta(days=1) else 0
                    if stage <= current_stage:
                        return None
                    cursor.execute("UPDATE groups SET reminder_stage = %s WHERE group_id = %s",
                                   (stage, self.single_game_id))
                    conn.commit()
                    return stage, deadline
        except psycopg.Error as exc:
            logger.error("Could not claim readiness reminder: %s", exc)
            return None

    def set_nickname(self, group_id: int, user_id: int, nickname: str) -> bool:
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        UPDATE participants SET nickname = %s
                        WHERE group_id = %s AND user_id = %s
                    """, (nickname, group_id, user_id))
                    conn.commit()
                    return cursor.rowcount > 0
        except psycopg.Error as e:
            logger.error("Error setting nickname for %s in %s: %s", user_id, group_id, e)
            return False

    def mark_ready(self, group_id: int, user_id: int) -> str:
        """Return ready/already/closed/not_member/error. Serialize with the draw."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT is_assigned FROM groups WHERE group_id = %s FOR UPDATE", (group_id,))
                    row = cursor.fetchone()
                    if not row:
                        return "not_member"
                    cursor.execute("SELECT ready FROM participants WHERE group_id = %s AND user_id = %s", (group_id, user_id))
                    participant = cursor.fetchone()
                    if not participant:
                        return "not_member"
                    if participant[0]:
                        return "already"
                    if row[0]:
                        return "closed"
                    cursor.execute("UPDATE participants SET ready = TRUE WHERE group_id = %s AND user_id = %s", (group_id, user_id))
                    conn.commit()
                    return "ready"
        except psycopg.Error as e:
            logger.error("Error marking %s ready in %s: %s", user_id, group_id, e)
            return "error"

    def update_group_settings(self, group_id: int, event_date: Optional[str] = None, max_price: Optional[float] = None) -> bool:
        """Update group settings"""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    if event_date is not None:
                        cursor.execute(
                            "UPDATE groups SET event_date = %s WHERE group_id = %s",
                            (event_date, group_id)
                        )

                    if max_price is not None:
                        cursor.execute(
                            "UPDATE groups SET max_price = %s WHERE group_id = %s",
                            (max_price, group_id)
                        )

                    conn.commit()
                    return True
        except psycopg.Error as e:
            logger.error(f"Error updating group settings for {group_id}: {e}")
            return False

    def add_participant(self, group_id: int, user_id: int, username: Optional[str], first_name: Optional[str]) -> bool:
        """Add a participant to a group"""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT is_assigned FROM groups WHERE group_id = %s FOR UPDATE", (group_id,))
                    row = cursor.fetchone()
                    if not row or row[0]:
                        return False
                    cursor.execute(
                        """
                        INSERT INTO participants (group_id, user_id, username, first_name, avatar_emoji)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (group_id, user_id) DO NOTHING
                        """,
                        (group_id, user_id, username, first_name,
                         self.pick_player_emoji(cursor, group_id))
                    )
                    conn.commit()
                    return cursor.rowcount > 0
        except psycopg.Error as e:
            logger.error(f"Error adding participant {user_id} to group {group_id}: {e}")
            return False

    def get_participants(self, group_id: int) -> List[Tuple]:
        """Get all participants in a group"""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT user_id, username, first_name, assigned_to
                        FROM participants WHERE group_id = %s
                        """,
                        (group_id,)
                    )
                    results = cursor.fetchall()
                    return results
        except psycopg.Error as e:
            logger.error(f"Error getting participants for group {group_id}: {e}")
            return []

    def assign_secret_santas(self, group_id: int) -> bool:
        """Assign every current entrant without self-pairs or excluded pairs."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT is_assigned FROM groups WHERE group_id = %s FOR UPDATE", (group_id,))
                    state = cursor.fetchone()
                    if not state or state[0]:
                        return False
                    # Get all participants
                    cursor.execute("SELECT user_id FROM participants WHERE group_id = %s", (group_id,))
                    participants = [row[0] for row in cursor.fetchall()]

                    if len(participants) < 2:
                        return False

                    cursor.execute("SELECT user_a, user_b FROM excluded_pairs WHERE group_id = %s", (group_id,))
                    assignments = make_assignments(participants, cursor.fetchall())
                    if assignments is None:
                        return False

                    # Save assignments
                    for giver, receiver in assignments.items():
                        cursor.execute(
                            """
                            UPDATE participants
                            SET assigned_to = %s
                            WHERE group_id = %s AND user_id = %s
                            """,
                            (receiver, group_id, giver)
                        )

                    # Mark group as assigned
                    cursor.execute("""
                        UPDATE groups SET is_assigned = TRUE,
                            draw_generation = draw_generation + 1, oracle_revealed = FALSE
                        WHERE group_id = %s RETURNING draw_generation
                    """, (group_id,))
                    generation = cursor.fetchone()[0]
                    if group_id == self.single_game_id:
                        cursor.execute("""
                            INSERT INTO draw_notifications (group_id, draw_generation, user_id, was_ready)
                            SELECT group_id, %s, user_id, ready FROM participants
                            WHERE group_id = %s
                            ON CONFLICT DO NOTHING
                        """, (generation, group_id))

                    conn.commit()
                    logger.info(f"Secret Santas assigned for group {group_id}")
                    return True
        except psycopg.Error as e:
            logger.error(f"Error assigning secret santas for group {group_id}: {e}")
            return False

    def assign_remaining_single_game(self, admin_id: int):
        """Add unassigned entrants to the current draw without changing existing pairs."""
        group_id = self.single_game_id
        if group_id is None:
            return "closed", 0
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT admin_id, is_assigned, draw_generation, oracle_revealed
                        FROM groups WHERE group_id = %s FOR UPDATE
                    """, (group_id,))
                    state = cursor.fetchone()
                    if not state or state[0] != admin_id or not state[1]:
                        return "closed", 0
                    cursor.execute("""
                        SELECT user_id, assigned_to FROM participants
                        WHERE group_id = %s ORDER BY user_id FOR UPDATE
                    """, (group_id,))
                    rows = cursor.fetchall()
                    pending = [user_id for user_id, receiver_id in rows if receiver_id is None]
                    if not pending:
                        return "nothing", 0
                    assigned_givers = {user_id for user_id, receiver_id in rows if receiver_id is not None}
                    existing_targets = [receiver_id for _, receiver_id in rows if receiver_id is not None]
                    if len(pending) < 2 or set(existing_targets) != assigned_givers or state[3]:
                        return "conflict", len(pending)
                    cursor.execute("""
                        SELECT 1 FROM oracle_bets
                        WHERE group_id = %s AND draw_generation = %s LIMIT 1
                    """, (group_id, state[2]))
                    if cursor.fetchone():
                        return "conflict", len(pending)
                    cursor.execute("SELECT user_a, user_b FROM excluded_pairs WHERE group_id = %s", (group_id,))
                    assignments = make_assignments(pending, cursor.fetchall())
                    if assignments is None:
                        return "conflict", len(pending)
                    for giver, receiver in assignments.items():
                        cursor.execute("""
                            UPDATE participants SET assigned_to = %s
                            WHERE group_id = %s AND user_id = %s AND assigned_to IS NULL
                        """, (receiver, group_id, giver))
                        if cursor.rowcount != 1:
                            raise psycopg.Error("entrant assignment changed during the draw")
                    cursor.execute("""
                        INSERT INTO draw_notifications
                            (group_id, draw_generation, user_id, was_ready)
                        SELECT group_id, %s, user_id, ready FROM participants
                        WHERE group_id = %s AND user_id = ANY(%s)
                        ON CONFLICT (group_id, draw_generation, user_id)
                        DO UPDATE SET status = 'pending', attempts = 0,
                            next_attempt_at = CURRENT_TIMESTAMP,
                            telegram_message_id = NULL, last_error = NULL, sent_at = NULL
                    """, (state[2], group_id, pending))
                    conn.commit()
                    logger.info("Assigned %s remaining entrants in group %s", len(pending), group_id)
                    return "assigned", len(pending)
        except psycopg.Error as exc:
            logger.error("Could not assign remaining entrants: %s", exc)
            return "error", 0

    def reset_single_game_draw(self, admin_id: int) -> bool:
        """Cancel assignments while keeping participants, readiness and wishes."""
        game_id = self.single_game_id
        if game_id is None:
            return False
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT admin_id, is_assigned, draw_generation, oracle_revealed FROM groups
                        WHERE group_id = %s FOR UPDATE
                    """, (game_id,))
                    row = cursor.fetchone()
                    if not row or row[0] != admin_id or not row[1]:
                        return False
                    if not row[3]:
                        cursor.execute("""
                            SELECT bettor_id, SUM(amount) FROM oracle_bets
                            WHERE group_id = %s AND draw_generation = %s GROUP BY bettor_id
                        """, (game_id, row[2]))
                        for bettor_id, total in cursor.fetchall():
                            cursor.execute("""
                                UPDATE game_wallets SET balance_cents = balance_cents + %s
                                WHERE group_id = %s AND user_id = %s
                            """, (cents(total), game_id, bettor_id))
                    cursor.execute("UPDATE participants SET assigned_to = NULL WHERE group_id = %s", (game_id,))
                    cursor.execute("UPDATE groups SET is_assigned = FALSE, oracle_revealed = FALSE WHERE group_id = %s", (game_id,))
                    cursor.execute("""
                        UPDATE draw_notifications SET status = 'cancelled'
                        WHERE group_id = %s AND draw_generation = %s
                          AND status IN ('pending', 'sending')
                    """, (game_id, row[2]))
                    conn.commit()
                    return True
        except psycopg.Error as exc:
            logger.error("Could not reset single game draw: %s", exc)
            return False

    def claim_draw_notification(self, group_id: int):
        """Reserve one due draw notice; an interrupted send becomes due again."""
        with self.get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cursor:
                cursor.execute("""
                    WITH due AS (
                        SELECT n.group_id, n.draw_generation, n.user_id
                        FROM draw_notifications n JOIN groups g USING (group_id)
                        WHERE n.group_id = %s AND g.is_assigned = TRUE
                          AND g.draw_generation = n.draw_generation
                          AND n.status IN ('pending', 'sending')
                          AND n.next_attempt_at <= CURRENT_TIMESTAMP
                        ORDER BY n.next_attempt_at, n.user_id
                        FOR UPDATE OF n SKIP LOCKED LIMIT 1
                    )
                    UPDATE draw_notifications n SET status = 'sending',
                        attempts = n.attempts + 1,
                        next_attempt_at = CURRENT_TIMESTAMP + INTERVAL '60 seconds'
                    FROM due
                    WHERE n.group_id = due.group_id
                      AND n.draw_generation = due.draw_generation
                      AND n.user_id = due.user_id
                    RETURNING n.group_id, n.draw_generation, n.user_id,
                              n.was_ready, n.attempts
                """, (group_id,))
                notice = cursor.fetchone()
            conn.commit()
            return notice

    def finish_draw_notification(self, notice, message_id=None, error=None, permanent=False):
        """Record Telegram's response for this exact send attempt."""
        with self.get_connection() as conn:
            with conn.cursor() as cursor:
                if error is None:
                    cursor.execute("""
                        UPDATE draw_notifications SET status = 'sent',
                            telegram_message_id = %s, sent_at = CURRENT_TIMESTAMP,
                            last_error = NULL
                        WHERE group_id = %s AND draw_generation = %s AND user_id = %s
                          AND status = 'sending' AND attempts = %s
                    """, (message_id, notice['group_id'], notice['draw_generation'],
                          notice['user_id'], notice['attempts']))
                else:
                    delay = min(3600, 30 * 2 ** min(notice['attempts'] - 1, 7))
                    cursor.execute("""
                        UPDATE draw_notifications SET status = %s,
                            next_attempt_at = CURRENT_TIMESTAMP + make_interval(secs => %s),
                            last_error = %s
                        WHERE group_id = %s AND draw_generation = %s AND user_id = %s
                          AND status = 'sending' AND attempts = %s
                    """, ('failed' if permanent else 'pending', delay, str(error)[:300],
                          notice['group_id'], notice['draw_generation'], notice['user_id'],
                          notice['attempts']))
                changed = cursor.rowcount > 0
            conn.commit()
            return changed

    def draw_notification_counts(self, group_id: int, generation: int):
        with self.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT status, count(*) FROM draw_notifications
                    WHERE group_id = %s AND draw_generation = %s GROUP BY status
                """, (group_id, generation))
                return dict(cursor.fetchall())

    def get_oracle_state(self, group_id: int, user_id: int):
        try:
            with self.get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cursor:
                    cursor.execute("""
                        SELECT g.is_assigned, g.draw_generation, g.oracle_revealed,
                               p.assigned_to IS NOT NULL AS participant_assigned,
                               CASE WHEN g.oracle_revealed THEN (
                                   SELECT santa.user_id FROM participants santa
                                   WHERE santa.group_id = g.group_id AND santa.assigned_to = %s
                               ) ELSE NULL END AS actual_santa_id
                        FROM groups g LEFT JOIN participants p
                            ON p.group_id = g.group_id AND p.user_id = %s
                        WHERE g.group_id = %s
                    """, (user_id, user_id, group_id))
                    return cursor.fetchone()
        except psycopg.Error as exc:
            logger.error("Could not read Oracle state: %s", exc)
            return None

    def get_oracle_bets(self, group_id: int, draw_generation: int, bettor_id: int):
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT candidate_id, amount FROM oracle_bets
                        WHERE group_id = %s AND draw_generation = %s AND bettor_id = %s
                    """, (group_id, draw_generation, bettor_id))
                    return dict(cursor.fetchall())
        except psycopg.Error as exc:
            logger.error("Could not read Oracle bets: %s", exc)
            return None

    def get_all_oracle_bets(self, group_id: int, draw_generation: int):
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT bettor_id, candidate_id, amount FROM oracle_bets
                        WHERE group_id = %s AND draw_generation = %s
                    """, (group_id, draw_generation))
                    return cursor.fetchall()
        except psycopg.Error as exc:
            logger.error("Could not read Oracle leaderboard: %s", exc)
            return None

    @staticmethod
    def ensure_wallet_row(cursor, group_id: int, user_id: int):
        cursor.execute("SELECT 1 FROM participants WHERE group_id = %s AND user_id = %s", (group_id, user_id))
        if not cursor.fetchone():
            return False
        cursor.execute("""
            INSERT INTO game_wallets (group_id, user_id) VALUES (%s, %s)
            ON CONFLICT DO NOTHING
        """, (group_id, user_id))
        return True

    def get_wallet_balance(self, group_id: int, user_id: int):
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    if not self.ensure_wallet_row(cursor, group_id, user_id):
                        return None
                    cursor.execute("SELECT balance_cents FROM game_wallets WHERE group_id = %s AND user_id = %s",
                                   (group_id, user_id))
                    balance = cursor.fetchone()[0]
                    conn.commit()
                    return Decimal(balance) / 100
        except psycopg.Error as exc:
            logger.error("Could not read game wallet: %s", exc)
            return None

    def get_room_wallet_balances(self, group_id: int):
        """Available balances for the public room roster in one query."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT p.user_id, COALESCE(w.balance_cents, 100000)
                        FROM participants p LEFT JOIN game_wallets w
                          ON w.group_id = p.group_id AND w.user_id = p.user_id
                        WHERE p.group_id = %s
                    """, (group_id,))
                    return {user_id: Decimal(cents) / 100 for user_id, cents in cursor.fetchall()}
        except psycopg.Error as exc:
            logger.error("Could not read room wallets: %s", exc)
            return None

    def set_oracle_bet(self, group_id: int, bettor_id: int, candidate_id: int, amount: Decimal,
                       expected_generation: int) -> str:
        if bettor_id == candidate_id or amount < 0 or amount > MAX_STAKE:
            return "invalid"
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT is_assigned, oracle_revealed, draw_generation FROM groups
                        WHERE group_id = %s FOR UPDATE
                    """, (group_id,))
                    state = cursor.fetchone()
                    if not state or not state[0] or state[1] or state[2] != expected_generation:
                        return "closed"
                    generation = state[2]
                    cursor.execute("""
                        SELECT user_id FROM participants
                        WHERE group_id = %s AND assigned_to IS NOT NULL AND user_id IN (%s, %s)
                    """, (group_id, bettor_id, candidate_id))
                    if len(cursor.fetchall()) != 2:
                        return "invalid"
                    if not self.ensure_wallet_row(cursor, group_id, bettor_id):
                        return "invalid"
                    cursor.execute("""
                        SELECT balance_cents FROM game_wallets
                        WHERE group_id = %s AND user_id = %s FOR UPDATE
                    """, (group_id, bettor_id))
                    balance_cents = cursor.fetchone()[0]
                    cursor.execute("""
                        SELECT amount FROM oracle_bets
                        WHERE group_id = %s AND draw_generation = %s
                          AND bettor_id = %s AND candidate_id = %s
                    """, (group_id, generation, bettor_id, candidate_id))
                    old_row = cursor.fetchone()
                    old_amount = old_row[0] if old_row else Decimal("0")
                    delta = cents(amount - old_amount)
                    if delta > balance_cents:
                        return "budget"
                    cursor.execute("""
                        UPDATE game_wallets SET balance_cents = balance_cents - %s
                        WHERE group_id = %s AND user_id = %s
                    """, (delta, group_id, bettor_id))
                    if amount == 0:
                        cursor.execute("""
                            DELETE FROM oracle_bets
                            WHERE group_id = %s AND draw_generation = %s
                              AND bettor_id = %s AND candidate_id = %s
                        """, (group_id, generation, bettor_id, candidate_id))
                        status = "removed"
                    else:
                        cursor.execute("""
                            INSERT INTO oracle_bets
                                (group_id, draw_generation, bettor_id, candidate_id, amount)
                            VALUES (%s, %s, %s, %s, %s)
                            ON CONFLICT (group_id, draw_generation, bettor_id, candidate_id)
                            DO UPDATE SET amount = EXCLUDED.amount, updated_at = CURRENT_TIMESTAMP
                        """, (group_id, generation, bettor_id, candidate_id, amount))
                        status = "saved"
                    conn.commit()
                    return status
        except psycopg.Error as exc:
            logger.error("Could not update Oracle bet: %s", exc)
            return "error"

    def reveal_oracle(self, group_id: int, admin_id: int) -> str:
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT admin_id, is_assigned, oracle_revealed, draw_generation FROM groups
                        WHERE group_id = %s FOR UPDATE
                    """, (group_id,))
                    state = cursor.fetchone()
                    if not state or state[0] != admin_id:
                        return "forbidden"
                    if not state[1]:
                        return "closed"
                    if state[2]:
                        return "already"
                    cursor.execute("SELECT count(*) FROM participants WHERE group_id = %s AND assigned_to IS NOT NULL", (group_id,))
                    multiplier = max(0, cursor.fetchone()[0] - 1)
                    cursor.execute("""
                        SELECT b.bettor_id, b.amount FROM oracle_bets b
                        JOIN participants santa ON santa.group_id = b.group_id
                          AND santa.user_id = b.candidate_id AND santa.assigned_to = b.bettor_id
                        WHERE b.group_id = %s AND b.draw_generation = %s
                    """, (group_id, state[3]))
                    for bettor_id, amount in cursor.fetchall():
                        cursor.execute("""
                            UPDATE game_wallets SET balance_cents = balance_cents + %s
                            WHERE group_id = %s AND user_id = %s
                        """, (cents(amount) * multiplier, group_id, bettor_id))
                    cursor.execute("UPDATE groups SET oracle_revealed = TRUE WHERE group_id = %s", (group_id,))
                    conn.commit()
                    return "revealed"
        except psycopg.Error as exc:
            logger.error("Could not reveal Oracle results: %s", exc)
            return "error"

    def queue_chat_message(self, group_id: int, sender_id: int, recipient_id: int,
                           kind: str, body: str, language: str, reply_to_id=None,
                           source_message_id=None):
        """Store a chat event before delivery, within the current draw."""
        if kind not in ("text", "reaction") or language not in ("ru", "en"):
            return None
        if kind == "reaction" and body != "❄️":
            return None
        pair_giver = recipient_id if kind == "text" else sender_id
        pair_recipient = sender_id if kind == "text" else recipient_id
        try:
            with self.get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cursor:
                    cursor.execute("""
                        SELECT is_assigned, draw_generation FROM groups
                        WHERE group_id = %s FOR UPDATE
                    """, (group_id,))
                    state = cursor.fetchone()
                    if not state or not state["is_assigned"]:
                        return None
                    cursor.execute("""
                        SELECT 1 FROM participants
                        WHERE group_id = %s AND user_id = %s AND assigned_to = %s
                    """, (group_id, pair_giver, pair_recipient))
                    if not cursor.fetchone():
                        return None
                    if kind == "reaction":
                        if reply_to_id is None:
                            cursor.execute("""
                                SELECT t.id FROM chat_messages t
                                WHERE t.group_id = %s AND t.sender_id = %s AND t.recipient_id = %s
                                  AND t.kind = 'text' AND t.status = 'sent' AND t.can_react = TRUE
                                  AND t.draw_generation = %s
                                  AND NOT EXISTS (
                                      SELECT 1 FROM chat_messages r
                                      WHERE r.kind = 'reaction' AND r.reply_to_message_id = t.id
                                  )
                                ORDER BY t.id DESC LIMIT 1
                            """, (group_id, recipient_id, sender_id, state["draw_generation"]))
                            reply = cursor.fetchone()
                            if not reply:
                                return {"no_unanswered": True}
                            reply_to_id = reply["id"]
                        else:
                            cursor.execute("""
                                SELECT id FROM chat_messages
                                WHERE id = %s AND group_id = %s AND sender_id = %s
                                  AND recipient_id = %s AND kind = 'text' AND status = 'sent'
                                  AND can_react = TRUE
                                  AND draw_generation = %s
                            """, (reply_to_id, group_id, recipient_id, sender_id,
                                  state["draw_generation"]))
                            if not cursor.fetchone():
                                return {"no_unanswered": True}
                            cursor.execute("""
                                SELECT 1 FROM chat_messages
                                WHERE kind = 'reaction' AND reply_to_message_id = %s
                            """, (reply_to_id,))
                            if cursor.fetchone():
                                return {"already_reacted": True}
                    cursor.execute("""
                        SELECT GREATEST(0, CEIL(EXTRACT(EPOCH FROM
                            (created_at + INTERVAL '10 seconds' - clock_timestamp()))))::INTEGER AS wait_seconds
                        FROM chat_messages
                        WHERE group_id = %s AND sender_id = %s
                        ORDER BY created_at DESC LIMIT 1
                    """, (group_id, sender_id))
                    last = cursor.fetchone()
                    if last and last["wait_seconds"] > 0:
                        return {"rate_limited": last["wait_seconds"]}
                    cursor.execute("""
                        INSERT INTO chat_messages
                            (group_id, sender_id, recipient_id, kind, body, language,
                             draw_generation, created_at, reply_to_message_id, can_react,
                             source_message_id)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, clock_timestamp(), %s, %s, %s)
                        RETURNING *
                    """, (group_id, sender_id, recipient_id, kind, body, language,
                          state["draw_generation"], reply_to_id,
                          kind == "text" and source_message_id is not None,
                          source_message_id))
                    message = cursor.fetchone()
                    conn.commit()
                    return message
        except psycopg.Error as exc:
            logger.error("Could not save chat message: %s", exc)
            return None

    def get_chat_source_message_id(self, message_id: int) -> Optional[int]:
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT source_message_id FROM chat_messages WHERE id = %s AND kind = 'text'",
                                   (message_id,))
                    row = cursor.fetchone()
                    return row[0] if row else None
        except psycopg.Error as exc:
            logger.error("Could not read source chat message ID: %s", exc)
            return None

    def chat_message_is_current(self, message) -> bool:
        pair_giver = message["recipient_id"] if message["kind"] == "text" else message["sender_id"]
        pair_recipient = message["sender_id"] if message["kind"] == "text" else message["recipient_id"]
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT g.is_assigned, g.draw_generation,
                               EXISTS (SELECT 1 FROM participants p
                                       WHERE p.group_id = g.group_id AND p.user_id = %s
                                         AND p.assigned_to = %s)
                        FROM groups g WHERE g.group_id = %s
                    """, (pair_giver, pair_recipient, message["group_id"]))
                    state = cursor.fetchone()
                    return bool(state and state[0] and state[1] == message["draw_generation"] and state[2])
        except psycopg.Error as exc:
            logger.error("Could not validate chat assignment: %s", exc)
            return None

    def claim_due_chat_message(self):
        """Claim one pending event; an expired sending lease is recoverable after a crash."""
        try:
            with self.get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cursor:
                    cursor.execute("""
                        SELECT id FROM chat_messages
                        WHERE status IN ('pending', 'sending') AND next_attempt_at <= CURRENT_TIMESTAMP
                        ORDER BY next_attempt_at, id FOR UPDATE SKIP LOCKED LIMIT 1
                    """)
                    row = cursor.fetchone()
                    if not row:
                        return None
                    cursor.execute("""
                        UPDATE chat_messages SET status = 'sending',
                            next_attempt_at = CURRENT_TIMESTAMP + INTERVAL '60 seconds'
                        WHERE id = %s RETURNING *
                    """, (row["id"],))
                    message = cursor.fetchone()
                    conn.commit()
                    return message
        except psycopg.Error as exc:
            logger.error("Could not claim queued chat message: %s", exc)
            return None

    def mark_chat_message_sent(self, message_id: int, telegram_message_id: int) -> bool:
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        UPDATE chat_messages SET status = 'sent', attempts = attempts + 1,
                            telegram_message_id = %s, sent_at = CURRENT_TIMESTAMP,
                            last_error = NULL
                        WHERE id = %s AND status IN ('pending', 'sending')
                    """, (telegram_message_id, message_id))
                    changed = cursor.rowcount > 0
                    conn.commit()
                    return changed
        except psycopg.Error as exc:
            logger.error("Could not mark chat message sent: %s", exc)
            return False

    def defer_chat_message(self, message_id: int, error_name: str, delay_seconds: int) -> None:
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        UPDATE chat_messages SET status = 'pending', attempts = attempts + 1,
                            next_attempt_at = CURRENT_TIMESTAMP + (%s * INTERVAL '1 second'),
                            last_error = %s
                        WHERE id = %s AND status IN ('pending', 'sending')
                    """, (delay_seconds, error_name, message_id))
                    conn.commit()
        except psycopg.Error as exc:
            logger.error("Could not defer chat message: %s", exc)

    def fail_chat_message(self, message_id: int, error_name: str) -> None:
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        UPDATE chat_messages SET status = 'failed', attempts = attempts + 1,
                            last_error = %s
                        WHERE id = %s AND status IN ('pending', 'sending')
                    """, (error_name, message_id))
                    conn.commit()
        except psycopg.Error as exc:
            logger.error("Could not mark chat message failed: %s", exc)

    def get_assignment(self, group_id: int, user_id: int) -> Optional[Tuple]:
        """Get the Secret Santa assignment for a user"""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT p2.user_id, p2.username, p2.first_name, p2.wish
                        FROM participants p1
                        JOIN participants p2 ON p1.assigned_to = p2.user_id AND p1.group_id = p2.group_id
                        WHERE p1.group_id = %s AND p1.user_id = %s
                    """, (group_id, user_id))
                    result = cursor.fetchone()
                    return result
        except psycopg.Error as e:
            logger.error(f"Error getting assignment for user {user_id} in group {group_id}: {e}")
            return None

    def is_group_assigned(self, group_id: int) -> bool:
        """Check if Secret Santas have been assigned for a group"""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT is_assigned FROM groups WHERE group_id = %s", (group_id,))
                    result = cursor.fetchone()
                    return result[0] if result else False
        except psycopg.Error as e:
            logger.error(f"Error checking if group {group_id} is assigned: {e}")
            return False

    def get_language(self, group_id: int) -> str:
        """Get language preference for a group"""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT language FROM groups WHERE group_id = %s", (group_id,))
                    result = cursor.fetchone()
                    return result[0] if result else "ru"
        except psycopg.Error as e:
            logger.error(f"Error getting language for group {group_id}: {e}")
            return "ru"

    def set_language(self, group_id: int, language: str) -> bool:
        """Set language preference for a group"""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute(
                        "UPDATE groups SET language = %s WHERE group_id = %s",
                        (language, group_id)
                    )
                    conn.commit()
                    return cursor.rowcount > 0
        except psycopg.Error as e:
            logger.error(f"Error setting language for group {group_id}: {e}")
            return False

    def get_user_groups(self, user_id: int) -> List[Tuple]:
        """Get all groups where user is a participant with assigned Secret Santas"""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT DISTINCT g.group_id, g.language
                        FROM participants p
                        JOIN groups g ON p.group_id = g.group_id
                        WHERE p.user_id = %s AND p.assigned_to IS NOT NULL AND g.is_assigned = TRUE
                    """, (user_id,))
                    results = cursor.fetchall()
                    return results
        except psycopg.Error as e:
            logger.error(f"Error getting user groups for user {user_id}: {e}")
            return []

    def get_secret_santa_for_user(self, group_id: int, user_id: int) -> Optional[Tuple]:
        """Get who is the Secret Santa for a given user (reverse lookup of assignment)"""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT user_id, username, first_name
                        FROM participants
                        WHERE group_id = %s AND assigned_to = %s
                    """, (group_id, user_id))
                    result = cursor.fetchone()
                    return result
        except psycopg.Error as e:
            logger.error(f"Error getting secret santa for user {user_id} in group {group_id}: {e}")
            return None

    def set_wish(self, group_id: int, user_id: int, wish: str) -> bool:
        """Save a changed wish and queue a notice for the current Santa atomically."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT is_assigned, draw_generation FROM groups
                        WHERE group_id = %s FOR UPDATE
                    """, (group_id,))
                    game = cursor.fetchone()
                    if not game:
                        return False
                    cursor.execute("""
                        SELECT wish FROM participants
                        WHERE group_id = %s AND user_id = %s FOR UPDATE
                    """, (group_id, user_id))
                    current = cursor.fetchone()
                    if not current:
                        return False
                    if current[0] == wish:
                        return True
                    cursor.execute("""
                        UPDATE participants
                        SET wish = %s
                        WHERE group_id = %s AND user_id = %s
                    """, (wish, group_id, user_id))
                    if game[0]:
                        cursor.execute("""
                            SELECT user_id FROM participants
                            WHERE group_id = %s AND assigned_to = %s LIMIT 1
                        """, (group_id, user_id))
                        santa = cursor.fetchone()
                        if santa:
                            cursor.execute("""
                                INSERT INTO wish_change_notices
                                    (group_id, draw_generation, recipient_id, santa_id)
                                VALUES (%s, %s, %s, %s)
                                ON CONFLICT (group_id, draw_generation, recipient_id)
                                DO UPDATE SET santa_id = EXCLUDED.santa_id,
                                    revision = wish_change_notices.revision + 1,
                                    status = 'pending', attempts = 0,
                                    next_attempt_at = CURRENT_TIMESTAMP,
                                    telegram_message_id = NULL, last_error = NULL, sent_at = NULL
                            """, (group_id, game[1], user_id, santa[0]))
                    conn.commit()
                    return True
        except psycopg.Error as e:
            logger.error(f"Error setting wish for user {user_id} in group {group_id}: {e}")
            return False

    def claim_wish_change_notice(self, group_id: int):
        with self.get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cursor:
                cursor.execute("""
                    WITH due AS (
                        SELECT group_id, draw_generation, recipient_id
                        FROM wish_change_notices
                        WHERE group_id = %s AND status IN ('pending', 'sending')
                          AND next_attempt_at <= CURRENT_TIMESTAMP
                        ORDER BY next_attempt_at, recipient_id
                        FOR UPDATE SKIP LOCKED LIMIT 1
                    )
                    UPDATE wish_change_notices n SET status = 'sending',
                        attempts = n.attempts + 1,
                        next_attempt_at = CURRENT_TIMESTAMP + INTERVAL '60 seconds'
                    FROM due
                    WHERE n.group_id = due.group_id
                      AND n.draw_generation = due.draw_generation
                      AND n.recipient_id = due.recipient_id
                    RETURNING n.group_id, n.draw_generation, n.recipient_id,
                              n.santa_id, n.revision, n.attempts
                """, (group_id,))
                notice = cursor.fetchone()
            conn.commit()
            return notice

    def wish_change_notice_is_current(self, notice) -> bool:
        with self.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT 1 FROM groups g
                    JOIN participants santa ON santa.group_id = g.group_id
                    JOIN participants recipient ON recipient.group_id = g.group_id
                    WHERE g.group_id = %s AND g.is_assigned = TRUE
                      AND g.draw_generation = %s
                      AND santa.user_id = %s AND santa.assigned_to = %s
                      AND recipient.user_id = %s
                """, (notice["group_id"], notice["draw_generation"], notice["santa_id"],
                      notice["recipient_id"], notice["recipient_id"]))
                return cursor.fetchone() is not None

    def finish_wish_change_notice(self, notice, *, message_id=None, error=None,
                                  permanent=False, cancelled=False) -> bool:
        with self.get_connection() as conn:
            with conn.cursor() as cursor:
                key = (notice["group_id"], notice["draw_generation"], notice["recipient_id"],
                       notice["revision"], notice["attempts"])
                if cancelled:
                    cursor.execute("""
                        UPDATE wish_change_notices SET status = 'cancelled'
                        WHERE group_id = %s AND draw_generation = %s AND recipient_id = %s
                          AND revision = %s AND attempts = %s AND status = 'sending'
                    """, key)
                elif error is None:
                    cursor.execute("""
                        UPDATE wish_change_notices SET status = 'sent',
                            telegram_message_id = %s, sent_at = CURRENT_TIMESTAMP,
                            last_error = NULL
                        WHERE group_id = %s AND draw_generation = %s AND recipient_id = %s
                          AND revision = %s AND attempts = %s AND status = 'sending'
                    """, (message_id, *key))
                else:
                    delay = min(3600, 30 * 2 ** min(notice["attempts"] - 1, 7))
                    cursor.execute("""
                        UPDATE wish_change_notices SET status = %s,
                            next_attempt_at = CURRENT_TIMESTAMP + make_interval(secs => %s),
                            last_error = %s
                        WHERE group_id = %s AND draw_generation = %s AND recipient_id = %s
                          AND revision = %s AND attempts = %s AND status = 'sending'
                    """, ('failed' if permanent else 'pending', delay, str(error)[:300], *key))
                changed = cursor.rowcount > 0
            conn.commit()
            return changed

    def get_wish(self, group_id: int, user_id: int) -> Optional[str]:
        """Get a participant's wish"""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT wish
                        FROM participants
                        WHERE group_id = %s AND user_id = %s
                    """, (group_id, user_id))
                    result = cursor.fetchone()
                    return result[0] if result else None
        except psycopg.Error as e:
            logger.error(f"Error getting wish for user {user_id} in group {group_id}: {e}")
            return None

    def close(self):
        """Close the connection pool"""
        if hasattr(self, 'pool'):
            self.pool.close()
            logger.info("Database connection pool closed")
