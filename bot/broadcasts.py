"""Admin announcements with a persistent delivery queue."""

import logging

import psycopg
from psycopg.rows import dict_row


logger = logging.getLogger(__name__)
MAX_BROADCAST_LENGTH = 3000


class BroadcastStore:
    def __init__(self, database):
        self.db = database

    def create(self, group_id, admin_id, request_key, body):
        """Snapshot current participants once for an idempotent announcement."""
        body = body.strip()
        if not body or len(body) > MAX_BROADCAST_LENGTH or len(request_key) != 24:
            return "invalid", None, 0
        try:
            with self.db.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT admin_id FROM groups WHERE group_id = %s FOR UPDATE", (group_id,))
                    group = cursor.fetchone()
                    if not group or group[0] != admin_id:
                        return "forbidden", None, 0
                    cursor.execute("""
                        INSERT INTO broadcasts (group_id, admin_id, request_key, body)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (group_id, request_key) DO NOTHING
                        RETURNING id
                    """, (group_id, admin_id, request_key, body))
                    inserted = cursor.fetchone()
                    if inserted:
                        broadcast_id = inserted[0]
                        cursor.execute("""
                            INSERT INTO broadcast_deliveries (broadcast_id, recipient_id)
                            SELECT %s, user_id FROM participants WHERE group_id = %s
                        """, (broadcast_id, group_id))
                        count = cursor.rowcount
                        status = "created"
                    else:
                        cursor.execute("""
                            SELECT id, body FROM broadcasts
                            WHERE group_id = %s AND request_key = %s
                        """, (group_id, request_key))
                        old = cursor.fetchone()
                        if not old or old[1] != body:
                            return "invalid", None, 0
                        broadcast_id = old[0]
                        cursor.execute("SELECT count(*) FROM broadcast_deliveries WHERE broadcast_id = %s",
                                       (broadcast_id,))
                        count = cursor.fetchone()[0]
                        status = "already"
                    conn.commit()
                    return status, broadcast_id, count
        except psycopg.Error as exc:
            logger.error("Could not create broadcast: %s", exc)
            return "error", None, 0

    def latest_status(self, group_id, admin_id):
        with self.db.get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cursor:
                cursor.execute("""
                    SELECT id, created_at FROM broadcasts
                    WHERE group_id = %s AND admin_id = %s ORDER BY id DESC LIMIT 1
                """, (group_id, admin_id))
                latest = cursor.fetchone()
                if not latest:
                    return None
                cursor.execute("""
                    SELECT status, count(*) FROM broadcast_deliveries
                    WHERE broadcast_id = %s GROUP BY status
                """, (latest["id"],))
                counts = {row["status"]: row["count"] for row in cursor.fetchall()}
                return {"id": latest["id"], "created_at": latest["created_at"],
                        "total": sum(counts.values()), "sent": counts.get("sent", 0),
                        "pending": counts.get("pending", 0) + counts.get("sending", 0),
                        "failed": counts.get("failed", 0), "cancelled": counts.get("cancelled", 0)}

    def claim(self, group_id):
        """Lease one due delivery; unfinished sends become due again after a crash."""
        with self.db.get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cursor:
                cursor.execute("""
                    SELECT d.broadcast_id, d.recipient_id, d.attempts, b.body
                    FROM broadcast_deliveries d JOIN broadcasts b ON b.id = d.broadcast_id
                    WHERE b.group_id = %s AND d.status IN ('pending', 'sending')
                      AND d.next_attempt_at <= CURRENT_TIMESTAMP
                    ORDER BY d.next_attempt_at, d.broadcast_id, d.recipient_id
                    FOR UPDATE OF d SKIP LOCKED LIMIT 1
                """, (group_id,))
                delivery = cursor.fetchone()
                if not delivery:
                    return None
                cursor.execute("""
                    UPDATE broadcast_deliveries SET status = 'sending',
                        attempts = attempts + 1,
                        next_attempt_at = CURRENT_TIMESTAMP + INTERVAL '60 seconds'
                    WHERE broadcast_id = %s AND recipient_id = %s
                """, (delivery["broadcast_id"], delivery["recipient_id"]))
                delivery["attempts"] += 1
            conn.commit()
            return delivery

    def recipient_active(self, group_id, recipient_id):
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT 1 FROM participants WHERE group_id = %s AND user_id = %s
                """, (group_id, recipient_id))
                return cursor.fetchone() is not None

    def finish(self, delivery, *, message_id=None, error=None, permanent=False, cancelled=False):
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                key = (delivery["broadcast_id"], delivery["recipient_id"], delivery["attempts"])
                if cancelled:
                    cursor.execute("""
                        UPDATE broadcast_deliveries SET status = 'cancelled'
                        WHERE broadcast_id = %s AND recipient_id = %s
                          AND status = 'sending' AND attempts = %s
                    """, key)
                elif error is None:
                    cursor.execute("""
                        UPDATE broadcast_deliveries SET status = 'sent',
                            telegram_message_id = %s, sent_at = CURRENT_TIMESTAMP,
                            last_error = NULL
                        WHERE broadcast_id = %s AND recipient_id = %s
                          AND status = 'sending' AND attempts = %s
                    """, (message_id, *key))
                else:
                    delay = min(3600, 30 * 2 ** min(delivery["attempts"] - 1, 7))
                    cursor.execute("""
                        UPDATE broadcast_deliveries SET status = %s,
                            next_attempt_at = CURRENT_TIMESTAMP + make_interval(secs => %s),
                            last_error = %s
                        WHERE broadcast_id = %s AND recipient_id = %s
                          AND status = 'sending' AND attempts = %s
                    """, ('failed' if permanent else 'pending', delay, str(error)[:300], *key))
                changed = cursor.rowcount > 0
            conn.commit()
            return changed
