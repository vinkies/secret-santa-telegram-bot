"""One bot-wide Secret Santa game, managed in private chat by one admin."""

import html
import logging
import asyncio
from decimal import Decimal
from datetime import datetime, timedelta, timezone

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove, ReplyParameters, Update
from telegram.constants import ParseMode
from telegram.error import NetworkError, RetryAfter
from telegram.ext import ContextTypes

from bot.compliments import wish_compliment
from bot.oracle import BANK, money, oracle_balance, parse_stake
from bot.utils import db

logger = logging.getLogger(__name__)
MSK = timezone(timedelta(hours=3))
REACTIONS = {"snowflake": "❄️"}

COPY = {
    "ru": {
        "pending": "🎄 <b>Тайный Санта</b>\n\nВы в игре! Хотите написать пожелание к подарку? Оно необязательно. Когда закончите, нажмите «Готово».\n\n👥 Готовы: {ready}/{total}\n📝 Пожелание: {wish}\n🎭 Ник: {nickname}",
        "ready": "🎄 <b>Тайный Санта</b>\n\n✅ Вы готовы. Ждём жеребьёвку.\n\n👥 Готовы: {ready}/{total}\n📅 Дата: {date}\n💰 Бюджет: {price}\n📝 Пожелание: {wish}\n🎭 Ник: {nickname}",
        "drawn": "🎄 <b>Тайный Санта</b>\n\n🎲 Жеребьёвка проведена.\n\n👥 Готовы: {ready}/{total}\n📅 Дата: {date}\n💰 Бюджет: {price}\n📝 Пожелание: {wish}\n🎭 Ник: {nickname}",
        "missed": "Жеребьёвка уже проведена. Вы не успели нажать «Готово». Админ может остановить игру и провести новую жеребьёвку.",
        "closed": "Жеребьёвка уже проведена. Новые участники пока не могут вступить.",
        "error": "Не удалось открыть игру. Попробуйте позже.",
        "not_member": "Вы ещё не вступили в игру. Нажмите /start.",
        "not_set": "не указано",
        "invite": "🔗 Ссылка для приглашения: {link}\n\nОтправьте её в чат. Каждый, кто нажмёт Start в боте, попадёт в эту игру.",
        "owner_link": "\n\n🔗 Ссылка для приглашения: {link}",
        "roster": "👥 <b>Участники ({total})</b>\n\n{people}",
        "roster_empty": "Пока никого нет.",
        "roster_line": "{status} {name} · Telegram: {telegram}",
        "wish_prompt": "📝 Напишите пожелание одним сообщением (до 1000 символов).",
        "nick_prompt": "🎭 Напишите ник (до 40 символов). В списке рядом с ним будет ваше имя Telegram.",
        "date_prompt": "📅 Напишите дату в формате ГГГГ-ММ-ДД.",
        "price_prompt": "💰 Напишите бюджет подарка положительным числом.",
        "message_prompt": "💬 Напишите своему Санте (до 2000 символов). Он увидит ваше имя Telegram. Отправлять можно раз в 10 секунд.",
        "message_recipient_disabled": "Санта может ответить получателю только снежинкой ❄️ — под его сообщением или в разделе «Кому дарю».",
        "wish_saved": "✅ Пожелание сохранено.",
        "nick_saved": "✅ Ник сохранён.",
        "date_saved": "✅ Дата сохранена.",
        "price_saved": "✅ Бюджет сохранён.",
        "message_sent": "✅ Сообщение Санте отправлено. Он видит, кто вы.",
        "message_queued": "⏳ Сообщение сохранено. Связь с Telegram прервалась; бот повторит доставку автоматически.",
        "chat_cooldown": "⏳ Сообщение или снежинку можно отправлять раз в 10 секунд. Подождите ещё {seconds} с.",
        "message_delivered_later": "✅ Ваше сообщение доставлено Санте после повторной попытки.",
        "message_failed_later": "❌ Не удалось доставить ваше сообщение Санте. Отправьте его ещё раз позже.",
        "reaction_sent": "Снежинка отправлена.",
        "reaction_queued": "Снежинка сохранена. Бот повторит отправку автоматически.",
        "reaction_already": "На это сообщение вы уже ответили снежинкой.",
        "reaction_no_message": "Нет сообщений получателя без ответа.",
        "reaction_delivered_later": "✅ Снежинка доставлена получателю после повторной попытки.",
        "reaction_failed_later": "❌ Снежинку не удалось доставить получателю.",
        "reaction_unavailable": "Эта кнопка больше не действует: назначение изменилось или игра остановлена.",
        "message_error": "Не удалось отправить сообщение. Попробуйте позже.",
        "wish_invalid": "Пожелание должно содержать от 1 до 1000 символов.",
        "nick_invalid": "Ник должен содержать от 1 до 40 символов.",
        "date_invalid": "Нужна дата в формате ГГГГ-ММ-ДД.",
        "price_invalid": "Нужна положительная сумма.",
        "message_invalid": "Сообщение должно содержать от 1 до 2000 символов.",
        "save_error": "Не удалось сохранить. Попробуйте позже.",
        "admin_only": "Это действие доступно только админу бота.",
        "ready_saved": "✅ Вы готовы к игре. Остальные участники получили уведомление.",
        "ready_already": "Вы уже готовы.",
        "ready_closed": "Жеребьёвка уже проведена. Админ должен остановить игру перед новым вступлением.",
        "ready_error": "Не удалось сохранить статус.",
        "ready_not_member": "Вы не участвуете в игре.",
        "ready_notice": "✅ {person} теперь готов к игре.",
        "draw_confirm": "Провести жеребьёвку для {count} готовых участников? После этого вступление закроется.",
        "draw_few": "Для жеребьёвки нужны хотя бы два готовых участника.",
        "draw_done": "✅ Жеребьёвка проведена. Участники получили уведомления.",
        "draw_already": "Жеребьёвка уже проведена.",
        "draw_error": "Не удалось провести жеребьёвку.",
        "draw_notice": "🎲 Жеребьёвка прошла. Нажмите кнопку, чтобы узнать, кому дарить подарок.",
        "stop_confirm": "⚠️ Остановить игру и отменить жеребьёвку? Назначения в базе будут удалены, но уже полученные сообщения останутся у участников в Telegram. После остановки можно провести новую жеребьёвку.",
        "stop_done": "⏸ Игра остановлена. Назначения отменены; участники и пожелания сохранены. Можно провести новую жеребьёвку.",
        "stop_error": "Не удалось остановить игру. Возможно, жеребьёвка уже отменена.",
        "stop_notice": "⏸ Админ отменил жеребьёвку. Старое назначение больше не действует. Дождитесь новой жеребьёвки.",
        "assignment_wait": "Результат появится после жеребьёвки.",
        "assignment": "🎁 <b>Вы дарите подарок: {name}</b>\n\nTelegram: {telegram}\n📅 Дата: {date}\n💰 Бюджет: {price}\n📝 Пожелание: {wish}\n\n🤫 Не раскрывайте себя получателю. На каждое его сообщение можно ответить одной снежинкой ❄️.",
        "wish_notice": "📝 Ваш получатель изменил пожелание:\n\n{wish}",
        "message_notice": "💬 <b>Сообщение от получателя</b>\n👤 {person}\n\n{message}",
        "help": "🎄 <b>Как играть</b>\n\n1. Откройте ссылку на бота и нажмите Start — вы сразу в игре.\n2. Напишите пожелание, если хотите, затем нажмите «Готово».\n3. Все видят список участников и готовность.\n4. Админ проводит жеребьёвку. После неё получатель может писать Санте, а Санта отвечает одной снежинкой ❄️ на каждое сообщение и остаётся анонимным.",
        "kb_wish": "Пожелание 🎁", "kb_ready": "Готово ✅", "kb_roster": "Участники 👥",
        "kb_result": "Кому дарю 🎅", "kb_santa": "Написать Санте 💬",
        "kb_hint": "Кнопки игры — под полем ввода.",
        "nick_button": "🎭 Изменить ник", "date_button": "📅 Дата", "price_button": "💰 Бюджет",
        "draw_button": "🎲 Начать игру", "stop_button": "⏸ Остановить игру",
        "confirm_draw": "Да, провести", "confirm_stop": "Да, остановить",
        "cancel_button": "Отмена", "back_button": "‹ Назад", "result_button": "🎁 Мой результат",
        "reply_santa": "💬 Ответить Санте",
        "manage_button": "⚙️ Управление", "manage": "⚙️ <b>Управление игрой</b>\n\n📅 Дата: {date}\n💰 Бюджет: {price}\n⏰ Дедлайн готовности: {deadline}\n👥 Готовы: {ready}/{total}\n⏳ Ждём: {pending}\n🚫 Запрещённых пар: {exclusions}",
        "pending_names": "Ещё не готовы:",
        "deadline_button": "⏰ Дедлайн", "deadline_prompt": "Напишите дедлайн готовности в формате ДД.ММ.ГГГГ ЧЧ:ММ (МСК). Он запускает напоминания, но не закрывает вступление. Для удаления напишите «убрать».",
        "deadline_saved": "✅ Дедлайн сохранён: {deadline} МСК.", "deadline_cleared": "✅ Дедлайн удалён.",
        "deadline_invalid": "Нужна будущая дата в формате ДД.ММ.ГГГГ ЧЧ:ММ (МСК) или слово «убрать».",
        "deadline_error": "Не удалось изменить дедлайн. После жеребьёвки сначала остановите игру.",
        "exclude_button": "🚫 Запрет пар", "exclude_title": "🚫 <b>Запрет пар</b>\n\n{pairs}\n\nЗапрет действует в обе стороны. Выберите участника, чтобы добавить пару.",
        "exclude_empty": "Запретов пока нет.", "exclude_pick": "Выберите первого участника:",
        "exclude_with": "Выберите, с кем нельзя поставить в пару {name}:",
        "exclude_add_button": "➕ Добавить запрет", "exclude_added": "✅ Пара добавлена в запрет.",
        "exclude_already": "Эта пара уже запрещена.", "exclude_closed": "После жеребьёвки сначала остановите игру.",
        "exclude_invalid": "Оба участника должны быть в игре и не совпадать.",
        "exclude_forbidden": "Действие доступно только админу.", "exclude_error": "Не удалось изменить запрет.",
        "exclude_removed": "✅ Запрет удалён.", "exclude_remove_error": "Не удалось удалить запрет.",
        "exclude_impossible": "⚠️ С текущими запретами жеребьёвка для готовых участников невозможна.",
        "draw_conflict": "С этими запретами невозможно назначить подарок каждому готовому участнику. Измените запреты или состав игроков.",
        "remind_before": "⏰ Дедлайн готовности — {deadline} МСК. Если участвуете, нажмите «Готово».",
        "remind_due": "⏰ Дедлайн готовности наступил. Вы всё ещё не готовы. Админ видит ваш статус; вступление пока открыто.",
        "admin_deadline_summary": "⏰ Дедлайн готовности наступил. Ещё не готовы ({count}):\n{people}",
        "prev_button": "‹ Назад", "next_button": "Далее ›",
        "oracle_button": "🔮 Оракул", "oracle_closed": "🔮 <b>Оракул</b>\n\nСтавки откроются после жеребьёвки. Чтобы участвовать, нажмите «Готово» до её начала.",
        "oracle_not_ready": "🔮 <b>Оракул</b>\n\nВы не успели нажать «Готово» до жеребьёвки. В этом раунде ставки недоступны.",
        "oracle_title": "🔮 <b>Оракул</b>\n\nУгадайте, кто ваш Тайный Санта. У вас виртуальные $1000: поставьте любую часть суммы на одного или нескольких игроков. Ставки видите только вы.\n\n💵 Поставлено: ${spent}\n💰 Осталось: ${free}\n\nВерная ставка умножается на {multiplier}. Неиспользованные деньги сохраняются. Менять ставки можно до открытия итогов админом.",
        "oracle_candidate": "{name} · ${amount}",
        "oracle_bet_prompt": "🔮 <b>Ставка на {name}</b>\n\nСейчас: ${current}. Доступно для этой ставки: ${maximum}.\nОтправьте сумму от 0 до {maximum} (не больше двух знаков после запятой). 0 удаляет ставку.",
        "oracle_invalid": "Введите сумму от 0 до $1000, не больше двух знаков после запятой.",
        "oracle_budget": "Недостаточно виртуальных денег. Уменьшите другие ставки или эту сумму.",
        "oracle_saved": "✅ Ставка сохранена.", "oracle_removed": "✅ Ставка удалена.",
        "oracle_error": "Не удалось сохранить ставку. Попробуйте позже.",
        "oracle_locked": "Ставки уже закрыты. Откройте Оракул, чтобы увидеть итог.",
        "oracle_revealed_title": "🔮 <b>Итоги Оракула</b>\n\nВаш Санта: {santa}\nВерная ставка: ${correct} × {multiplier} = ${payout}\nВаш итоговый баланс: <b>${balance}</b>\n\nЭто только виртуальная игра.",
        "oracle_reveal_button": "🔓 Открыть итоги Оракула",
        "oracle_reveal_confirm": "Открыть всем игрокам личность их Санты и итоги ставок? После этого менять ставки нельзя.",
        "oracle_reveal_done": "✅ Итоги Оракула открыты всем игрокам.",
        "oracle_reveal_notice": "🔮 Итоги Оракула открыты! Узнайте, кто был вашим Сантой и сколько принесли ваши ставки.",
        "oracle_reveal_already": "Итоги Оракула уже открыты.",
        "oracle_reveal_closed": "Сначала проведите жеребьёвку.",
        "oracle_reveal_error": "Не удалось открыть итоги. Попробуйте позже.",
    },
    "en": {
        "pending": "🎄 <b>Secret Santa</b>\n\nYou're in! Want to add a gift wish? It's optional. Tap Done when you're ready.\n\n👥 Ready: {ready}/{total}\n📝 Wish: {wish}\n🎭 Nickname: {nickname}",
        "ready": "🎄 <b>Secret Santa</b>\n\n✅ You're ready. Waiting for the draw.\n\n👥 Ready: {ready}/{total}\n📅 Date: {date}\n💰 Budget: {price}\n📝 Wish: {wish}\n🎭 Nickname: {nickname}",
        "drawn": "🎄 <b>Secret Santa</b>\n\n🎲 The draw is complete.\n\n👥 Ready: {ready}/{total}\n📅 Date: {date}\n💰 Budget: {price}\n📝 Wish: {wish}\n🎭 Nickname: {nickname}",
        "missed": "The draw has happened. You did not tap Done in time. The admin can stop the game and run a new draw.",
        "closed": "The draw is complete. New players cannot join for now.",
        "error": "Could not open the game. Please try again later.",
        "not_member": "You have not joined yet. Tap /start.",
        "not_set": "not set",
        "invite": "🔗 Invite link: {link}\n\nShare it. Anyone who taps Start in the bot enters this game.",
        "owner_link": "\n\n🔗 Invite link: {link}",
        "roster": "👥 <b>Players ({total})</b>\n\n{people}",
        "roster_empty": "No players yet.",
        "roster_line": "{status} {name} · Telegram: {telegram}",
        "wish_prompt": "📝 Send a gift wish in one message (up to 1000 characters).",
        "nick_prompt": "🎭 Send a nickname (up to 40 characters). Your Telegram identity will appear beside it.",
        "date_prompt": "📅 Send the date as YYYY-MM-DD.",
        "price_prompt": "💰 Send a positive gift budget.",
        "message_prompt": "💬 Message your Santa (up to 2000 characters). They will see your Telegram identity. You can send once every 10 seconds.",
        "message_recipient_disabled": "Santa can reply to the recipient only with ❄️, from their message or My recipient.",
        "wish_saved": "✅ Wish saved.",
        "nick_saved": "✅ Nickname saved.",
        "date_saved": "✅ Date saved.",
        "price_saved": "✅ Budget saved.",
        "message_sent": "✅ Message sent to Santa. They can see who you are.",
        "message_queued": "⏳ Message saved. Telegram connection was lost; the bot will retry delivery automatically.",
        "chat_cooldown": "⏳ You can send one message or snowflake every 10 seconds. Wait {seconds} more seconds.",
        "message_delivered_later": "✅ Your message reached Santa after a retry.",
        "message_failed_later": "❌ Your message could not reach Santa. Please send it again later.",
        "reaction_sent": "Snowflake sent.",
        "reaction_queued": "Snowflake saved. The bot will retry delivery automatically.",
        "reaction_already": "You already replied to this message with a snowflake.",
        "reaction_no_message": "No unanswered messages from your recipient.",
        "reaction_delivered_later": "✅ Snowflake delivered to your recipient after a retry.",
        "reaction_failed_later": "❌ The snowflake could not be delivered to your recipient.",
        "reaction_unavailable": "This button no longer works: the assignment changed or the game stopped.",
        "message_error": "Could not send the message. Please try again later.",
        "wish_invalid": "Wish must contain 1–1000 characters.",
        "nick_invalid": "Nickname must contain 1–40 characters.",
        "date_invalid": "Use YYYY-MM-DD for the date.",
        "price_invalid": "Enter a positive amount.",
        "message_invalid": "Message must contain 1–2000 characters.",
        "save_error": "Could not save. Please try again later.",
        "admin_only": "Only the bot admin can do that.",
        "ready_saved": "✅ You're ready. The other players were notified.",
        "ready_already": "You're already ready.",
        "ready_closed": "The draw is complete. The admin must stop the game before you can finish joining.",
        "ready_error": "Could not save your status.",
        "ready_not_member": "You're not in the game.",
        "ready_notice": "✅ {person} is now ready to play.",
        "draw_confirm": "Run the draw for {count} ready players? Registration will then close.",
        "draw_few": "At least two ready players are needed for the draw.",
        "draw_done": "✅ Draw complete. Players were notified.",
        "draw_already": "The draw is already complete.",
        "draw_error": "Could not run the draw.",
        "draw_notice": "🎲 The draw is complete. Tap the button to see your recipient.",
        "stop_confirm": "⚠️ Stop the game and cancel the draw? Assignments will be removed from the database, but messages already sent in Telegram will remain. You can run a new draw afterward.",
        "stop_done": "⏸ Game stopped. Assignments canceled; players and wishes kept. You can run a new draw.",
        "stop_error": "Could not stop the game. The draw may already be canceled.",
        "stop_notice": "⏸ The admin canceled the draw. Your old assignment is no longer valid. Wait for a new draw.",
        "assignment_wait": "Your result will appear after the draw.",
        "assignment": "🎁 <b>Your recipient: {name}</b>\n\nTelegram: {telegram}\n📅 Date: {date}\n💰 Budget: {price}\n📝 Wish: {wish}\n\n🤫 Keep your identity secret. You can reply once to each message with a snowflake ❄️.",
        "wish_notice": "📝 Your recipient changed their wish:\n\n{wish}",
        "message_notice": "💬 <b>Message from your recipient</b>\n👤 {person}\n\n{message}",
        "help": "🎄 <b>How to play</b>\n\n1. Open the bot link and tap Start to enter the game.\n2. Add an optional wish, then tap Done.\n3. Everyone can see players and readiness.\n4. The admin runs the draw. The recipient can message Santa, who replies once per message with a snowflake ❄️ and stays anonymous.",
        "kb_wish": "Gift wish 🎁", "kb_ready": "Done ✅", "kb_roster": "Players 👥",
        "kb_result": "My recipient 🎅", "kb_santa": "Message Santa 💬",
        "kb_hint": "Game buttons are below the message field.",
        "nick_button": "🎭 Change nickname", "date_button": "📅 Date", "price_button": "💰 Budget",
        "draw_button": "🎲 Start game", "stop_button": "⏸ Stop game",
        "confirm_draw": "Yes, draw", "confirm_stop": "Yes, stop",
        "cancel_button": "Cancel", "back_button": "‹ Back", "result_button": "🎁 My result",
        "reply_santa": "💬 Reply to Santa",
        "manage_button": "⚙️ Manage", "manage": "⚙️ <b>Manage game</b>\n\n📅 Date: {date}\n💰 Budget: {price}\n⏰ Ready deadline: {deadline}\n👥 Ready: {ready}/{total}\n⏳ Waiting: {pending}\n🚫 Excluded pairs: {exclusions}",
        "pending_names": "Still pending:",
        "deadline_button": "⏰ Deadline", "deadline_prompt": "Send the ready deadline as DD.MM.YYYY HH:MM (Moscow time). It triggers reminders but does not close registration. Send ‘remove’ to clear it.",
        "deadline_saved": "✅ Deadline saved: {deadline} Moscow time.", "deadline_cleared": "✅ Deadline removed.",
        "deadline_invalid": "Use a future date as DD.MM.YYYY HH:MM (Moscow time), or send ‘remove’.",
        "deadline_error": "Could not change the deadline. After the draw, stop the game first.",
        "exclude_button": "🚫 Exclude pairs", "exclude_title": "🚫 <b>Excluded pairs</b>\n\n{pairs}\n\nExclusions work both ways. Choose a player to add a pair.",
        "exclude_empty": "No exclusions yet.", "exclude_pick": "Choose the first player:",
        "exclude_with": "Choose who cannot be paired with {name}:",
        "exclude_add_button": "➕ Add exclusion", "exclude_added": "✅ Pair excluded.",
        "exclude_already": "This pair is already excluded.", "exclude_closed": "Stop the game before changing exclusions.",
        "exclude_invalid": "Choose two different players in the game.",
        "exclude_forbidden": "Only the admin can do that.", "exclude_error": "Could not change the exclusion.",
        "exclude_removed": "✅ Exclusion removed.", "exclude_remove_error": "Could not remove the exclusion.",
        "exclude_impossible": "⚠️ A draw is impossible with these exclusions and ready players.",
        "draw_conflict": "These exclusions prevent a complete draw for ready players. Change the exclusions or the player list.",
        "remind_before": "⏰ The ready deadline is {deadline} Moscow time. If you're playing, tap Done.",
        "remind_due": "⏰ The ready deadline has passed and you're still not ready. The admin can see your status; registration is still open.",
        "admin_deadline_summary": "⏰ Ready deadline reached. Still waiting for {count}:\n{people}",
        "prev_button": "‹ Previous", "next_button": "Next ›",
        "oracle_button": "🔮 Oracle", "oracle_closed": "🔮 <b>Oracle</b>\n\nBetting opens after the draw. Tap Done before the draw to take part.",
        "oracle_not_ready": "🔮 <b>Oracle</b>\n\nYou did not tap Done before the draw. Betting is unavailable in this round.",
        "oracle_title": "🔮 <b>Oracle</b>\n\nGuess who your Secret Santa is. You have virtual $1000 to split among one or more players. Only you can see your bets.\n\n💵 Staked: ${spent}\n💰 Available: ${free}\n\nA correct bet pays {multiplier}×. Unspent money stays in your balance. You can change bets until the admin reveals the results.",
        "oracle_candidate": "{name} · ${amount}",
        "oracle_bet_prompt": "🔮 <b>Bet on {name}</b>\n\nCurrent: ${current}. Available for this bet: ${maximum}.\nSend an amount from 0 to {maximum} (at most two decimal places). Send 0 to remove the bet.",
        "oracle_invalid": "Enter an amount from $0 to $1000, with at most two decimal places.",
        "oracle_budget": "Not enough virtual money. Reduce another bet or this amount.",
        "oracle_saved": "✅ Bet saved.", "oracle_removed": "✅ Bet removed.",
        "oracle_error": "Could not save your bet. Please try again.",
        "oracle_locked": "Bets are closed. Open Oracle to see the result.",
        "oracle_revealed_title": "🔮 <b>Oracle results</b>\n\nYour Santa: {santa}\nCorrect bet: ${correct} × {multiplier} = ${payout}\nFinal balance: <b>${balance}</b>\n\nThis game uses virtual money only.",
        "oracle_reveal_button": "🔓 Reveal Oracle results",
        "oracle_reveal_confirm": "Reveal each player's Santa and bet result? Bets cannot be changed after this.",
        "oracle_reveal_done": "✅ Oracle results revealed to all players.",
        "oracle_reveal_notice": "🔮 Oracle results are open! Find out who your Santa was and how your bets performed.",
        "oracle_reveal_already": "Oracle results are already open.",
        "oracle_reveal_closed": "Run the draw first.",
        "oracle_reveal_error": "Could not reveal results. Please try again.",
    },
}


