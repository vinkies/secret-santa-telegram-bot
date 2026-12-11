"""Транзакционные проверки на отдельной тестовой PostgreSQL."""

import os
import secrets
import sys
import unittest
import asyncio
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bot.database import Database
from bot.broadcasts import BroadcastStore
from bot.rps import RpsStore


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Задайте TEST_DATABASE_URL для интеграционных проверок")
class GameDatabaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
        cls.db = Database()
        cls.rps = RpsStore(cls.db)
        cls.broadcasts = BroadcastStore(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.pool.close()
        if "bot.utils" in sys.modules:
            sys.modules["bot.utils"].db.pool.close()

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
        self.db.single_game_id = None
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM groups WHERE group_id = %s", (self.group_id,))
            conn.commit()

    def test_activity_events_record_changes_without_private_text(self):
        from bot.activity import install_activity_schema

        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                install_activity_schema(cursor)
                install_activity_schema(cursor)
                cursor.execute("SELECT count(*) FROM pg_trigger WHERE tgname LIKE 'game_events_%'")
                self.assertEqual(cursor.fetchone()[0], 6)
            conn.commit()

        self.assertTrue(self.db.set_wish(self.group_id, 101, "Секретное пожелание"))
        self.assertTrue(self.db.set_wish(self.group_id, 101, "Другой тайный подарок"))
        self.assertTrue(self.db.set_nickname(self.group_id, 101, "Невидимый"))
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("UPDATE participants SET ready = FALSE WHERE group_id = %s AND user_id = 101",
                               (self.group_id,))
            conn.commit()
        self.assertEqual(self.db.mark_ready(self.group_id, 101), "ready")
        self.assertEqual(self.db.mark_ready(self.group_id, 101), "already")

        status, match_id = self.rps.create(self.group_id, 101, 102, 100)
        self.assertEqual(status, "created")
        self.assertEqual(self.rps.answer(self.group_id, match_id, 102, True), "accepted")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 101, 50), "saved")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 101, 75), "saved")
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("UPDATE rps_matches SET betting_until = CURRENT_TIMESTAMP - INTERVAL '1 second' WHERE id = %s",
                               (match_id,))
            conn.commit()
        self.rps.advance_due(self.group_id)
        self.assertEqual(self.rps.move(self.group_id, match_id, 101, "rock")[0], "moved")
        self.assertEqual(self.rps.move(self.group_id, match_id, 102, "scissors")[0], "resolved")

        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    INSERT INTO chat_messages (group_id, sender_id, recipient_id, kind, body, draw_generation)
                    VALUES (%s, 101, 102, 'text', 'Секретная переписка', 0)
                    RETURNING id
                """, (self.group_id,))
                message_id = cursor.fetchone()[0]
                cursor.execute("UPDATE chat_messages SET status = 'sent' WHERE id = %s", (message_id,))
                cursor.execute("SELECT event_type, details::text FROM game_events WHERE group_id = %s ORDER BY id",
                               (self.group_id,))
                events = cursor.fetchall()
            conn.commit()
        types = [row[0] for row in events]
        self.assertEqual(types.count("wish_created"), 1)
        self.assertEqual(types.count("wish_changed"), 1)
        self.assertEqual(types.count("player_ready"), 1)
        self.assertEqual(types.count("rps_resolved"), 1)
        self.assertEqual(types.count("rps_move_submitted"), 2)
        self.assertEqual(types.count("rps_bet_created"), 1)
        self.assertEqual(types.count("rps_bet_changed"), 1)
        self.assertEqual(types.count("chat_message_sent"), 1)
        self.assertEqual(types.count("chat_message_delivered"), 1)
        serialized = str(events)
        self.assertNotIn("Секретное", serialized)
        self.assertNotIn("Невидимый", serialized)
        self.assertNotIn("Секретная переписка", serialized)
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT actor_id, details->>'choice' FROM game_events
                    WHERE group_id = %s AND event_type = 'rps_move_submitted' ORDER BY id
                """, (self.group_id,))
                self.assertEqual(cursor.fetchall(), [(101, "rock"), (102, "scissors")])

    def test_activity_oracle_bet_history_survives_removal(self):
        self.assertTrue(self.db.assign_secret_santas(self.group_id))
        self.assertEqual(self.db.set_oracle_bet(self.group_id, 101, 102, Decimal("12.34"), 1), "saved")
        self.assertEqual(self.db.set_oracle_bet(self.group_id, 101, 102, Decimal("12.34"), 1), "saved")
        self.assertEqual(self.db.set_oracle_bet(self.group_id, 101, 102, Decimal("5.00"), 1), "saved")
        self.assertEqual(self.db.set_oracle_bet(self.group_id, 101, 102, Decimal("0"), 1), "removed")
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT event_type, draw_generation, details FROM game_events
                    WHERE group_id = %s AND source_table = 'oracle_bets' ORDER BY id
                """, (self.group_id,))
                events = cursor.fetchall()
        self.assertEqual([row[0] for row in events],
                         ["oracle_bet_created", "oracle_bet_changed", "oracle_bet_removed"])
        self.assertTrue(all(row[1] == 1 for row in events))
        self.assertEqual(events[0][2]["amount_cents"], 1234)
        self.assertEqual(events[1][2]["amount_cents"], 500)

    def test_draw_notices_cover_all_players_and_cancel_stale_delivery(self):
        self.db.single_game_id = self.group_id
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    UPDATE participants SET ready = FALSE
                    WHERE group_id = %s AND user_id = 104
                """, (self.group_id,))
            conn.commit()
        self.assertTrue(self.db.assign_secret_santas(self.group_id))
        self.assertEqual(self.db.draw_notification_counts(self.group_id, 1), {"pending": 4})
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT count(*) FILTER (WHERE assigned_to IS NOT NULL),
                           count(*) FILTER (WHERE NOT ready)
                    FROM participants WHERE group_id = %s
                """, (self.group_id,))
                self.assertEqual(cursor.fetchone(), (4, 1))
        first = self.db.claim_draw_notification(self.group_id)
        self.assertIsNotNone(first)
        self.assertTrue(self.db.finish_draw_notification(first, message_id=123))
        self.assertFalse(self.db.finish_draw_notification(first, message_id=123))
        notices = []
        while notice := self.db.claim_draw_notification(self.group_id):
            notices.append(notice)
            self.db.finish_draw_notification(notice, error="temporary failure")
        self.assertEqual(len(notices), 3)
        self.assertIn(False, [first["was_ready"], *(n["was_ready"] for n in notices)])
        self.assertTrue(self.db.reset_single_game_draw(101))
        self.assertEqual(self.db.draw_notification_counts(self.group_id, 1),
                         {"sent": 1, "cancelled": 3})
        self.assertIsNone(self.db.claim_draw_notification(self.group_id))
        self.assertTrue(self.db.assign_secret_santas(self.group_id))
        self.assertEqual(self.db.draw_notification_counts(self.group_id, 2), {"pending": 4})

    def test_wish_change_notice_retries_without_exposing_wish(self):
        from bot.handlers import single_game_handlers as handlers

        self.db.single_game_id = self.group_id
        self.assertTrue(self.db.assign_secret_santas(self.group_id))
        santa_id = self.db.get_secret_santa_for_user(self.group_id, 101)[0]
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("UPDATE participants SET first_name = %s WHERE group_id = %s AND user_id = 101",
                               ("Маша <3", self.group_id))
            conn.commit()
        self.assertTrue(self.db.set_wish(self.group_id, 101, "Секретный подарок"))
        self.assertTrue(self.db.set_wish(self.group_id, 101, "Секретный подарок"))
        notice = self.db.claim_wish_change_notice(self.group_id)
        self.assertEqual((notice["santa_id"], notice["revision"]), (santa_id, 1))
        self.assertTrue(self.db.finish_wish_change_notice(notice, error="temporary outage"))
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    UPDATE wish_change_notices
                    SET next_attempt_at = CURRENT_TIMESTAMP - INTERVAL '1 second'
                    WHERE group_id = %s AND recipient_id = 101
                """, (self.group_id,))
            conn.commit()
        bot = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=123)))
        application = SimpleNamespace(bot=bot, user_data={})
        with patch.object(handlers, "db", self.db):
            asyncio.run(handlers.deliver_wish_change_notices(application))
        self.assertEqual(bot.send_message.await_count, 1)
        call = bot.send_message.await_args
        self.assertEqual(call.args[0], santa_id)
        self.assertNotIn("Секретный подарок", call.args[1])
        self.assertIn("Маша &lt;3", call.args[1])
        self.assertEqual(call.kwargs["reply_markup"].inline_keyboard[0][0].text, "🎁 Кому дарю")
        self.assertIsNone(self.db.claim_wish_change_notice(self.group_id))
        self.assertTrue(self.db.set_wish(self.group_id, 101, "Новый секретный подарок"))
        changed = self.db.claim_wish_change_notice(self.group_id)
        self.assertEqual(changed["revision"], 2)
        self.assertFalse(self.db.finish_wish_change_notice(notice, message_id=999))

    def test_wish_change_notice_is_cancelled_after_draw_stops(self):
        from bot.handlers import single_game_handlers as handlers

        self.db.single_game_id = self.group_id
        self.assertTrue(self.db.assign_secret_santas(self.group_id))
        self.assertTrue(self.db.set_wish(self.group_id, 101, "Изменённое пожелание"))
        self.assertTrue(self.db.reset_single_game_draw(101))
        bot = SimpleNamespace(send_message=AsyncMock())
        application = SimpleNamespace(bot=bot, user_data={})
        with patch.object(handlers, "db", self.db):
            asyncio.run(handlers.deliver_wish_change_notices(application))
        bot.send_message.assert_not_awaited()
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT status FROM wish_change_notices
                    WHERE group_id = %s AND recipient_id = 101
                """, (self.group_id,))
                self.assertEqual(cursor.fetchone()[0], "cancelled")

    def test_snowflake_buttons_explain_the_reply(self):
        from bot.handlers import single_game_handlers as handlers

        self.db.single_game_id = self.group_id
        self.assertTrue(self.db.assign_secret_santas(self.group_id))
        update = SimpleNamespace(effective_user=SimpleNamespace(id=101),
                                 effective_message=SimpleNamespace(reply_text=AsyncMock()),
                                 callback_query=None)
        context = SimpleNamespace(user_data={})
        with patch.object(handlers, "db", self.db):
            asyncio.run(handlers.result(update, context))
        markup = update.effective_message.reply_text.await_args.kwargs["reply_markup"]
        self.assertEqual(markup.inline_keyboard[0][0].text, "❄️ Ответить")
        recipient_id = self.db.get_assignment(self.group_id, 101)[0]
        queued = self.db.queue_chat_message(self.group_id, recipient_id, 101,
                                            "text", "Проверка", "ru")
        self.assertIsNotNone(queued)
        with patch.object(handlers, "db", self.db):
            _, options = handlers.chat_delivery_payload(queued)
        self.assertEqual(options["reply_markup"].inline_keyboard[0][0].text, "❄️ Ответить")

    def test_admin_broadcast_is_idempotent_and_escapes_text(self):
        from bot.handlers import single_game_handlers as handlers

        self.db.single_game_id = self.group_id
        key = "a" * 24
        self.assertEqual(self.broadcasts.create(self.group_id, 102, key, "Привет")[0], "forbidden")
        self.assertEqual(self.broadcasts.create(self.group_id, 101, key, " ")[0], "invalid")
        status, broadcast_id, count = self.broadcasts.create(self.group_id, 101, key, "Привет <мир>")
        self.assertEqual((status, count), ("created", 4))
        self.assertEqual(self.broadcasts.create(self.group_id, 101, key, "Привет <мир>"),
                         ("already", broadcast_id, 4))
        self.assertEqual(self.broadcasts.create(self.group_id, 101, key, "Другой текст")[0], "invalid")
        bot = SimpleNamespace(send_message=AsyncMock(
            side_effect=[SimpleNamespace(message_id=n) for n in range(1, 5)]))
        application = SimpleNamespace(bot=bot, user_data={})
        with patch.object(handlers, "db", self.db), patch.object(handlers, "broadcasts", self.broadcasts):
            asyncio.run(handlers.deliver_broadcasts(application))
            asyncio.run(handlers.deliver_broadcasts(application))
        self.assertEqual(bot.send_message.await_count, 4)
        for call in bot.send_message.await_args_list:
            self.assertIn("Привет &lt;мир&gt;", call.args[1])
        latest = self.broadcasts.latest_status(self.group_id, 101)
        self.assertEqual((latest["total"], latest["sent"], latest["pending"]), (4, 4, 0))

    def test_broadcast_retries_and_skips_removed_player(self):
        self.db.single_game_id = self.group_id
        status, broadcast_id, count = self.broadcasts.create(self.group_id, 101, "b" * 24, "Объявление")
        self.assertEqual((status, count), ("created", 4))
        first = self.broadcasts.claim(self.group_id)
        self.assertTrue(self.broadcasts.finish(first, error="temporary outage"))
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    UPDATE broadcast_deliveries SET next_attempt_at = CURRENT_TIMESTAMP - INTERVAL '1 second'
                    WHERE broadcast_id = %s AND recipient_id = %s
                """, (broadcast_id, first["recipient_id"]))
                cursor.execute("DELETE FROM participants WHERE group_id = %s AND user_id = 104",
                               (self.group_id,))
            conn.commit()
        again = self.broadcasts.claim(self.group_id)
        self.assertEqual(again["recipient_id"], first["recipient_id"])
        self.assertTrue(self.broadcasts.finish(again, message_id=100))
        self.assertFalse(self.broadcasts.finish(again, message_id=100))
        bot = SimpleNamespace(send_message=AsyncMock(
            side_effect=[SimpleNamespace(message_id=n) for n in range(101, 104)]))
        application = SimpleNamespace(bot=bot, user_data={})
        from bot.handlers import single_game_handlers as handlers
        with patch.object(handlers, "db", self.db), patch.object(handlers, "broadcasts", self.broadcasts):
            asyncio.run(handlers.deliver_broadcasts(application))
        recipients = [call.args[0] for call in bot.send_message.await_args_list]
        self.assertNotIn(104, recipients)
        latest = self.broadcasts.latest_status(self.group_id, 101)
        self.assertEqual((latest["sent"], latest["cancelled"], latest["pending"]), (3, 1, 0))

    def test_admin_broadcast_button_preview_and_confirmation(self):
        from bot.handlers import single_game_handlers as handlers

        self.db.single_game_id = self.group_id
        reply = AsyncMock()
        update = SimpleNamespace(effective_user=SimpleNamespace(id=101),
                                 effective_message=SimpleNamespace(reply_text=reply),
                                 callback_query=None)
        context = SimpleNamespace(user_data={})
        game = self.db.get_participating_groups(101)[0]
        with patch.object(handlers, "db", self.db), patch.object(handlers, "broadcasts", self.broadcasts):
            asyncio.run(handlers.sync_keyboard(update, context, game, force=True))
            markup = reply.await_args.kwargs["reply_markup"]
            self.assertIn("📣 Написать всем", [button.text for row in markup.keyboard for button in row])
            asyncio.run(handlers.broadcast_prompt(update, context))
            self.assertEqual(context.user_data["pending"], "broadcast")
            asyncio.run(handlers.broadcast_preview(update, context, "Проверка рассылки"))
            token = context.user_data["broadcast_draft"]["token"]
            self.assertEqual(len(token), 24)
            self.assertIn("Получат: 4", reply.await_args.args[0])
            asyncio.run(handlers.broadcast_confirm(update, context, token))
            self.assertNotIn("broadcast_draft", context.user_data)
            first_id = self.broadcasts.latest_status(self.group_id, 101)["id"]
            asyncio.run(handlers.broadcast_confirm(update, context, token))
            self.assertEqual(self.broadcasts.latest_status(self.group_id, 101)["id"], first_id)

    def test_draw_delivery_messages_are_recorded_once(self):
        from bot.handlers import single_game_handlers as handlers

        self.db.single_game_id = self.group_id
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    UPDATE participants SET ready = FALSE
                    WHERE group_id = %s AND user_id = 104
                """, (self.group_id,))
            conn.commit()
        self.assertTrue(self.db.assign_secret_santas(self.group_id))
        bot = SimpleNamespace(send_message=AsyncMock(
            side_effect=[SimpleNamespace(message_id=n) for n in range(1, 5)]))
        application = SimpleNamespace(bot=bot, user_data={})
        with patch.object(handlers, "db", self.db):
            asyncio.run(handlers.deliver_draw_notifications(application))
            asyncio.run(handlers.deliver_draw_notifications(application))
        self.assertEqual(bot.send_message.await_count, 4)
        calls = {call.args[0]: call.args[1] for call in bot.send_message.await_args_list}
        self.assertIn("Вы дарите подарок", calls[101])
        self.assertIn(str(self.db.get_assignment(self.group_id, 104)[0]), calls[104])
        self.assertEqual(self.db.draw_notification_counts(self.group_id, 1), {"sent": 4})

    def test_remaining_entrants_join_active_draw_without_changing_pairs(self):
        self.db.single_game_id = self.group_id
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    UPDATE groups SET is_assigned = TRUE, draw_generation = 1
                    WHERE group_id = %s
                """, (self.group_id,))
                cursor.executemany("""
                    UPDATE participants SET assigned_to = %s
                    WHERE group_id = %s AND user_id = %s
                """, [(102, self.group_id, 101), (101, self.group_id, 102)])
                cursor.execute("""
                    UPDATE participants SET ready = FALSE
                    WHERE group_id = %s AND user_id IN (103, 104)
                """, (self.group_id,))
                cursor.execute("""
                    INSERT INTO draw_notifications
                        (group_id, draw_generation, user_id, was_ready, status)
                    SELECT group_id, 1, user_id, ready, 'sent'
                    FROM participants WHERE group_id = %s
                """, (self.group_id,))
            conn.commit()
        self.assertEqual(self.db.assign_remaining_single_game(101), ("assigned", 2))
        self.assertEqual(self.db.assign_remaining_single_game(101), ("nothing", 0))
        self.assertEqual(self.db.get_assignment(self.group_id, 101)[0], 102)
        self.assertEqual(self.db.get_assignment(self.group_id, 102)[0], 101)
        self.assertEqual(self.db.get_assignment(self.group_id, 103)[0], 104)
        self.assertEqual(self.db.get_assignment(self.group_id, 104)[0], 103)
        self.assertEqual(self.db.draw_notification_counts(self.group_id, 1),
                         {"sent": 2, "pending": 2})
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT draw_generation FROM groups WHERE group_id = %s", (self.group_id,))
                self.assertEqual(cursor.fetchone()[0], 1)

    def test_unready_assignee_can_use_oracle_and_chat(self):
        self.db.single_game_id = self.group_id
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("UPDATE participants SET ready = FALSE WHERE group_id = %s AND user_id = 104",
                               (self.group_id,))
            conn.commit()
        self.assertTrue(self.db.assign_secret_santas(self.group_id))
        self.assertTrue(self.db.get_oracle_state(self.group_id, 104)["participant_assigned"])
        candidate = next(p[0] for p in self.db.get_participants(self.group_id) if p[0] != 104)
        self.assertEqual(self.db.set_oracle_bet(self.group_id, 104, candidate, Decimal("1"), 1), "saved")
        santa_id = self.db.get_secret_santa_for_user(self.group_id, 104)[0]
        queued = self.db.queue_chat_message(self.group_id, 104, santa_id, "text", "hi", "ru")
        self.assertIsNotNone(queued)
        self.assertEqual(queued["sender_id"], 104)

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
        from bot.handlers import single_game_handlers as handlers

        self.db.single_game_id = self.group_id
        bot = SimpleNamespace(send_message=AsyncMock())
        application = SimpleNamespace(bot=bot, user_data={})
        with patch.object(handlers, "db", self.db), patch.object(handlers, "rps", self.rps):
            asyncio.run(handlers.rps_notify(application, match_id, "rps_result_notice", all_players=True))
            notices = {call.args[0]: call.args[1] for call in bot.send_message.await_args_list}
            self.assertIn("зачислено $50", notices[103])
            self.assertIn("чистый выигрыш +$25", notices[103])
            self.assertIn("Выплата: $0", notices[104])
            self.assertIn("Ставки зрителей", notices[101])
            self.assertIn("— $25 на", notices[101])
            self.assertIn("— $40 на", notices[101])
            update = SimpleNamespace(effective_user=SimpleNamespace(id=103),
                                     effective_message=SimpleNamespace(reply_text=AsyncMock()),
                                     callback_query=None)
            context = SimpleNamespace(user_data={})
            asyncio.run(handlers.rps_match_panel(update, context, match_id))
            self.assertIn("зачислено $50", update.effective_message.reply_text.await_args.args[0])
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
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("UPDATE rps_matches SET draw_bets_enabled = FALSE WHERE id = %s", (match_id,))
            conn.commit()
        self.db.init_db()
        self.assertFalse(self.rps.get_match(self.group_id, match_id)["draw_bets_enabled"])
        self.assertEqual(self.rps.answer(self.group_id, match_id, 102, True), "accepted")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 0, 1000), "invalid")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 101, 1000), "saved")
        self.close_betting(match_id)
        self.assertEqual(self.rps.move(self.group_id, match_id, 101, "paper")[0], "moved")
        self.assertEqual(self.rps.move(self.group_id, match_id, 102, "paper"), ("resolved", None))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("1000"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 102), Decimal("1000"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 103), Decimal("1000"))
        from bot.handlers import single_game_handlers as handlers
        self.assertIn("возвращена", handlers.rps_bet_result(
            handlers.COPY["ru"], self.rps.get_match(self.group_id, match_id),
            self.rps.get_bet(match_id, 103)))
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

    def test_draw_bet_pays_twice_and_roster_shows_available_balances(self):
        from bot.handlers import single_game_handlers as handlers

        status, match_id = self.rps.create(self.group_id, 101, 102, 5000)
        self.assertEqual(status, "created")
        self.assertTrue(self.rps.get_match(self.group_id, match_id)["draw_bets_enabled"])
        self.assertEqual(self.rps.answer(self.group_id, match_id, 102, True), "accepted")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 0, 1000), "saved")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 0, 1000), "already")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 101, 1000), "saved")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 0, 1000), "saved")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 104, 101, 2000), "saved")
        self.assertEqual(self.db.get_room_wallet_balances(self.group_id), {
            101: Decimal("950"), 102: Decimal("950"),
            103: Decimal("990"), 104: Decimal("980"),
        })

        self.db.single_game_id = self.group_id
        update = SimpleNamespace(effective_user=SimpleNamespace(id=103),
                                 effective_message=SimpleNamespace(reply_text=AsyncMock()), callback_query=None)
        context = SimpleNamespace(user_data={})
        with patch.object(handlers, "db", self.db), patch.object(handlers, "rps", self.rps):
            asyncio.run(handlers.roster(update, context))
            roster_text = update.effective_message.reply_text.await_args.args[0]
            self.assertIn("💵 $990", roster_text)
            self.assertIn("💵 $980", roster_text)
            asyncio.run(handlers.rps_match_panel(update, context, match_id))
            args = update.effective_message.reply_text.await_args
            self.assertIn("на ничью", args.args[0])
            self.assertNotIn("Ставки зрителей", args.args[0])
            buttons = [button.text for row in args.kwargs["reply_markup"].inline_keyboard for button in row]
            self.assertIn("🎟 Поставить на ничью · 2×", buttons)
            self.assertEqual(handlers.rps_bets_summary(handlers.COPY["ru"],
                                                       self.rps.get_match(self.group_id, match_id)), "")
            asyncio.run(handlers.rps_pick_player(update, context))
            picker = update.effective_message.reply_text.await_args.kwargs["reply_markup"]
            self.assertTrue(any("$950" in button.text for row in picker.inline_keyboard for button in row))

        self.close_betting(match_id)
        self.assertEqual(self.rps.move(self.group_id, match_id, 101, "paper"), ("moved", None))
        self.assertEqual(self.rps.move(self.group_id, match_id, 102, "paper"), ("resolved", None))
        self.assertEqual(self.rps.move(self.group_id, match_id, 102, "paper")[0], "closed")
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("1000"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 102), Decimal("1000"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 103), Decimal("1010"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 104), Decimal("980"))
        self.assertEqual(self.rps.get_bet(match_id, 103)["payout_cents"], 2000)
        self.assertEqual(self.rps.get_bet(match_id, 104)["payout_cents"], 0)
        with patch.object(handlers, "db", self.db), patch.object(handlers, "rps", self.rps):
            summary = handlers.rps_bets_summary(handlers.COPY["ru"],
                                                self.rps.get_match(self.group_id, match_id))
            self.assertIn("$10 на ничью", summary)
            self.assertIn("выиграла: зачислено $20", handlers.rps_bet_result(
                handlers.COPY["ru"], self.rps.get_match(self.group_id, match_id),
                self.rps.get_bet(match_id, 103)))
            self.assertIn("Выплата: $0", handlers.rps_bet_result(
                handlers.COPY["ru"], self.rps.get_match(self.group_id, match_id),
                self.rps.get_bet(match_id, 104)))

    def test_draw_bet_loses_on_player_win_and_refunds_on_timeout(self):
        _, match_id = self.rps.create(self.group_id, 101, 102, 1000)
        self.assertEqual(self.rps.answer(self.group_id, match_id, 102, True), "accepted")
        self.close_betting(match_id)
        self.assertEqual(self.rps.move(self.group_id, match_id, 101, "rock"), ("moved", None))
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 0, 2000), "saved")
        self.assertEqual(self.rps.move(self.group_id, match_id, 102, "scissors"), ("resolved", 101))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 103), Decimal("980"))
        self.assertEqual(self.rps.get_bet(match_id, 103)["payout_cents"], 0)

        _, match_id = self.rps.create(self.group_id, 101, 102, 1000)
        self.assertEqual(self.rps.answer(self.group_id, match_id, 102, True), "accepted")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 0, 3000), "saved")
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("UPDATE rps_matches SET expires_at = CURRENT_TIMESTAMP - INTERVAL '1 second' WHERE id = %s",
                               (match_id,))
            conn.commit()
        self.assertIn((match_id, "expired", 101, 102), self.rps.advance_due(self.group_id))
        self.assertEqual(self.rps.get_bet(match_id, 103)["payout_cents"], 3000)
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 103), Decimal("980"))
        self.assertEqual(self.rps.advance_due(self.group_id), [])
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 103), Decimal("980"))

    def test_one_hour_deadlines_and_refund_before_moves_open(self):
        status, pending_id = self.rps.create(self.group_id, 101, 102, 5000)
        self.assertEqual(status, "created")
        pending = self.rps.get_match(self.group_id, pending_id)
        self.assertAlmostEqual((pending["expires_at"] - pending["created_at"]).total_seconds(), 3600, delta=2)
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("UPDATE rps_matches SET expires_at = CURRENT_TIMESTAMP - INTERVAL '1 second' WHERE id = %s",
                               (pending_id,))
            conn.commit()
        self.assertIn((pending_id, "invite_expired", 101, 102), self.rps.advance_due(self.group_id))
        self.assertEqual(self.rps.get_match(self.group_id, pending_id)["status"], "expired")
        self.assertEqual(self.rps.answer(self.group_id, pending_id, 102, True), "closed")
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("1000"))

        status, match_id = self.rps.create(self.group_id, 101, 102, 5000)
        self.assertEqual(status, "created")
        self.assertEqual(self.rps.answer(self.group_id, match_id, 102, True), "accepted")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 101, 1000), "saved")
        match = self.rps.get_match(self.group_id, match_id)
        self.assertEqual(match["status"], "betting")
        self.assertAlmostEqual((match["expires_at"] - match["betting_until"]).total_seconds(), 3540, delta=2)
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("UPDATE rps_matches SET expires_at = CURRENT_TIMESTAMP - INTERVAL '1 second' WHERE id = %s",
                               (match_id,))
            conn.commit()
        self.assertIn((match_id, "expired", 101, 102), self.rps.advance_due(self.group_id))
        self.assertEqual(self.rps.get_match(self.group_id, match_id)["status"], "expired")
        self.assertEqual(self.rps.get_bet(match_id, 103)["payout_cents"], 1000)
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("1000"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 102), Decimal("1000"))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 103), Decimal("1000"))
        self.assertEqual(self.rps.advance_due(self.group_id), [])
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 103), Decimal("1000"))

    def test_old_open_duel_deadlines_are_shortened_idempotently(self):
        _, pending_id = self.rps.create(self.group_id, 101, 102, 5000)
        _, accepted_id = self.rps.create(self.group_id, 103, 104, 5000)
        self.assertEqual(self.rps.answer(self.group_id, accepted_id, 104, True), "accepted")
        with self.db.get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("UPDATE rps_matches SET expires_at = created_at + INTERVAL '24 hours' WHERE id = %s",
                               (pending_id,))
                cursor.execute("UPDATE rps_matches SET expires_at = betting_until + INTERVAL '23 hours 59 minutes' WHERE id = %s",
                               (accepted_id,))
            conn.commit()
        self.db.init_db()
        pending = self.rps.get_match(self.group_id, pending_id)
        accepted = self.rps.get_match(self.group_id, accepted_id)
        self.assertEqual(pending["expires_at"], pending["created_at"] + timedelta(hours=1))
        self.assertEqual(accepted["expires_at"], accepted["betting_until"] + timedelta(minutes=59))
        self.db.init_db()
        self.assertEqual(self.rps.get_match(self.group_id, pending_id)["expires_at"], pending["expires_at"])
        self.assertEqual(self.rps.get_match(self.group_id, accepted_id)["expires_at"], accepted["expires_at"])

    def test_spectator_can_bet_after_moves_start_but_not_after_result(self):
        from bot.handlers import single_game_handlers as handlers

        status, match_id = self.rps.create(self.group_id, 101, 102, 1000)
        self.assertEqual(status, "created")
        self.assertEqual(self.rps.answer(self.group_id, match_id, 102, True), "accepted")
        self.close_betting(match_id)
        self.assertEqual(self.rps.move(self.group_id, match_id, 101, "rock"), ("moved", None))
        self.db.single_game_id = self.group_id
        reply = AsyncMock()
        update = SimpleNamespace(effective_user=SimpleNamespace(id=103),
                                 effective_message=SimpleNamespace(reply_text=reply), callback_query=None)
        context = SimpleNamespace(user_data={})
        with patch.object(handlers, "db", self.db), patch.object(handlers, "rps", self.rps):
            asyncio.run(handlers.rps_bet_prompt(update, context, match_id, 101))
        self.assertIn("до завершения боя", reply.await_args.args[0])
        self.assertEqual(context.user_data["pending"], f"rps_bet:{match_id}:101")
        with patch.object(handlers, "db", self.db), patch.object(handlers, "rps", self.rps):
            asyncio.run(handlers.rps_bet_input(update, context, match_id, 101, "100"))
        self.assertEqual(self.rps.get_bet(match_id, 103)["amount_cents"], 10000)
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 103), Decimal("900"))
        self.assertNotIn("Ставки зрителей", reply.await_args.args[0])
        with patch.object(handlers, "db", self.db), patch.object(handlers, "rps", self.rps):
            self.assertEqual(handlers.rps_bets_summary(
                handlers.COPY["ru"], self.rps.get_match(self.group_id, match_id)), "")
        self.assertEqual(self.rps.bet(self.group_id, match_id, 103, 101, 10000), "already")
        self.assertEqual(self.rps.move(self.group_id, match_id, 102, "scissors"), ("resolved", 101))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 103), Decimal("1100"))
        with patch.object(handlers, "db", self.db), patch.object(handlers, "rps", self.rps):
            summary = handlers.rps_bets_summary(handlers.COPY["ru"],
                                                self.rps.get_match(self.group_id, match_id))
        self.assertIn("— $100 на", summary)
        update.effective_user.id = 104
        context.user_data["pending"] = f"rps_bet:{match_id}:101"
        with patch.object(handlers, "db", self.db), patch.object(handlers, "rps", self.rps):
            asyncio.run(handlers.rps_bet_input(update, context, match_id, 101, "100"))
        self.assertIn("ставка не принята, деньги не списаны", reply.await_args.args[0])
        self.assertIsNone(self.rps.get_bet(match_id, 104))
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 104), Decimal("1000"))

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
        self.db.single_game_id = self.group_id
        try:
            self.assertTrue(self.db.assign_secret_santas(self.group_id))
            self.assertEqual(self.db.set_oracle_bet(self.group_id, 101, 104, Decimal("100"), 1), "saved")
            self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("900"))
            self.assertTrue(self.db.reset_single_game_draw(101))
        finally:
            self.db.single_game_id = None
        self.assertEqual(self.db.get_wallet_balance(self.group_id, 101), Decimal("1000"))


if __name__ == "__main__":
    unittest.main()