def lang(context):
    return context.user_data.get("lang", "ru")


def t(context, key, **values):
    return COPY[lang(context)][key].format(**values)


def game_id():
    return db.single_game_id


def member(user_id):
    return next((row for row in db.get_participating_groups(user_id) if row[0] == game_id()), None)


def is_admin(user_id):
    game = db.get_group(game_id())
    return bool(game and game[1] == user_id)


def format_deadline(value):
    return value.astimezone(MSK).strftime("%d.%m.%Y %H:%M") if value else None


def button(context, key, action):
    return InlineKeyboardButton(t(context, key), callback_data=f"ui:{action}")


async def render(update, text, rows=None):
    markup = InlineKeyboardMarkup(rows) if rows else None
    if update.callback_query:
        await update.callback_query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)
    else:
        await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def bot_link(context):
    return "https://t.me/" + (await context.bot.get_me()).username


async def sync_keyboard(update, context, game, force=False):
    if game[4] and game[6]:
        rows = [[t(context, "kb_wish"), t(context, "kb_roster")],
                [t(context, "kb_result"), t(context, "oracle_button")],
                [t(context, "kb_santa")]]
    elif game[6] or game[4]:
        rows = [[t(context, "kb_wish"), t(context, "kb_roster")]]
    else:
        rows = [[t(context, "kb_wish"), t(context, "kb_ready")],
                [t(context, "kb_roster")]]
    admin = is_admin(update.effective_user.id)
    if admin:
        rows.append([t(context, "stop_button" if game[4] else "draw_button"),
                     t(context, "manage_button")])
    if not (game[4] and game[6]):
        rows.append([t(context, "oracle_button")])
    signature = (lang(context), bool(game[4]), bool(game[6]), admin)
    if not force and context.user_data.get("keyboard_signature") == signature:
        return
    context.user_data["keyboard_signature"] = signature
    await update.effective_message.reply_text(
        t(context, "kb_hint"),
        reply_markup=ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True),
    )


async def card(update, context, note=None, force_keyboard=False):
    game = member(update.effective_user.id)
    if not game:
        await update.effective_message.reply_text(t(context, "not_member"))
        return
    _, date, price, _, assigned, wish, ready, nickname, emoji = game
    people = db.get_room_participants(game_id())
    params = dict(ready=sum(bool(p[4]) for p in people), total=len(people),
                  date=html.escape(date) if date else t(context, "not_set"),
                  price=f"{price:g}" if price else t(context, "not_set"),
                  wish=html.escape(wish[:160]) if wish else t(context, "not_set"),
                  nickname=html.escape(f"{emoji} {nickname or update.effective_user.first_name or update.effective_user.id}")
                  if emoji else html.escape(nickname) if nickname else t(context, "not_set"))
    key = "drawn" if assigned and ready else "ready" if ready else "pending"
    text = t(context, key, **params)
    if assigned and not ready:
        text += "\n\n" + t(context, "missed")
    if is_admin(update.effective_user.id):
        text += t(context, "owner_link", link=html.escape(await bot_link(context)))
    if note:
        text = html.escape(note) + "\n\n" + text
    rows = []
    if is_admin(update.effective_user.id):
        rows.append([button(context, "stop_button" if assigned else "draw_button",
                            "stop" if assigned else "draw")])
        rows.append([button(context, "manage_button", "manage")])
    rows.append([button(context, "oracle_button", "oracle")])
    rows.append([button(context, "nick_button", "nick")])
    await render(update, text, rows)
    await sync_keyboard(update, context, game, force=force_keyboard)


async def admin_panel(update, context):
    if not is_admin(update.effective_user.id):
        await card(update, context, t(context, "admin_only"))
        return
    group = db.get_group(game_id())
    people = db.get_room_participants(game_id())
    ready = sum(bool(person[4]) for person in people)
    deadline = db.get_readiness_deadline()
    text = t(context, "manage", date=html.escape(group[2]) if group[2] else t(context, "not_set"),
             price=f"{group[3]:g}" if group[3] else t(context, "not_set"),
             deadline=(format_deadline(deadline) + " МСК") if deadline else t(context, "not_set"),
             ready=ready, total=len(people), pending=len(people) - ready,
             exclusions=len(db.get_excluded_pairs()))
    waiting = [person for person in people if not person[4]]
    if waiting:
        text += "\n\n" + t(context, "pending_names") + "\n"
        text += "\n".join("• " + person_identity(person)[0] + " · " + person_identity(person)[1]
                          for person in waiting[:15])
        if len(waiting) > 15:
            text += f"\n… +{len(waiting) - 15}"
    rows = [[button(context, "date_button", "date"), button(context, "price_button", "price")],
            [button(context, "deadline_button", "deadline"), button(context, "exclude_button", "exclude")],
            [button(context, "stop_button" if group[5] else "draw_button",
                    "stop" if group[5] else "draw")],
            [button(context, "back_button", "card")]]
    if group[5]:
        oracle_state = db.get_oracle_state(game_id(), update.effective_user.id)
        if oracle_state and not oracle_state["oracle_revealed"]:
            rows.insert(-1, [button(context, "oracle_reveal_button", "oracle_reveal")])
    await render(update, text, rows)


async def open_game(update, context):
    if update.effective_chat.type != "private":
        await update.effective_message.reply_text(await bot_link(context))
        return False
    user = update.effective_user
    status = db.join_single_game(user.id, user.username, user.first_name)
    if status == "closed":
        await update.effective_message.reply_text(t(context, "closed"), reply_markup=ReplyKeyboardRemove())
        return False
    if status == "error":
        await update.effective_message.reply_text(t(context, "error"))
        return False
    return True


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("pending", None)
    if await open_game(update, context):
        await card(update, context, force_keyboard=True)


async def menu_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)


async def setup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)


async def join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)


async def info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)


async def invite_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        await update.effective_message.reply_text(await bot_link(context))
        return
    if await open_game(update, context):
        await update.effective_message.reply_text(
            t(context, "invite", link=await bot_link(context)))


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await open_game(update, context):
        await render(update, t(context, "help"), [[button(context, "back_button", "card")]])
        await sync_keyboard(update, context, member(update.effective_user.id))


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("pending", None)
    if await open_game(update, context):
        await card(update, context)


def person_identity(person):
    user_id, username, first_name, nickname, _, emoji = person
    real = "@" + username if username else f"{first_name or user_id} · ID {user_id}"
    display = (emoji + " " if emoji else "") + (nickname or first_name or real)
    return html.escape(display), html.escape(real)


def player_button_name(person):
    user_id, username, first_name, nickname, _, emoji = person
    name = nickname or first_name or str(user_id)
    return ((emoji + " " if emoji else "") +
            (f"{name} (@{username})" if username else f"{name} (ID {user_id})"))[:55]


async def excluded_pairs_panel(update, context, page=0, note=None):
    if not is_admin(update.effective_user.id):
        await card(update, context, t(context, "admin_only"))
        return
    pairs = db.get_excluded_pairs()
    people = {person[0]: person for person in db.get_room_participants(game_id())}
    pages = max(1, (len(pairs) + 7) // 8)
    page = max(0, min(page, pages - 1))
    shown = pairs[page * 8:(page + 1) * 8]
    lines = []
    rows = []
    assigned = db.is_group_assigned(game_id())
    for a, b in shown:
        first = player_button_name(people[a]) if a in people else str(a)
        second = player_button_name(people[b]) if b in people else str(b)
        lines.append(f"• {html.escape(first)} ↔ {html.escape(second)}")
        if not assigned:
            rows.append([InlineKeyboardButton("✕ " + first[:18] + " ↔ " + second[:18],
                                              callback_data=f"ui:exclude_remove:{a}:{b}")])
    if page > 0 or page + 1 < pages:
        nav = []
        if page > 0:
            nav.append(button(context, "prev_button", f"exclude:{page - 1}"))
        if page + 1 < pages:
            nav.append(button(context, "next_button", f"exclude:{page + 1}"))
        rows.append(nav)
    if not assigned:
        rows.append([button(context, "exclude_add_button", "exclude_pick:0")])
    rows.append([button(context, "back_button", "manage")])
    body = t(context, "exclude_title", pairs="\n".join(lines) or t(context, "exclude_empty"))
    if assigned:
        body += "\n\n" + t(context, "exclude_closed")
    if note:
        body = html.escape(note) + "\n\n" + body
    await render(update, body, rows)


async def exclude_first_panel(update, context, page=0):
    if not is_admin(update.effective_user.id):
        await card(update, context, t(context, "admin_only"))
        return
    if db.is_group_assigned(game_id()):
        await excluded_pairs_panel(update, context, note=t(context, "exclude_closed"))
        return
    people = db.get_room_participants(game_id())
    pages = max(1, (len(people) + 7) // 8)
    page = max(0, min(page, pages - 1))
    rows = [[InlineKeyboardButton(player_button_name(p), callback_data=f"ui:exclude_with:{p[0]}:0")]
            for p in people[page * 8:(page + 1) * 8]]
    if page > 0 or page + 1 < pages:
        nav = []
        if page > 0:
            nav.append(button(context, "prev_button", f"exclude_pick:{page - 1}"))
        if page + 1 < pages:
            nav.append(button(context, "next_button", f"exclude_pick:{page + 1}"))
        rows.append(nav)
    rows.append([button(context, "back_button", "exclude:0")])
    await render(update, t(context, "exclude_pick"), rows)


async def exclude_second_panel(update, context, first_id, page=0):
    if not is_admin(update.effective_user.id):
        await card(update, context, t(context, "admin_only"))
        return
    if db.is_group_assigned(game_id()):
        await excluded_pairs_panel(update, context, note=t(context, "exclude_closed"))
        return
    all_people = db.get_room_participants(game_id())
    first = next((p for p in all_people if p[0] == first_id), None)
    if not first:
        await excluded_pairs_panel(update, context, note=t(context, "exclude_invalid"))
        return
    people = [p for p in all_people if p[0] != first_id]
    pages = max(1, (len(people) + 7) // 8)
    page = max(0, min(page, pages - 1))
    rows = [[InlineKeyboardButton(player_button_name(p),
                                 callback_data=f"ui:exclude_add:{first_id}:{p[0]}")]
            for p in people[page * 8:(page + 1) * 8]]
    if page > 0 or page + 1 < pages:
        nav = []
        if page > 0:
            nav.append(button(context, "prev_button", f"exclude_with:{first_id}:{page - 1}"))
        if page + 1 < pages:
            nav.append(button(context, "next_button", f"exclude_with:{first_id}:{page + 1}"))
        rows.append(nav)
    rows.append([button(context, "back_button", "exclude_pick:0")])
    await render(update, t(context, "exclude_with", name=html.escape(player_button_name(first))), rows)


async def roster(update, context):
    people = db.get_room_participants(game_id())
    lines = []
    for i, person in enumerate(people[:40], 1):
        display, real = person_identity(person)
        lines.append(f"{i}. " + t(context, "roster_line", status="✅" if person[4] else "⏳",
                                    name=display, telegram=real))
    if len(people) > 40:
        lines.append(f"… +{len(people) - 40}")
    await render(update, t(context, "roster", total=len(people),
                           people="\n".join(lines) or t(context, "roster_empty")),
                 [[button(context, "back_button", "card")]])


async def participants(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await open_game(update, context):
        await roster(update, context)


async def result(update, context):
    game = member(update.effective_user.id)
    assignment = db.get_assignment(game_id(), update.effective_user.id) if game else None
    if not assignment:
        await card(update, context, t(context, "assignment_wait"))
        return
    recipient_id, username, first_name, wish = assignment
    person = next((p for p in db.get_room_participants(game_id()) if p[0] == recipient_id), None)
    display, real = person_identity(person) if person else (html.escape(first_name or str(recipient_id)),
                                                          html.escape("@" + username if username else str(recipient_id)))
    text = t(context, "assignment", name=display, telegram=real,
             date=html.escape(game[1]) if game[1] else t(context, "not_set"),
             price=f"{game[2]:g}" if game[2] else t(context, "not_set"),
             wish=html.escape(wish) if wish else t(context, "not_set"))
    reaction_buttons = [InlineKeyboardButton(emoji, callback_data=f"ui:react_latest:{recipient_id}:{key}")
                        for key, emoji in REACTIONS.items()]
    await render(update, text, [reaction_buttons, [button(context, "back_button", "card")]])


def oracle_players(user_id):
    return [person for person in db.get_room_participants(game_id()) if person[4] and person[0] != user_id]


async def oracle_panel(update, context, note=None, page=0):
    user_id = update.effective_user.id
    state = db.get_oracle_state(game_id(), user_id)
    if not state or not state["is_assigned"] or not state["ready"]:
        key = "oracle_not_ready" if state and state["is_assigned"] else "oracle_closed"
        await render(update, t(context, key), [[button(context, "back_button", "card")]])
        return
    bets = db.get_oracle_bets(game_id(), state["draw_generation"], user_id)
    if bets is None:
        await card(update, context, t(context, "oracle_error"))
        return
    people = oracle_players(user_id)
    if state["oracle_revealed"]:
        santa = next((person for person in people if person[0] == state["actual_santa_id"]), None)
        if santa is None:
            await card(update, context, t(context, "oracle_error"))
            return
        display, real = person_identity(santa)
        balance, correct, payout = oracle_balance(bets, santa[0], len(people))
        text = t(context, "oracle_revealed_title", santa=f"{display} · Telegram: {real}",
                 correct=money(correct), multiplier=len(people), payout=money(payout), balance=money(balance))
        if note:
            text = html.escape(note) + "\n\n" + text
        await render(update, text, [[button(context, "back_button", "card")]])
        return
    spent = sum(bets.values(), Decimal("0"))
    text = t(context, "oracle_title", spent=money(spent), free=money(BANK - spent), multiplier=len(people))
    if note:
        text = html.escape(note) + "\n\n" + text
    page = max(0, min(page, (len(people) - 1) // 8))
    rows = []
    for person in people[page * 8:(page + 1) * 8]:
        label = f"{player_button_name(person)} · ${money(bets.get(person[0], 0))}"
        rows.append([InlineKeyboardButton(label[:60], callback_data=f"ui:oracle_bet:{state['draw_generation']}:{person[0]}")])
    nav = []
    if page:
        nav.append(InlineKeyboardButton(t(context, "prev_button"), callback_data=f"ui:oracle:{page - 1}"))
    if (page + 1) * 8 < len(people):
        nav.append(InlineKeyboardButton(t(context, "next_button"), callback_data=f"ui:oracle:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([button(context, "back_button", "card")])
    await render(update, text, rows)


async def oracle_bet_prompt(update, context, generation, candidate_id):
    user_id = update.effective_user.id
    state = db.get_oracle_state(game_id(), user_id)
    if not state or not state["is_assigned"] or not state["ready"]:
        await card(update, context, t(context, "oracle_closed"))
        return
    if state["draw_generation"] != generation:
        await oracle_panel(update, context, t(context, "oracle_locked"))
        return
    if state["oracle_revealed"]:
        await oracle_panel(update, context, t(context, "oracle_locked"))
        return
    person = next((p for p in oracle_players(user_id) if p[0] == candidate_id), None)
    bets = db.get_oracle_bets(game_id(), state["draw_generation"], user_id)
    if person is None or bets is None:
        await oracle_panel(update, context, t(context, "oracle_error"))
        return
    current = bets.get(candidate_id, Decimal("0"))
    maximum = BANK - sum(bets.values(), Decimal("0")) + current
    display, real = person_identity(person)
    context.user_data["pending"] = f"oracle:{generation}:{candidate_id}"
    await render(update, t(context, "oracle_bet_prompt", name=f"{display} · Telegram: {real}",
                           current=money(current), maximum=money(maximum)),
                 [[button(context, "cancel_button", "oracle")]])


async def oracle_bet_input(update, context, pending, value):
    try:
        _, generation_text, candidate_text = pending.split(":")
        generation, candidate_id = int(generation_text), int(candidate_text)
    except (ValueError, IndexError):
        context.user_data.pop("pending", None)
        await oracle_panel(update, context)
        return
    amount = parse_stake(value)
    if amount is None:
        await update.effective_message.reply_text(t(context, "oracle_invalid"))
        return
    state = db.get_oracle_state(game_id(), update.effective_user.id)
    if not state or state["draw_generation"] != generation or not state["is_assigned"] or state["oracle_revealed"]:
        context.user_data.pop("pending", None)
        await oracle_panel(update, context, t(context, "oracle_locked"))
        return
    status = db.set_oracle_bet(game_id(), update.effective_user.id, candidate_id, amount, generation)
    if status in ("saved", "removed"):
        context.user_data.pop("pending", None)
        await oracle_panel(update, context, t(context, "oracle_" + status))
    elif status == "closed":
        context.user_data.pop("pending", None)
        await oracle_panel(update, context, t(context, "oracle_locked"))
    else:
        await update.effective_message.reply_text(t(context, "oracle_budget" if status == "budget" else "oracle_error"))


async def reveal_oracle(update, context, confirm=False):
    if not is_admin(update.effective_user.id):
        await card(update, context, t(context, "admin_only"))
        return
    state = db.get_oracle_state(game_id(), update.effective_user.id)
    if not state or not state["is_assigned"]:
        await card(update, context, t(context, "oracle_reveal_closed"))
        return
    if state["oracle_revealed"]:
        await card(update, context, t(context, "oracle_reveal_already"))
        return
    if not confirm:
        await render(update, t(context, "oracle_reveal_confirm"),
                     [[button(context, "oracle_reveal_button", "oracle_reveal_confirm")],
                      [button(context, "cancel_button", "manage")]])
        return
    status = db.reveal_oracle(game_id(), update.effective_user.id)
    if status == "revealed":
        await card(update, context, t(context, "oracle_reveal_done"))
        await notify_all(context, "oracle_reveal_notice", ready_only=True)
    else:
        await card(update, context, t(context, "oracle_reveal_" + status
                                      if status in ("already", "closed", "error") else "admin_only"))


async def my_assignment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await open_game(update, context):
        await result(update, context)


async def notify_ready(context, user_id):
    people = db.get_room_participants(game_id())
    joined = next((p for p in people if p[0] == user_id), None)
    if not joined:
        return
    display, real = person_identity(joined)
    for person in people:
        if person[0] == user_id:
            continue
        try:
            await context.bot.send_message(person[0],
                t(context, "ready_notice", person=f"<b>{display}</b> · Telegram: {real}"),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[button(context, "kb_roster", "roster")]]))
        except Exception as exc:
            logger.warning("Could not notify player %s: %s", person[0], exc)


async def notify_all(context, key, ready_only=False):
    people = db.get_ready_participants(game_id()) if ready_only else db.get_room_participants(game_id())
    for person in people:
        try:
            user_lang = context.application.user_data.get(person[0], {}).get("lang", "ru")
            copy = COPY[user_lang if user_lang in COPY else "ru"]
            action = "result" if key == "draw_notice" else "oracle" if key == "oracle_reveal_notice" else None
            label = copy["result_button" if action == "result" else "oracle_button"] if action else None
            markup = InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=f"ui:{action}")]]) if action else None
            await context.bot.send_message(person[0], copy[key], reply_markup=markup)
        except Exception as exc:
            logger.warning("Could not notify player %s: %s", person[0], exc)


async def send_due_reminders(application):
    due = db.claim_due_reminder()
    if not due:
        return
    stage, deadline = due
    pending = [person for person in db.get_room_participants(game_id()) if not person[4]]
    for person in pending:
        user_lang = application.user_data.get(person[0], {}).get("lang", "ru")
        copy = COPY[user_lang if user_lang in COPY else "ru"]
        key = "remind_before" if stage == 1 else "remind_due"
        text = copy[key].format(deadline=format_deadline(deadline))
        markup = InlineKeyboardMarkup([[
            InlineKeyboardButton(copy["kb_ready"], callback_data="ui:ready")
        ]])
        try:
            await application.bot.send_message(person[0], text, reply_markup=markup)
        except Exception as exc:
            logger.warning("Could not send readiness reminder to %s: %s", person[0], exc)
    if stage == 2:
        group = db.get_group(game_id())
        if group:
            lines = []
            for person in pending[:30]:
                display, real = person_identity(person)
                lines.append(f"• {display} · Telegram: {real}")
            if len(pending) > 30:
                lines.append(f"… +{len(pending) - 30}")
            text = COPY["ru"]["admin_deadline_summary"].format(
                count=len(pending), people="\n".join(lines) or "—")
            try:
                await application.bot.send_message(group[1], text, parse_mode=ParseMode.HTML)
            except Exception as exc:
                logger.warning("Could not send deadline summary to admin: %s", exc)


async def reminder_loop(application):
    while True:
        try:
            await send_due_reminders(application)
        except Exception:
            logger.exception("Readiness reminder loop failed")
        await asyncio.sleep(60)


def chat_delivery_payload(message):
    copy = COPY[message["language"]]
    if message["kind"] == "reaction":
        source_id = db.get_chat_source_message_id(message["reply_to_message_id"])
        options = ({"reply_parameters": ReplyParameters(
            message_id=source_id, allow_sending_without_reply=True)} if source_id else {})
        return message["body"], options
    person = next((p for p in db.get_room_participants(message["group_id"])
                   if p[0] == message["sender_id"]), None)
    if not person:
        return None
    display, real = person_identity(person)
    text = copy["message_notice"].format(
        person=f"<b>{display}</b> · Telegram: {real}", message=html.escape(message["body"]))
    rows = [[InlineKeyboardButton(emoji, callback_data=f"ui:react:{message['sender_id']}:{message['id']}:{key}")
             for key, emoji in REACTIONS.items()]]
    return text, {"parse_mode": ParseMode.HTML, "reply_markup": InlineKeyboardMarkup(rows)}


async def deliver_chat_message(bot, message):
    current = db.chat_message_is_current(message)
    if current is None:
        db.defer_chat_message(message["id"], "DatabaseUnavailable", 30)
        return "queued"
    if not current:
        db.fail_chat_message(message["id"], "AssignmentChanged")
        return "failed"
    payload = chat_delivery_payload(message)
    if not payload:
        db.fail_chat_message(message["id"], "SenderMissing")
        return "failed"
    text, options = payload
    try:
        sent = await bot.send_message(message["recipient_id"], text, **options)
    except (NetworkError, RetryAfter) as exc:
        delay = min(600, 30 * (2 ** min(message["attempts"], 4)))
        if isinstance(exc, RetryAfter):
            wait = exc.retry_after
            delay = max(delay, int(wait.total_seconds() if hasattr(wait, "total_seconds") else wait) + 1)
        db.defer_chat_message(message["id"], type(exc).__name__, delay)
        logger.warning("Chat delivery deferred: id=%s chat=%s retry_in=%ss",
                       message["id"], message["recipient_id"], delay)
        return "queued"
    except Exception as exc:
        db.fail_chat_message(message["id"], type(exc).__name__)
        logger.warning("Chat delivery failed: id=%s chat=%s error=%s",
                       message["id"], message["recipient_id"], type(exc).__name__)
        return "failed"
    if not db.mark_chat_message_sent(message["id"], sent.message_id):
        logger.error("Chat message delivered but status update failed: id=%s", message["id"])
    return "sent"


async def chat_delivery_loop(application):
    while True:
        try:
            for _ in range(20):
                message = db.claim_due_chat_message()
                if not message:
                    break
                status = await deliver_chat_message(application.bot, message)
                key = ("message_" if message["kind"] == "text" else "reaction_") + (
                    "delivered_later" if status == "sent" else "failed_later" if status == "failed" else "")
                if not key.endswith("_"):
                    try:
                        await application.bot.send_message(message["sender_id"],
                            COPY[message["language"]][key])
                    except Exception as exc:
                        logger.warning("Could not notify chat sender %s: %s",
                                       message["sender_id"], type(exc).__name__)
        except Exception:
            logger.exception("Queued chat delivery failed")
        await asyncio.sleep(10)


async def relay(update, context, message):
    game = member(update.effective_user.id)
    if not game or not game[4] or not game[6]:
        return "assignment_wait"
    if not 1 <= len(message) <= 2000:
        return "message_invalid"
    santa = db.get_secret_santa_for_user(game_id(), update.effective_user.id)
    if not santa:
        return "message_error"
    queued = db.queue_chat_message(game_id(), update.effective_user.id, santa[0],
                                   "text", message, lang(context),
                                   source_message_id=update.effective_message.message_id)
    if not queued:
        return "message_error"
    if "rate_limited" in queued:
        return "chat_cooldown", queued["rate_limited"]
    status = await deliver_chat_message(context.bot, queued)
    return "message_sent" if status == "sent" else "message_queued" if status == "queued" else "message_error"


async def send_reaction(update, context, parts):
    query = update.callback_query
    try:
        recipient_id = int(parts[2])
        if parts[1] == "react_latest" and len(parts) == 4:
            reply_to_id = None
            key = parts[3]
        elif parts[1] == "react" and len(parts) == 5:
            reply_to_id = int(parts[3])
            key = parts[4]
        else:
            raise ValueError
        emoji = REACTIONS[key]
    except (IndexError, ValueError, KeyError):
        await query.answer(t(context, "reaction_unavailable"), show_alert=True)
        return
    game = member(update.effective_user.id)
    assignment = db.get_assignment(game_id(), update.effective_user.id) if game and game[4] and game[6] else None
    if not assignment or assignment[0] != recipient_id:
        await query.answer(t(context, "reaction_unavailable"), show_alert=True)
        return
    queued = db.queue_chat_message(game_id(), update.effective_user.id, recipient_id,
                                   "reaction", emoji, lang(context), reply_to_id=reply_to_id)
    if not queued:
        await query.answer(t(context, "reaction_unavailable"), show_alert=True)
        return
    if "already_reacted" in queued:
        await query.answer(t(context, "reaction_already"), show_alert=True)
        return
    if "no_unanswered" in queued:
        await query.answer(t(context, "reaction_no_message"), show_alert=True)
        return
    if "rate_limited" in queued:
        await query.answer(t(context, "chat_cooldown", seconds=queued["rate_limited"]), show_alert=True)
        return
    status = await deliver_chat_message(context.bot, queued)
    if status == "failed":
        await query.answer(t(context, "message_error"), show_alert=True)
        return
    await query.answer(t(context, "reaction_sent" if status == "sent" else "reaction_queued"))


async def prompt(update, context, action):
    game = member(update.effective_user.id)
    if action == "message_recipient":
        await card(update, context, t(context, "message_recipient_disabled"))
        return
    if action in ("date", "price", "deadline") and not is_admin(update.effective_user.id):
        await card(update, context, t(context, "admin_only"))
        return
    if action == "message" and not (game and game[4] and game[6]):
        await card(update, context, t(context, "assignment_wait"))
        return
    context.user_data["pending"] = action
    await render(update, t(context, action + "_prompt"),
                 [[button(context, "cancel_button", "card")]])


async def handle_input(update, context, action, value):
    user_id = update.effective_user.id
    if action == "wish":
        if not 1 <= len(value) <= 1000:
            return "wish_invalid"
        if not db.set_wish(game_id(), user_id, value):
            return "save_error"
        if db.is_group_assigned(game_id()):
            santa = db.get_secret_santa_for_user(game_id(), user_id)
            if santa:
                try:
                    await context.bot.send_message(santa[0], t(context, "wish_notice", wish=html.escape(value)),
                                                   parse_mode=ParseMode.HTML)
                except Exception as exc:
                    logger.warning("Could not notify Santa about wish: %s", exc)
        return t(context, "wish_saved") + "\n" + wish_compliment(context, lang(context))
    if action == "nick":
        nickname = " ".join(value.split())
        if not 1 <= len(nickname) <= 40:
            return "nick_invalid"
        return "nick_saved" if db.set_nickname(game_id(), user_id, nickname) else "save_error"
    if action in ("date", "price"):
        if not is_admin(user_id):
            return "admin_only"
        if action == "date":
            try:
                if len(value) != 10 or datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d") != value:
                    raise ValueError
            except ValueError:
                return "date_invalid"
            return "date_saved" if db.update_group_settings(game_id(), event_date=value) else "save_error"
        try:
            price = float(value.replace(",", "."))
            if not 0 < price <= 1_000_000_000:
                raise ValueError
        except ValueError:
            return "price_invalid"
        return "price_saved" if db.update_group_settings(game_id(), max_price=price) else "save_error"
    if action == "deadline":
        if not is_admin(user_id):
            return "admin_only"
        if value.lower() in ("убрать", "remove"):
            return "deadline_cleared" if db.set_readiness_deadline(user_id, None) else "deadline_error"
        try:
            deadline = datetime.strptime(value, "%d.%m.%Y %H:%M").replace(tzinfo=MSK)
            if deadline <= datetime.now(MSK):
                raise ValueError
        except ValueError:
            return "deadline_invalid"
        if not db.set_readiness_deadline(user_id, deadline):
            return "deadline_error"
        return t(context, "deadline_saved", deadline=format_deadline(deadline))
    if action == "message":
        return await relay(update, context, value)
    if action == "message_recipient":
        return "message_recipient_disabled"
    return "error"


async def apply_input(update, context, action, value):
    result = await handle_input(update, context, action, value)
    if isinstance(result, tuple) and result[0] == "chat_cooldown":
        await update.effective_message.reply_text(t(context, "chat_cooldown", seconds=result[1]))
        return
    if result in ("wish_invalid", "nick_invalid", "date_invalid", "price_invalid", "deadline_invalid",
                  "deadline_error", "message_invalid", "save_error", "admin_only", "assignment_wait",
                  "message_error", "message_recipient_disabled", "error"):
        await update.effective_message.reply_text(t(context, result))
        return
    context.user_data.pop("pending", None)
    await card(update, context, result if action == "wish" or (action == "deadline" and result != "deadline_cleared") else t(context, result))


async def mark_ready(update, context):
    status = db.mark_ready(game_id(), update.effective_user.id)
    await card(update, context, t(context, "ready_saved" if status == "ready" else "ready_" + status))
    if status == "ready":
        await notify_ready(context, update.effective_user.id)


async def draw(update, context, confirm=False):
    if not is_admin(update.effective_user.id):
        await card(update, context, t(context, "admin_only"))
        return
    if db.is_group_assigned(game_id()):
        await card(update, context, t(context, "draw_already"))
        return
    count = len(db.get_ready_participants(game_id()))
    if count < 2:
        await card(update, context, t(context, "draw_few"))
        return
    if not db.can_assign_single_game():
        await card(update, context, t(context, "draw_conflict"))
        return
    if not confirm:
        await render(update, t(context, "draw_confirm", count=count),
                     [[button(context, "confirm_draw", "draw_confirm")],
                      [button(context, "cancel_button", "card")]])
        return
    if not db.assign_secret_santas(game_id()):
        await card(update, context, t(context, "draw_conflict" if not db.can_assign_single_game() else "draw_error"))
        return
    await card(update, context, t(context, "draw_done"))
    await notify_all(context, "draw_notice", ready_only=True)


async def stop(update, context, confirm=False):
    if not is_admin(update.effective_user.id):
        await card(update, context, t(context, "admin_only"))
        return
    if not confirm:
        if not db.is_group_assigned(game_id()):
            await card(update, context, t(context, "stop_error"))
            return
        await render(update, t(context, "stop_confirm"),
                     [[button(context, "confirm_stop", "stop_confirm")],
                      [button(context, "cancel_button", "card")]])
        return
    if not db.reset_single_game_draw(update.effective_user.id):
        await card(update, context, t(context, "stop_error"))
        return
    await card(update, context, t(context, "stop_done"))
    await notify_all(context, "stop_notice")


async def ui_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = update.callback_query.data or ""
    parts = data.split(":")
    action = parts[1] if data.startswith("ui:") and len(parts) > 1 else "card"
    if action in ("react", "react_latest"):
        if not await open_game(update, context):
            await update.callback_query.answer()
            return
        await send_reaction(update, context, parts)
        return
    await update.callback_query.answer()
    if not await open_game(update, context):
        return
    if action == "language":
        context.user_data["lang"] = "en" if lang(context) == "ru" else "ru"
        context.user_data.pop("keyboard_signature", None)
        await card(update, context)
    elif action in ("roster", "room_roster"):
        await roster(update, context)
    elif action == "result":
        await result(update, context)
    elif action == "oracle":
        try:
            page = int(parts[2]) if len(parts) > 2 else 0
        except ValueError:
            page = 0
        await oracle_panel(update, context, page=page)
    elif action == "oracle_bet":
        try:
            await oracle_bet_prompt(update, context, int(parts[2]), int(parts[3]))
        except (ValueError, IndexError):
            await oracle_panel(update, context)
    elif action == "oracle_reveal":
        await reveal_oracle(update, context)
    elif action == "oracle_reveal_confirm":
        await reveal_oracle(update, context, confirm=True)
    elif action == "manage":
        await admin_panel(update, context)
    elif action == "exclude":
        try:
            page = int(parts[2]) if len(parts) > 2 else 0
        except ValueError:
            page = 0
        await excluded_pairs_panel(update, context, page)
    elif action in ("exclude_pick", "exclude_with", "exclude_add", "exclude_remove"):
        if not is_admin(update.effective_user.id):
            await card(update, context, t(context, "admin_only"))
            return
        try:
            if action == "exclude_pick":
                await exclude_first_panel(update, context, int(parts[2]))
            elif action == "exclude_with":
                await exclude_second_panel(update, context, int(parts[2]), int(parts[3]))
            elif action == "exclude_add":
                status = db.add_excluded_pair(update.effective_user.id, int(parts[2]), int(parts[3]))
                note = t(context, "exclude_" + status)
                if status == "added" and len(db.get_ready_participants(game_id())) >= 2 and not db.can_assign_single_game():
                    note += "\n" + t(context, "exclude_impossible")
                await excluded_pairs_panel(update, context, note=note)
            else:
                removed = db.remove_excluded_pair(update.effective_user.id, int(parts[2]), int(parts[3]))
                await excluded_pairs_panel(update, context,
                                           note=t(context, "exclude_removed" if removed else "exclude_remove_error"))
        except (IndexError, ValueError):
            await excluded_pairs_panel(update, context, note=t(context, "exclude_invalid"))
    elif action in ("wish", "nick", "date", "price", "deadline", "message", "message_recipient"):
        await prompt(update, context, action)
    elif action == "ready":
        await mark_ready(update, context)
    elif action in ("draw", "room_draw"):
        await draw(update, context)
    elif action in ("draw_confirm", "room_draw_confirm"):
        await draw(update, context, confirm=True)
    elif action == "stop":
        await stop(update, context)
    elif action == "stop_confirm":
        await stop(update, context, confirm=True)
    elif action == "help":
        await render(update, t(context, "help"), [[button(context, "back_button", "card")]])
    else:
        context.user_data.pop("pending", None)
        await card(update, context)


async def private_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private" or not await open_game(update, context):
        return
    value = update.effective_message.text.strip()
    actions = {t(context, "kb_wish"): "wish", t(context, "kb_ready"): "ready",
               t(context, "kb_roster"): "roster", t(context, "kb_result"): "result",
               t(context, "kb_santa"): "message", t(context, "oracle_button"): "oracle",
               t(context, "draw_button"): "draw", t(context, "stop_button"): "stop",
               t(context, "manage_button"): "manage", "🎲 Жеребьёвка": "draw",
               "Создать комнату 🛠️": "card", "Войти в комнату 🚪": "card",
               "Мои комнаты 🎁": "card", "Кто в комнате 👥": "roster",
               "Ссылка на комнату 🔗": "card", "Мой ник 🎭": "nick"}
    action = actions.get(value)
    if action:
        context.user_data.pop("pending", None)
        if action in ("wish", "nick", "message", "message_recipient"):
            await prompt(update, context, action)
        elif action == "ready":
            await mark_ready(update, context)
        elif action == "roster":
            await roster(update, context)
        elif action == "result":
            await result(update, context)
        elif action == "oracle":
            await oracle_panel(update, context)
        elif action == "draw":
            await draw(update, context)
        elif action == "stop":
            await stop(update, context)
        elif action == "manage":
            await admin_panel(update, context)
        else:
            await card(update, context)
        return
    pending = context.user_data.get("pending")
    if pending and pending.startswith("oracle:"):
        await oracle_bet_input(update, context, pending, value)
    elif pending:
        await apply_input(update, context, pending, value)
    else:
        await card(update, context)


async def wish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await open_game(update, context):
        if context.args:
            await apply_input(update, context, "wish", " ".join(context.args))
        else:
            await prompt(update, context, "wish")


async def chat_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await open_game(update, context):
        if context.args:
            await apply_input(update, context, "message", " ".join(context.args))
        else:
            await prompt(update, context, "message")


async def oracle_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await open_game(update, context):
        await oracle_panel(update, context)


async def set_date(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await open_game(update, context):
        if context.args:
            await apply_input(update, context, "date", context.args[0])
        else:
            await prompt(update, context, "date")


async def set_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await open_game(update, context):
        if context.args:
            await apply_input(update, context, "price", context.args[0])
        else:
            await prompt(update, context, "price")


async def deadline_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await open_game(update, context):
        if context.args:
            await apply_input(update, context, "deadline", " ".join(context.args))
        else:
            await prompt(update, context, "deadline")


async def exclude_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await open_game(update, context):
        await excluded_pairs_panel(update, context)


async def assign(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await open_game(update, context):
        await draw(update, context)


async def lang_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await open_game(update, context):
        return
    if context.args and context.args[0].lower() in ("ru", "en"):
        context.user_data["lang"] = context.args[0].lower()
        context.user_data.pop("keyboard_signature", None)
    await card(update, context)
