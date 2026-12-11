"""One bot-wide Secret Santa game, managed in private chat by one admin."""

import html
import logging
import asyncio
import secrets
from decimal import Decimal
from datetime import datetime, timedelta, timezone

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove, ReplyParameters, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter
from telegram.ext import ContextTypes

from bot.compliments import wish_compliment
from bot.broadcasts import MAX_BROADCAST_LENGTH
from bot.oracle import cents, money, parse_stake
from bot.rps import DRAW_SIDE_ID, MOVES
from bot.utils import db, rps, broadcasts

logger = logging.getLogger(__name__)
MSK = timezone(timedelta(hours=3))
REACTIONS = {"snowflake": "❄️"}

COPY = {
    "ru": {
        "pending": "🎄 <b>Тайный Санта</b>\n\nВы в игре! Хотите написать пожелание к подарку? Оно необязательно. Когда закончите, нажмите «Готово».\n\n👥 Готовы: {ready}/{total}\n📝 Пожелание: {wish}\n🎭 Ник: {nickname}",
        "ready": "🎄 <b>Тайный Санта</b>\n\n✅ Вы готовы. Ждём жеребьёвку.\n\n👥 Готовы: {ready}/{total}\n📅 Дата: {date}\n💰 Бюджет: {price}\n📝 Пожелание: {wish}\n🎭 Ник: {nickname}",
        "drawn": "🎄 <b>Тайный Санта</b>\n\n🎲 Жеребьёвка проведена.\n\n👥 Готовы: {ready}/{total}\n📅 Дата: {date}\n💰 Бюджет: {price}\n📝 Пожелание: {wish}\n🎭 Ник: {nickname}",
        "missed": "В этой жеребьёвке вам не назначен получатель. Админ может остановить игру и провести новую жеребьёвку.",
        "closed": "Жеребьёвка уже проведена. Новые участники пока не могут вступить.",
        "error": "Не удалось открыть игру. Попробуйте позже.",
        "not_member": "Вы ещё не вступили в игру. Нажмите /start.",
        "not_set": "не указано",
        "invite": "🔗 Ссылка для приглашения: {link}\n\nОтправьте её в чат. Каждый, кто нажмёт Start в боте, попадёт в эту игру.",
        "owner_link": "\n\n🔗 Ссылка для приглашения: {link}",
        "roster": "👥 <b>Участники ({total})</b>\n\n{people}",
        "roster_empty": "Пока никого нет.",
        "roster_line": "{status} {name} · Telegram: {telegram} · 💵 ${balance}",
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
        "draw_confirm": "Провести жеребьёвку для всех {count} участников комнаты? После этого вступление закроется.",
        "draw_few": "Для жеребьёвки нужны хотя бы два участника в комнате.",
        "draw_done": "✅ Жеребьёвка проведена. Уведомления участникам отправляются.",
        "draw_already": "Жеребьёвка уже проведена.",
        "draw_error": "Не удалось провести жеребьёвку.",
        "draw_notice": "🎲 Игра началась!\n\n🎁 Вы дарите подарок: <b>{name}</b>\nTelegram: {telegram}\n\nПожелание получателя и кнопки доступны в разделе «Кому дарю». ❄️",
        "draw_notice_status": "\n\n📨 Оповещения: {sent}/{total} приняты Telegram, {pending} в очереди, {failed} не доставлены.",
        "stop_confirm": "⚠️ Остановить игру и отменить жеребьёвку? Назначения в базе будут удалены, но уже полученные сообщения останутся у участников в Telegram. После остановки можно провести новую жеребьёвку.",
        "stop_done": "⏸ Игра остановлена. Назначения отменены; участники и пожелания сохранены. Можно провести новую жеребьёвку.",
        "stop_error": "Не удалось остановить игру. Возможно, жеребьёвка уже отменена.",
        "stop_notice": "⏸ Админ отменил жеребьёвку. Старое назначение больше не действует. Дождитесь новой жеребьёвки.",
        "assignment_wait": "Результат появится после жеребьёвки.",
        "assignment": "🎁 <b>Вы дарите подарок: {name}</b>\n\nTelegram: {telegram}\n📅 Дата: {date}\n💰 Бюджет: {price}\n📝 Пожелание: {wish}\n\n🤫 Не раскрывайте себя получателю. На каждое его сообщение можно ответить одной снежинкой ❄️.",
        "wish_notice": "📝 Игрок <b>{name}</b> обновил пожелание к подарку. Откройте «Кому дарю», чтобы увидеть текущий текст.",
        "wish_notice_open": "🎁 Кому дарю",
        "reaction_reply_button": "❄️ Ответить",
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
        "broadcast_button": "📣 Написать всем", "broadcast_status_button": "📬 Статус рассылки",
        "broadcast_refresh_button": "🔄 Обновить",
        "broadcast_prompt": "📣 Напишите сообщение для всех участников игры (до 3000 символов). Сначала покажу его вам для проверки.",
        "broadcast_invalid": "Нужен непустой текст длиной до 3000 символов. Отправьте другой текст или нажмите «Отмена».",
        "broadcast_preview": "📣 <b>Предпросмотр рассылки</b>\n\n{body}\n\nПолучат: {count} участников. Отправить?",
        "broadcast_confirm_button": "📨 Отправить всем",
        "broadcast_queued": "📨 Рассылка №{id} поставлена в очередь для {count} участников.",
        "broadcast_already": "Эта рассылка уже поставлена в очередь. Повторных сообщений не будет.",
        "broadcast_stale": "Предпросмотр устарел. Создайте сообщение заново.",
        "broadcast_error": "Не удалось создать рассылку. Попробуйте позже.",
        "broadcast_empty": "Рассылок пока нет.",
        "broadcast_status": "📬 <b>Рассылка №{id}</b>\n\nПолучателей: {total}\nПринято Telegram: {sent}\nОжидают отправки: {pending}\nНе доставлено: {failed}\nУже не в игре: {cancelled}",
        "broadcast_header": "📣 <b>Сообщение от организатора</b>\n\n{body}",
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
        "exclude_impossible": "⚠️ С текущими запретами жеребьёвка для всех участников невозможна.",
        "draw_conflict": "С этими запретами невозможно назначить подарок каждому участнику. Измените запреты или состав игроков.",
        "remind_before": "⏰ Дедлайн готовности — {deadline} МСК. Если участвуете, нажмите «Готово».",
        "remind_due": "⏰ Дедлайн готовности наступил. Вы всё ещё не готовы. Админ видит ваш статус; вступление пока открыто.",
        "admin_deadline_summary": "⏰ Дедлайн готовности наступил. Ещё не готовы ({count}):\n{people}",
        "prev_button": "‹ Назад", "next_button": "Далее ›",
        "oracle_button": "🔮 Оракул", "oracle_closed": "🔮 <b>Оракул</b>\n\nСтавки откроются после жеребьёвки.",
        "oracle_not_assigned": "🔮 <b>Оракул</b>\n\nВ этой жеребьёвке вам не назначен получатель.",
        "oracle_title": "🔮 <b>Оракул</b>\n\nУгадайте, кто ваш Тайный Санта. Стартовый баланс — $1000, общий с дуэлями. Ставки видите только вы.\n\n💵 В ставках Оракула: ${spent}\n💰 Доступно в кошельке: ${free}\n\nВерная ставка умножается на {multiplier}. Менять ставки можно до открытия итогов админом.",
        "oracle_candidate": "{name} · ${amount}",
        "oracle_bet_prompt": "🔮 <b>Ставка на {name}</b>\n\nСейчас: ${current}. Доступно для этой ставки: ${maximum}.\nОтправьте сумму от 0 до {maximum} (не больше двух знаков после запятой). 0 удаляет ставку.",
        "oracle_invalid": "Введите сумму от 0 до доступного баланса, не больше двух знаков после запятой.",
        "oracle_budget": "Недостаточно виртуальных денег. Уменьшите другие ставки или эту сумму.",
        "oracle_saved": "✅ Ставка сохранена.", "oracle_removed": "✅ Ставка удалена.",
        "oracle_error": "Не удалось сохранить ставку. Попробуйте позже.",
        "oracle_locked": "Ставки уже закрыты. Откройте Оракул, чтобы увидеть итог.",
        "oracle_revealed_title": "🔮 <b>Итоги Оракула</b>\n\nВаш Санта: {santa}\nВерная ставка: ${correct} × {multiplier} = ${payout}\nОбщий баланс сейчас: <b>${balance}</b>\n\nЭто только виртуальная игра.",
        "oracle_reveal_button": "🔓 Открыть итоги Оракула",
        "oracle_reveal_confirm": "Открыть всем игрокам личность их Санты и итоги ставок? После этого менять ставки нельзя.",
        "oracle_reveal_done": "✅ Итоги Оракула открыты всем игрокам.",
        "oracle_reveal_notice": "🔮 Итоги Оракула открыты! Узнайте, кто был вашим Сантой и сколько принесли ваши ставки.",
        "oracle_reveal_already": "Итоги Оракула уже открыты.",
        "oracle_reveal_closed": "Сначала проведите жеребьёвку.",
        "oracle_reveal_error": "Не удалось открыть итоги. Попробуйте позже.",
        "rps_button": "✊ Камень, ножницы, бумага",
        "rps_title": "✊ <b>Камень, ножницы, бумага</b>\n\n💰 Общий баланс с Оракулом: ${balance}\n\nВызовите любого участника. Оба игрока ставят одинаковую сумму. На ответ даётся час; после принятия начинается новый час на бой. Через 60 секунд после принятия игроки смогут выбрать ход. Зрители могут поставить на любого игрока или на ничью до завершения боя. Верная ставка зрителя получает 2×, неверная проигрывает. При ничьей ставки игроков возвращаются; при таймауте возвращаются все ставки. Деньги виртуальные.",
        "rps_new": "➕ Вызвать игрока", "rps_pick": "Выберите соперника. Он получит приглашение с вашей ставкой.",
        "rps_challenge_prompt": "✊ Вызов для {name}\n\nВаш баланс: ${balance}. Отправьте ставку от $0.01 до доступного баланса. Соперник должен подтвердить такую же ставку.",
        "rps_bet_prompt": "🎟 Ставка на {name}\n\nСтавки принимаются до завершения боя или его отмены по таймеру. Уже поставлено: ${current}. Можно поставить до ${maximum}. Отправьте сумму; 0 отменяет ставку до завершения боя.",
        "rps_bet_closed": "⏱ Бой завершился или истёк. Новая ставка не принята, деньги не списаны.",
        "rps_amount_invalid": "Введите сумму с точностью до цента. В вызове минимум $0.01; ставку зрителя можно отменить числом 0.",
        "rps_funds": "В общем кошельке недостаточно средств для этой ставки.",
        "rps_busy": "Один из игроков уже участвует в незавершённой дуэли.",
        "rps_limit": "Можно отправить не больше трёх открытых вызовов. Дождитесь ответа или отмените старый.",
        "rps_error": "Не удалось выполнить действие. Попробуйте позже.",
        "rps_invalid": "Этот вызов или ставка недоступны.",
        "rps_closed": "Дуэль уже закрыта или стадия изменилась.",
        "rps_expired": "Срок дуэли истёк; удержанные ставки возвращены.",
        "rps_forbidden": "Это действие доступно другому участнику дуэли.",
        "rps_wait": "Ходы станут доступны через 60 секунд после принятия вызова. Ставки зрителей останутся открытыми до результата.",
        "rps_already": "Вы уже выбрали ход. Ждём второго игрока.",
        "rps_created": "✅ Вызов отправлен. Ставка спишется после принятия соперником.",
        "rps_invite": "✊ <b>Вызов на дуэль #{id}</b>\n\n{challenger} предлагает сыграть в камень, ножницы, бумагу. Ставка каждого: ${stake}. Срок ответа — 1 час. После принятия на бой будет ещё 1 час.",
        "rps_accept": "✅ Принять", "rps_decline": "✖️ Отклонить", "rps_cancel": "✖️ Отменить вызов",
        "rps_accepted": "✅ Вызов принят. Ставки игроков списаны. Через 60 секунд выбирайте ход; ставки зрителей открыты до результата.",
        "rps_betting_notice": "🎟 <b>Дуэль #{id}: ставки открыты до результата</b>\n\n{challenger} против {opponent}. Ставка каждого: ${stake}. Зрители могут поставить на победителя или ничью из общего кошелька; верный исход приносит 2×. Ходы игроков начнутся через 60 секунд; ставки принимаются до окончания боя.",
        "rps_bet_button": "🎟 Поставить на {name}",
        "rps_bet_button_draw": "🎟 Поставить на ничью · 2×",
        "rps_side_draw": "ничью",
        "rps_bet_saved": "✅ Ставка зрителя сохранена.", "rps_bet_removed": "✅ Ставка зрителя отменена.",
        "rps_bet_unchanged": "Ставка не изменилась.",
        "rps_bets_heading": "\n\n🎟 <b>Ставки зрителей</b>",
        "rps_bet_row": "\n• {bettor} — ${amount} на {side}",
        "rps_bets_empty": "\n\n🎟 Ставок зрителей не было.",
        "rps_active_notice": "✊ Дуэль #{id}: выберите камень, ножницы или бумагу. Ставки зрителей открыты до результата, ходы увидят только после выбора обоих игроков.",
        "rps_moved": "✅ Ход сохранён. Ждём соперника.",
        "rps_result_notice": "🏁 <b>Дуэль #{id} завершена</b>\n\n{challenger}: {challenger_move}\n{opponent}: {opponent_move}\n\n{result}\nСтавка игроков: ${stake}. Верные ставки зрителей оплачены 2×.",
        "rps_win": "🏆 Победитель: {name}", "rps_tie": "🤝 Ничья — ставки игроков возвращены. Ставки зрителей на ничью выиграли 2×.",
        "rps_tie_legacy": "🤝 Ничья — все ставки возвращены.",
        "rps_expired_notice": "⌛ Дуэль #{id} отменена: прошёл час после принятия. Ставки игроков и зрителей возвращены.",
        "rps_invite_expired_notice": "⌛ Вызов на дуэль #{id} отменён: соперник не ответил за час. Деньги не списывались.",
        "rps_declined_notice": "✖️ Дуэль #{id} отклонена.", "rps_cancelled_notice": "✖️ Дуэль #{id} отменена.",
        "rps_open": "Открыть дуэль", "rps_status_pending": "ожидает ответа", "rps_status_betting": "ставки зрителей",
        "rps_status_active": "выбор хода", "rps_status_resolved": "завершена", "rps_status_expired": "истекла",
        "rps_status_declined": "отклонена", "rps_status_cancelled": "отменена",
        "rps_match_title": "✊ <b>Дуэль #{id}</b>\n\n{challenger} против {opponent}\nСтавка каждого: ${stake}\nСтатус: {status}\nВаш баланс: ${balance}",
        "rps_deadline": "\n⌛ Срок: {deadline} МСК",
        "rps_bet_info": "\nВаша ставка зрителя: ${amount} на {name}.",
        "rps_bet_won": "🎉 Ваша ставка ${stake} выиграла: зачислено ${payout}, чистый выигрыш +${profit}.",
        "rps_bet_lost": "Ваша ставка ${stake} проиграла. Выплата: $0.",
        "rps_bet_refunded": "Ваша ставка ${stake} возвращена: зачислено ${payout}.",
        "rps_history": "\n\nВаши и открытые дуэли:",
    },
    "en": {
        "pending": "🎄 <b>Secret Santa</b>\n\nYou're in! Want to add a gift wish? It's optional. Tap Done when you're ready.\n\n👥 Ready: {ready}/{total}\n📝 Wish: {wish}\n🎭 Nickname: {nickname}",
        "ready": "🎄 <b>Secret Santa</b>\n\n✅ You're ready. Waiting for the draw.\n\n👥 Ready: {ready}/{total}\n📅 Date: {date}\n💰 Budget: {price}\n📝 Wish: {wish}\n🎭 Nickname: {nickname}",
        "drawn": "🎄 <b>Secret Santa</b>\n\n🎲 The draw is complete.\n\n👥 Ready: {ready}/{total}\n📅 Date: {date}\n💰 Budget: {price}\n📝 Wish: {wish}\n🎭 Nickname: {nickname}",
        "missed": "You have no recipient in this draw. The admin can stop the game and run a new draw.",
        "closed": "The draw is complete. New players cannot join for now.",
        "error": "Could not open the game. Please try again later.",
        "not_member": "You have not joined yet. Tap /start.",
        "not_set": "not set",
        "invite": "🔗 Invite link: {link}\n\nShare it. Anyone who taps Start in the bot enters this game.",
        "owner_link": "\n\n🔗 Invite link: {link}",
        "roster": "👥 <b>Players ({total})</b>\n\n{people}",
        "roster_empty": "No players yet.",
        "roster_line": "{status} {name} · Telegram: {telegram} · 💵 ${balance}",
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
        "draw_confirm": "Run the draw for all {count} players in the room? Registration will then close.",
        "draw_few": "At least two players must be in the room for the draw.",
        "draw_done": "✅ Draw complete. Player notifications are being sent.",
        "draw_already": "The draw is already complete.",
        "draw_error": "Could not run the draw.",
        "draw_notice": "🎲 The game has started!\n\n🎁 Your recipient: <b>{name}</b>\nTelegram: {telegram}\n\nOpen My recipient to see their wish and the game buttons. ❄️",
        "draw_notice_status": "\n\n📨 Notifications: {sent}/{total} accepted by Telegram, {pending} queued, {failed} undelivered.",
        "stop_confirm": "⚠️ Stop the game and cancel the draw? Assignments will be removed from the database, but messages already sent in Telegram will remain. You can run a new draw afterward.",
        "stop_done": "⏸ Game stopped. Assignments canceled; players and wishes kept. You can run a new draw.",
        "stop_error": "Could not stop the game. The draw may already be canceled.",
        "stop_notice": "⏸ The admin canceled the draw. Your old assignment is no longer valid. Wait for a new draw.",
        "assignment_wait": "Your result will appear after the draw.",
        "assignment": "🎁 <b>Your recipient: {name}</b>\n\nTelegram: {telegram}\n📅 Date: {date}\n💰 Budget: {price}\n📝 Wish: {wish}\n\n🤫 Keep your identity secret. You can reply once to each message with a snowflake ❄️.",
        "wish_notice": "📝 <b>{name}</b> updated their gift wish. Open My recipient to read the current version.",
        "wish_notice_open": "🎁 My recipient",
        "reaction_reply_button": "❄️ Reply",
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
        "broadcast_button": "📣 Message everyone", "broadcast_status_button": "📬 Delivery status",
        "broadcast_refresh_button": "🔄 Refresh",
        "broadcast_prompt": "📣 Send a message for every player (up to 3000 characters). You will see a preview before sending.",
        "broadcast_invalid": "Send nonempty text up to 3000 characters, or tap Cancel.",
        "broadcast_preview": "📣 <b>Broadcast preview</b>\n\n{body}\n\nRecipients: {count}. Send it?",
        "broadcast_confirm_button": "📨 Send to everyone",
        "broadcast_queued": "📨 Broadcast #{id} queued for {count} players.",
        "broadcast_already": "This broadcast was already queued. It will not be sent twice.",
        "broadcast_stale": "This preview expired. Compose the message again.",
        "broadcast_error": "Could not create the broadcast. Try again later.",
        "broadcast_empty": "No broadcasts yet.",
        "broadcast_status": "📬 <b>Broadcast #{id}</b>\n\nRecipients: {total}\nAccepted by Telegram: {sent}\nWaiting: {pending}\nUndelivered: {failed}\nNo longer in the game: {cancelled}",
        "broadcast_header": "📣 <b>Message from the organizer</b>\n\n{body}",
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
        "exclude_impossible": "⚠️ A draw is impossible for all players with these exclusions.",
        "draw_conflict": "These exclusions prevent a complete draw for every player. Change the exclusions or the player list.",
        "remind_before": "⏰ The ready deadline is {deadline} Moscow time. If you're playing, tap Done.",
        "remind_due": "⏰ The ready deadline has passed and you're still not ready. The admin can see your status; registration is still open.",
        "admin_deadline_summary": "⏰ Ready deadline reached. Still waiting for {count}:\n{people}",
        "prev_button": "‹ Previous", "next_button": "Next ›",
        "oracle_button": "🔮 Oracle", "oracle_closed": "🔮 <b>Oracle</b>\n\nBetting opens after the draw.",
        "oracle_not_assigned": "🔮 <b>Oracle</b>\n\nYou have no recipient in this draw.",
        "oracle_title": "🔮 <b>Oracle</b>\n\nGuess who your Secret Santa is. Your starting balance is $1000, shared with duels. Only you can see your bets.\n\n💵 Oracle stakes: ${spent}\n💰 Wallet available: ${free}\n\nA correct bet pays {multiplier}×. You can change bets until the admin reveals the results.",
        "oracle_candidate": "{name} · ${amount}",
        "oracle_bet_prompt": "🔮 <b>Bet on {name}</b>\n\nCurrent: ${current}. Available for this bet: ${maximum}.\nSend an amount from 0 to {maximum} (at most two decimal places). Send 0 to remove the bet.",
        "oracle_invalid": "Enter an amount up to your available balance, with at most two decimal places.",
        "oracle_budget": "Not enough virtual money. Reduce another bet or this amount.",
        "oracle_saved": "✅ Bet saved.", "oracle_removed": "✅ Bet removed.",
        "oracle_error": "Could not save your bet. Please try again.",
        "oracle_locked": "Bets are closed. Open Oracle to see the result.",
        "oracle_revealed_title": "🔮 <b>Oracle results</b>\n\nYour Santa: {santa}\nCorrect bet: ${correct} × {multiplier} = ${payout}\nShared balance now: <b>${balance}</b>\n\nThis game uses virtual money only.",
        "oracle_reveal_button": "🔓 Reveal Oracle results",
        "oracle_reveal_confirm": "Reveal each player's Santa and bet result? Bets cannot be changed after this.",
        "oracle_reveal_done": "✅ Oracle results revealed to all players.",
        "oracle_reveal_notice": "🔮 Oracle results are open! Find out who your Santa was and how your bets performed.",
        "oracle_reveal_already": "Oracle results are already open.",
        "oracle_reveal_closed": "Run the draw first.",
        "oracle_reveal_error": "Could not reveal results. Please try again.",
        "rps_button": "✊ Rock, paper, scissors",
        "rps_title": "✊ <b>Rock, paper, scissors</b>\n\n💰 Balance shared with Oracle: ${balance}\n\nChallenge any player. Both players stake the same amount. The opponent has one hour to reply; acceptance starts a new one-hour duel timer. Players can choose moves 60 seconds after acceptance. Spectators can bet on either player or a draw until the duel ends. Correct spectator bets pay 2×; losing bets pay nothing. A draw refunds player stakes; a timeout refunds all stakes. All money is virtual.",
        "rps_new": "➕ Challenge a player", "rps_pick": "Choose an opponent. They will receive your challenge and stake.",
        "rps_challenge_prompt": "✊ Challenge {name}\n\nYour balance: ${balance}. Send a stake from $0.01 up to your available balance. Your opponent must match it.",
        "rps_bet_prompt": "🎟 Bet on {name}\n\nBets stay open until the duel finishes or times out. Current bet: ${current}. Maximum: ${maximum}. Send an amount; 0 cancels your bet before the duel ends.",
        "rps_bet_closed": "⏱ The duel finished or timed out. Your new bet was not accepted and no money was taken.",
        "rps_amount_invalid": "Enter an amount to the cent. Challenges start at $0.01; send 0 to cancel a spectator bet.",
        "rps_funds": "Your shared wallet does not have enough for this stake.",
        "rps_busy": "One player is already in an unfinished duel.",
        "rps_limit": "You can have at most three open challenges. Wait for a reply or cancel one.",
        "rps_error": "Could not complete the action. Please try again.",
        "rps_invalid": "This challenge or bet is unavailable.",
        "rps_closed": "The duel is closed or its stage has changed.",
        "rps_expired": "The duel expired; held stakes were refunded.",
        "rps_forbidden": "This action belongs to another duel player.",
        "rps_wait": "Moves become available 60 seconds after acceptance. Spectator bets stay open until the result.",
        "rps_already": "Your move is saved. Waiting for the other player.",
        "rps_created": "✅ Challenge sent. Your stake is taken when your opponent accepts.",
        "rps_invite": "✊ <b>Duel challenge #{id}</b>\n\n{challenger} invites you to play rock, paper, scissors. Each player stakes ${stake}. Reply within one hour. Acceptance starts a new one-hour duel timer.",
        "rps_accept": "✅ Accept", "rps_decline": "✖️ Decline", "rps_cancel": "✖️ Cancel challenge",
        "rps_accepted": "✅ Challenge accepted. Both player stakes are held. Choose your move after 60 seconds; spectator bets stay open until the result.",
        "rps_betting_notice": "🎟 <b>Duel #{id}: bets open until the result</b>\n\n{challenger} versus {opponent}. Each stakes ${stake}. Spectators can bet on either winner or a draw from their shared wallet; a correct outcome pays 2×. Moves start after 60 seconds; bets stay open until the duel ends.",
        "rps_bet_button": "🎟 Bet on {name}",
        "rps_bet_button_draw": "🎟 Bet on a draw · 2×",
        "rps_side_draw": "a draw",
        "rps_bet_saved": "✅ Spectator bet saved.", "rps_bet_removed": "✅ Spectator bet removed.",
        "rps_bet_unchanged": "Your bet did not change.",
        "rps_bets_heading": "\n\n🎟 <b>Spectator bets</b>",
        "rps_bet_row": "\n• {bettor} — ${amount} on {side}",
        "rps_bets_empty": "\n\n🎟 No spectator bets were placed.",
        "rps_active_notice": "✊ Duel #{id}: choose rock, paper or scissors. Spectator bets stay open until the result; moves stay hidden until both players choose.",
        "rps_moved": "✅ Move saved. Waiting for your opponent.",
        "rps_result_notice": "🏁 <b>Duel #{id} finished</b>\n\n{challenger}: {challenger_move}\n{opponent}: {opponent_move}\n\n{result}\nPlayer stake: ${stake}. Correct spectator bets paid 2×.",
        "rps_win": "🏆 Winner: {name}", "rps_tie": "🤝 Draw — player stakes refunded. Spectator draw bets won 2×.",
        "rps_tie_legacy": "🤝 Draw — all stakes refunded.",
        "rps_expired_notice": "⌛ Duel #{id} was cancelled one hour after acceptance. Player and spectator stakes were refunded.",
        "rps_invite_expired_notice": "⌛ Duel challenge #{id} was cancelled: no reply within one hour. No money was taken.",
        "rps_declined_notice": "✖️ Duel #{id} was declined.", "rps_cancelled_notice": "✖️ Duel #{id} was cancelled.",
        "rps_open": "Open duel", "rps_status_pending": "waiting for reply", "rps_status_betting": "spectator bets",
        "rps_status_active": "choose moves", "rps_status_resolved": "finished", "rps_status_expired": "expired",
        "rps_status_declined": "declined", "rps_status_cancelled": "cancelled",
        "rps_match_title": "✊ <b>Duel #{id}</b>\n\n{challenger} versus {opponent}\nEach stakes: ${stake}\nStatus: {status}\nYour balance: ${balance}",
        "rps_deadline": "\n⌛ Deadline: {deadline} MSK",
        "rps_bet_info": "\nYour spectator bet: ${amount} on {name}.",
        "rps_bet_won": "🎉 Your ${stake} bet won: ${payout} credited, net profit +${profit}.",
        "rps_bet_lost": "Your ${stake} bet lost. Payout: $0.",
        "rps_bet_refunded": "Your ${stake} bet was refunded: ${payout} credited.",
        "rps_history": "\n\nYour and open duels:",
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
    has_assignment = bool(game[4] and db.get_assignment(game_id(), update.effective_user.id))
    if has_assignment:
        rows = [[t(context, "kb_wish"), t(context, "kb_roster")],
                [t(context, "kb_result"), t(context, "oracle_button")],
                [t(context, "kb_santa")], [t(context, "rps_button")]]
    elif game[6] or game[4]:
        rows = [[t(context, "kb_wish"), t(context, "kb_roster")]]
    else:
        rows = [[t(context, "kb_wish"), t(context, "kb_ready")],
                [t(context, "kb_roster")]]
    admin = is_admin(update.effective_user.id)
    if admin:
        rows.append([t(context, "stop_button" if game[4] else "draw_button"),
                     t(context, "manage_button")])
        rows.append([t(context, "broadcast_button")])
    if not has_assignment:
        rows.append([t(context, "oracle_button"), t(context, "rps_button")])
    signature = (lang(context), bool(game[4]), bool(game[6]), has_assignment, admin)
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
    has_assignment = bool(assigned and db.get_assignment(game_id(), update.effective_user.id))
    key = "drawn" if has_assignment else "ready" if ready else "pending"
    text = t(context, key, **params)
    if assigned and not has_assignment:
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
    rows.append([button(context, "oracle_button", "oracle"), button(context, "rps_button", "rps")])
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
            [button(context, "broadcast_button", "broadcast"),
             button(context, "broadcast_status_button", "broadcast_status")],
            [button(context, "back_button", "card")]]
    if group[5]:
        oracle_state = db.get_oracle_state(game_id(), update.effective_user.id)
        if oracle_state:
            counts = db.draw_notification_counts(game_id(), oracle_state["draw_generation"])
            if counts:
                text += t(context, "draw_notice_status", sent=counts.get("sent", 0),
                          total=sum(counts.values()),
                          pending=counts.get("pending", 0) + counts.get("sending", 0),
                          failed=counts.get("failed", 0))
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
    context.user_data.pop("broadcast_draft", None)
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
    context.user_data.pop("broadcast_draft", None)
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
    balances = db.get_room_wallet_balances(game_id())
    if balances is None:
        await render(update, t(context, "error"))
        return
    lines = []
    for i, person in enumerate(people[:40], 1):
        display, real = person_identity(person)
        line = f"{i}. " + t(context, "roster_line", status="✅" if person[4] else "⏳",
                             name=display, telegram=real, balance=money(balances[person[0]]))
        if sum(len(existing) + 1 for existing in lines) + len(line) > 3500:
            break
        lines.append(line)
    if len(people) > len(lines):
        lines.append(f"… +{len(people) - len(lines)}")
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
    reaction_buttons = [InlineKeyboardButton(t(context, "reaction_reply_button"),
                                             callback_data=f"ui:react_latest:{recipient_id}:{key}")
                        for key in REACTIONS]
    await render(update, text, [reaction_buttons, [button(context, "back_button", "card")]])


def oracle_players(user_id):
    assigned = {person[0] for person in db.get_participants(game_id()) if person[3] is not None}
    return [person for person in db.get_room_participants(game_id())
            if person[0] in assigned and person[0] != user_id]


async def oracle_panel(update, context, note=None, page=0):
    user_id = update.effective_user.id
    state = db.get_oracle_state(game_id(), user_id)
    if not state or not state["is_assigned"] or not state["participant_assigned"]:
        key = "oracle_not_assigned" if state and state["is_assigned"] else "oracle_closed"
        await render(update, t(context, key), [[button(context, "back_button", "card")]])
        return
    bets = db.get_oracle_bets(game_id(), state["draw_generation"], user_id)
    balance = db.get_wallet_balance(game_id(), user_id)
    if bets is None or balance is None:
        await card(update, context, t(context, "oracle_error"))
        return
    people = oracle_players(user_id)
    if state["oracle_revealed"]:
        santa = next((person for person in people if person[0] == state["actual_santa_id"]), None)
        if santa is None:
            await card(update, context, t(context, "oracle_error"))
            return
        display, real = person_identity(santa)
        correct = bets.get(santa[0], Decimal("0"))
        payout = correct * len(people)
        text = t(context, "oracle_revealed_title", santa=f"{display} · Telegram: {real}",
                 correct=money(correct), multiplier=len(people), payout=money(payout), balance=money(balance))
        if note:
            text = html.escape(note) + "\n\n" + text
        await render(update, text, [[button(context, "back_button", "card")]])
        return
    spent = sum(bets.values(), Decimal("0"))
    text = t(context, "oracle_title", spent=money(spent), free=money(balance), multiplier=len(people))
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
    if not state or not state["is_assigned"] or not state["participant_assigned"]:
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
    balance = db.get_wallet_balance(game_id(), user_id)
    if person is None or bets is None or balance is None:
        await oracle_panel(update, context, t(context, "oracle_error"))
        return
    current = bets.get(candidate_id, Decimal("0"))
    maximum = balance + current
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
        await notify_all(context, "oracle_reveal_notice")
    else:
        await card(update, context, t(context, "oracle_reveal_" + status
                                      if status in ("already", "closed", "error") else "admin_only"))


RPS_LABELS = {"rock": "🪨", "paper": "📄", "scissors": "✂️"}


def rps_amount(value):
    return money(Decimal(value) / 100)


def rps_person(user_id):
    person = next((p for p in db.get_room_participants(game_id()) if p[0] == user_id), None)
    if not person:
        return html.escape(str(user_id))
    display, real = person_identity(person)
    return f"{display} · {real}"


def rps_button_name(user_id):
    person = next((p for p in db.get_room_participants(game_id()) if p[0] == user_id), None)
    return player_button_name(person) if person else str(user_id)


def rps_side_name(copy, side_id):
    return copy["rps_side_draw"] if side_id == DRAW_SIDE_ID else rps_person(side_id)


def rps_bet_result(copy, match, bet):
    """Describe the recorded payout, not an assumed payout from the winner."""
    if not bet or match["status"] not in ("resolved", "expired"):
        return ""
    stake = bet["amount_cents"]
    payout = bet["payout_cents"]
    if payout > stake:
        return copy["rps_bet_won"].format(stake=rps_amount(stake), payout=rps_amount(payout),
                                           profit=rps_amount(payout - stake))
    if payout == stake:
        return copy["rps_bet_refunded"].format(stake=rps_amount(stake), payout=rps_amount(payout))
    return copy["rps_bet_lost"].format(stake=rps_amount(stake))


def rps_bets_summary(copy, match):
    """Reveal the final spectator stakes only after the duel closes."""
    if match["status"] not in ("resolved", "expired"):
        return ""
    bets = rps.get_bets(match["id"])
    if not bets:
        return copy["rps_bets_empty"]
    text = copy["rps_bets_heading"]
    for bet in bets:
        text += copy["rps_bet_row"].format(bettor=rps_person(bet["bettor_id"]),
                                            amount=rps_amount(bet["amount_cents"]),
                                            side=rps_side_name(copy, bet["side_id"]))
    return text


async def rps_panel(update, context, note=None):
    user_id = update.effective_user.id
    balance = db.get_wallet_balance(game_id(), user_id)
    if balance is None:
        await card(update, context, t(context, "rps_error"))
        return
    text = t(context, "rps_title", balance=money(balance))
    if note:
        text = html.escape(note) + "\n\n" + text
    matches = rps.get_matches(game_id(), user_id)
    rows = [[button(context, "rps_new", "rps_new")]]
    if matches:
        text += t(context, "rps_history")
        for match in matches[:12]:
            opponent = match["opponent_id"] if match["challenger_id"] == user_id else match["challenger_id"]
            name = rps_button_name(opponent)
            status = t(context, "rps_status_" + match["status"])
            rows.append([InlineKeyboardButton(f"#{match['id']} {name[:25]} · {status}"[:62],
                                              callback_data=f"ui:rps_match:{match['id']}")])
    rows.append([button(context, "back_button", "card")])
    await render(update, text, rows)


async def rps_pick_player(update, context, page=0):
    people = [person for person in db.get_room_participants(game_id())
              if person[0] != update.effective_user.id]
    balances = db.get_room_wallet_balances(game_id())
    if balances is None:
        await rps_panel(update, context, t(context, "rps_error"))
        return
    page = max(0, min(page, max(0, (len(people) - 1) // 8)))
    rows = [[InlineKeyboardButton(f"{player_button_name(person)[:38]} · ${money(balances[person[0]])}"[:60],
                                callback_data=f"ui:rps_challenge:{person[0]}")]
            for person in people[page * 8:(page + 1) * 8]]
    nav = []
    if page:
        nav.append(InlineKeyboardButton(t(context, "prev_button"), callback_data=f"ui:rps_new:{page - 1}"))
    if (page + 1) * 8 < len(people):
        nav.append(InlineKeyboardButton(t(context, "next_button"), callback_data=f"ui:rps_new:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([button(context, "back_button", "rps")])
    await render(update, t(context, "rps_pick"), rows)


async def rps_challenge_prompt(update, context, opponent_id):
    person = next((p for p in db.get_room_participants(game_id()) if p[0] == opponent_id), None)
    balance = db.get_wallet_balance(game_id(), update.effective_user.id)
    if person is None or opponent_id == update.effective_user.id or balance is None:
        await rps_panel(update, context, t(context, "rps_invalid"))
        return
    context.user_data["pending"] = f"rps_challenge:{opponent_id}"
    await render(update, t(context, "rps_challenge_prompt", name=rps_person(opponent_id), balance=money(balance)),
                 [[button(context, "cancel_button", "rps")]])


async def rps_challenge_input(update, context, opponent_id, value):
    amount = parse_stake(value)
    if amount is None or amount <= 0:
        await update.effective_message.reply_text(t(context, "rps_amount_invalid"))
        return
    status, match_id = rps.create(game_id(), update.effective_user.id, opponent_id, cents(amount))
    if status != "created":
        await update.effective_message.reply_text(t(context, "rps_" + status
                                                   if status in ("funds", "busy", "limit", "invalid") else "rps_error"))
        return
    context.user_data.pop("pending", None)
    markup = InlineKeyboardMarkup([[
        InlineKeyboardButton(t(context, "rps_accept"), callback_data=f"ui:rps_accept:{match_id}"),
        InlineKeyboardButton(t(context, "rps_decline"), callback_data=f"ui:rps_decline:{match_id}"),
    ]])
    try:
        await context.bot.send_message(opponent_id,
            t(context, "rps_invite", id=match_id, challenger=rps_person(update.effective_user.id),
              stake=money(amount)), parse_mode=ParseMode.HTML, reply_markup=markup)
    except Exception as exc:
        logger.warning("Could not notify duel opponent %s: %s", opponent_id, exc)
    await rps_panel(update, context, t(context, "rps_created"))


async def rps_match_panel(update, context, match_id, note=None):
    match = rps.get_match(game_id(), match_id)
    balance = db.get_wallet_balance(game_id(), update.effective_user.id)
    if match is None or balance is None:
        await rps_panel(update, context, t(context, "rps_invalid"))
        return
    user_id = update.effective_user.id
    text = t(context, "rps_match_title", id=match_id, challenger=rps_person(match["challenger_id"]),
             opponent=rps_person(match["opponent_id"]), stake=rps_amount(match["stake_cents"]),
             status=t(context, "rps_status_" + match["status"]), balance=money(balance))
    if match["status"] in ("pending", "betting", "active"):
        text += t(context, "rps_deadline", deadline=match["expires_at"].astimezone(MSK).strftime("%d.%m %H:%M"))
    bet = rps.get_bet(match_id, user_id)
    if bet:
        text += t(context, "rps_bet_info", amount=rps_amount(bet["amount_cents"]),
                  name=rps_side_name(COPY[lang(context)], bet["side_id"]))
        personal_result = rps_bet_result(COPY[lang(context)], match, bet)
        if personal_result:
            text += "\n\n" + personal_result
    text += rps_bets_summary(COPY[lang(context)], match)
    if match["status"] == "resolved":
        victor = match["winner_id"]
        result_text = (t(context, "rps_win", name=rps_person(victor)) if victor else
                       t(context, "rps_tie" if match["draw_bets_enabled"] else "rps_tie_legacy"))
        text += "\n\n" + t(context, "rps_result_notice", id=match_id,
                            challenger=rps_person(match["challenger_id"]),
                            opponent=rps_person(match["opponent_id"]),
                            challenger_move=RPS_LABELS[match["challenger_move"]],
                            opponent_move=RPS_LABELS[match["opponent_move"]],
                            result=result_text, stake=rps_amount(match["stake_cents"]))
    if note:
        text = html.escape(note) + "\n\n" + text
    rows = []
    if match["status"] == "pending":
        if user_id == match["opponent_id"]:
            rows.append([button(context, "rps_accept", f"rps_accept:{match_id}"),
                         button(context, "rps_decline", f"rps_decline:{match_id}")])
        elif user_id == match["challenger_id"]:
            rows.append([button(context, "rps_cancel", f"rps_cancel:{match_id}")])
    elif match["status"] in ("betting", "active") and user_id not in (match["challenger_id"], match["opponent_id"]):
        for side in (match["challenger_id"], match["opponent_id"]):
            rows.append([InlineKeyboardButton(t(context, "rps_bet_button", name=rps_button_name(side))[:55],
                                              callback_data=f"ui:rps_bet:{match_id}:{side}")])
        if match["draw_bets_enabled"]:
            rows.append([button(context, "rps_bet_button_draw", f"rps_bet:{match_id}:{DRAW_SIDE_ID}")])
    elif match["status"] == "active" and user_id in (match["challenger_id"], match["opponent_id"]):
        own_move = match["challenger_move"] if user_id == match["challenger_id"] else match["opponent_move"]
        if not own_move:
            rows.append([InlineKeyboardButton(RPS_LABELS[move], callback_data=f"ui:rps_move:{match_id}:{move}")
                         for move in MOVES])
        else:
            text += "\n\n" + t(context, "rps_already")
    rows.append([button(context, "back_button", "rps")])
    await render(update, text, rows)


async def rps_bet_prompt(update, context, match_id, side_id):
    match = rps.get_match(game_id(), match_id)
    user_id = update.effective_user.id
    if not match or match["status"] not in ("betting", "active") or datetime.now(timezone.utc) >= match["expires_at"] \
            or user_id in (match["challenger_id"], match["opponent_id"]) \
            or side_id not in ((match["challenger_id"], match["opponent_id"], DRAW_SIDE_ID)
                               if match["draw_bets_enabled"] else (match["challenger_id"], match["opponent_id"])):
        await rps_match_panel(update, context, match_id, t(context, "rps_closed"))
        return
    balance = db.get_wallet_balance(game_id(), user_id)
    bet = rps.get_bet(match_id, user_id)
    if balance is None:
        await rps_panel(update, context, t(context, "rps_error"))
        return
    current = Decimal(bet["amount_cents"]) / 100 if bet else Decimal("0")
    context.user_data["pending"] = f"rps_bet:{match_id}:{side_id}"
    await render(update, t(context, "rps_bet_prompt", name=rps_side_name(COPY[lang(context)], side_id), current=money(current),
                           maximum=money(balance + current)),
                 [[button(context, "cancel_button", f"rps_match:{match_id}")]])


async def rps_bet_input(update, context, match_id, side_id, value):
    amount = parse_stake(value)
    if amount is None:
        await update.effective_message.reply_text(t(context, "rps_amount_invalid"))
        return
    status = rps.bet(game_id(), match_id, update.effective_user.id, side_id, cents(amount))
    if status in ("saved", "removed"):
        context.user_data.pop("pending", None)
        await rps_match_panel(update, context, match_id, t(context, "rps_bet_" + status))
    elif status == "already":
        context.user_data.pop("pending", None)
        await rps_match_panel(update, context, match_id, t(context, "rps_bet_unchanged"))
    elif status == "closed":
        context.user_data.pop("pending", None)
        await rps_match_panel(update, context, match_id, t(context, "rps_bet_closed"))
    else:
        await update.effective_message.reply_text(t(context, "rps_" + status
                                                   if status in ("funds", "invalid") else "rps_error"))


async def rps_notify(application, match_id, key, all_players=False):
    match = rps.get_match(game_id(), match_id)
    if not match:
        return
    people = db.get_room_participants(game_id())
    targets = people if all_players else [p for p in people if p[0] in (match["challenger_id"], match["opponent_id"])]
    for person in targets:
        user_lang = application.user_data.get(person[0], {}).get("lang", "ru")
        copy = COPY[user_lang if user_lang in COPY else "ru"]
        if key == "rps_betting_notice":
            body = copy[key].format(id=match_id, challenger=rps_person(match["challenger_id"]),
                                    opponent=rps_person(match["opponent_id"]),
                                    stake=rps_amount(match["stake_cents"]))
        elif key == "rps_result_notice":
            result_text = (copy["rps_win"].format(name=rps_person(match["winner_id"]))
                           if match["winner_id"] else copy["rps_tie" if match["draw_bets_enabled"] else "rps_tie_legacy"])
            body = copy[key].format(id=match_id, challenger=rps_person(match["challenger_id"]),
                                    opponent=rps_person(match["opponent_id"]),
                                    challenger_move=RPS_LABELS[match["challenger_move"]],
                                    opponent_move=RPS_LABELS[match["opponent_move"]],
                                    result=result_text, stake=rps_amount(match["stake_cents"]))
        else:
            body = copy[key].format(id=match_id)
        if key in ("rps_result_notice", "rps_expired_notice"):
            body += rps_bets_summary(copy, match)
            personal_result = rps_bet_result(copy, match, rps.get_bet(match_id, person[0]))
            if personal_result:
                body += "\n\n" + personal_result
        markup = InlineKeyboardMarkup([[InlineKeyboardButton(copy["rps_open"], callback_data=f"ui:rps_match:{match_id}")]])
        try:
            await application.bot.send_message(person[0], body, parse_mode=ParseMode.HTML, reply_markup=markup)
        except Exception as exc:
            logger.warning("Could not notify duel player %s: %s", person[0], exc)


async def rps_loop(application):
    while True:
        try:
            for match_id, status, _, _ in rps.advance_due(game_id()):
                if status == "active":
                    await rps_notify(application, match_id, "rps_active_notice")
                elif status == "invite_expired":
                    await rps_notify(application, match_id, "rps_invite_expired_notice")
                else:
                    await rps_notify(application, match_id, "rps_expired_notice", all_players=True)
        except Exception:
            logger.exception("Duel timer loop failed")
        await asyncio.sleep(10)


async def rps_callback(update, context, action, parts):
    try:
        if action == "rps":
            await rps_panel(update, context)
        elif action == "rps_new":
            await rps_pick_player(update, context, int(parts[2]) if len(parts) > 2 else 0)
        elif action == "rps_challenge":
            await rps_challenge_prompt(update, context, int(parts[2]))
        elif action == "rps_match":
            await rps_match_panel(update, context, int(parts[2]))
        elif action == "rps_bet":
            await rps_bet_prompt(update, context, int(parts[2]), int(parts[3]))
        elif action in ("rps_accept", "rps_decline", "rps_cancel"):
            match_id = int(parts[2])
            if action == "rps_cancel":
                status = rps.cancel(game_id(), match_id, update.effective_user.id)
            else:
                status = rps.answer(game_id(), match_id, update.effective_user.id, action == "rps_accept")
            if status == "accepted":
                await rps_match_panel(update, context, match_id, t(context, "rps_accepted"))
                await rps_notify(context.application, match_id, "rps_betting_notice", all_players=True)
            elif status in ("declined", "cancelled"):
                await rps_match_panel(update, context, match_id)
                await rps_notify(context.application, match_id, "rps_" + status + "_notice")
            elif status == "invite_expired":
                await rps_match_panel(update, context, match_id, t(context, "rps_expired"))
                await rps_notify(context.application, match_id, "rps_invite_expired_notice")
            else:
                await rps_match_panel(update, context, match_id,
                                      t(context, "rps_" + status if status in ("funds", "busy", "closed", "expired", "forbidden") else "rps_error"))
        elif action == "rps_move":
            match_id = int(parts[2])
            status, _ = rps.move(game_id(), match_id, update.effective_user.id, parts[3])
            await rps_match_panel(update, context, match_id,
                                  t(context, "rps_" + status if status in ("moved", "wait", "already", "closed", "forbidden", "expired") else "rps_error")
                                  if status != "resolved" else None)
            if status == "resolved":
                await rps_notify(context.application, match_id, "rps_result_notice", all_players=True)
            elif status == "expired":
                await rps_notify(context.application, match_id, "rps_expired_notice", all_players=True)
        else:
            await rps_panel(update, context)
    except (ValueError, IndexError):
        await rps_panel(update, context, t(context, "rps_invalid"))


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


async def notify_all(context, key):
    people = db.get_room_participants(game_id())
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


async def broadcast_prompt(update, context):
    if not is_admin(update.effective_user.id):
        await card(update, context, t(context, "admin_only"))
        return
    context.user_data.pop("broadcast_draft", None)
    context.user_data["pending"] = "broadcast"
    await render(update, t(context, "broadcast_prompt"),
                 [[button(context, "cancel_button", "broadcast_cancel")]])


async def broadcast_preview(update, context, value):
    if not is_admin(update.effective_user.id):
        context.user_data.pop("pending", None)
        await card(update, context, t(context, "admin_only"))
        return
    body = value.strip()
    if not body or len(body) > MAX_BROADCAST_LENGTH:
        await update.effective_message.reply_text(t(context, "broadcast_invalid"))
        return
    count = len(db.get_room_participants(game_id()))
    if not count:
        await card(update, context, t(context, "broadcast_error"))
        return
    token = secrets.token_hex(12)
    context.user_data.pop("pending", None)
    context.user_data["broadcast_draft"] = {"token": token, "body": body}
    await render(update, t(context, "broadcast_preview", body=html.escape(body), count=count),
                 [[InlineKeyboardButton(t(context, "broadcast_confirm_button"),
                                        callback_data=f"ui:broadcast_confirm:{token}")],
                  [button(context, "cancel_button", "broadcast_cancel")]])


async def broadcast_confirm(update, context, token):
    if not is_admin(update.effective_user.id):
        await card(update, context, t(context, "admin_only"))
        return
    draft = context.user_data.get("broadcast_draft")
    if not draft or draft["token"] != token:
        await render(update, t(context, "broadcast_stale"),
                     [[button(context, "broadcast_button", "broadcast")]])
        return
    status, broadcast_id, count = broadcasts.create(game_id(), update.effective_user.id,
                                                     token, draft["body"])
    if status in ("created", "already"):
        context.user_data.pop("broadcast_draft", None)
        await render(update, t(context, "broadcast_queued" if status == "created" else "broadcast_already",
                                id=broadcast_id, count=count),
                     [[button(context, "broadcast_status_button", "broadcast_status")],
                      [button(context, "back_button", "manage")]])
    else:
        await render(update, t(context, "broadcast_error"),
                     [[button(context, "back_button", "manage")]])


async def broadcast_status(update, context):
    if not is_admin(update.effective_user.id):
        await card(update, context, t(context, "admin_only"))
        return
    latest = broadcasts.latest_status(game_id(), update.effective_user.id)
    text = t(context, "broadcast_status", **latest) if latest else t(context, "broadcast_empty")
    try:
        await render(update, text,
                     [[button(context, "broadcast_refresh_button", "broadcast_status")],
                      [button(context, "broadcast_button", "broadcast")],
                      [button(context, "back_button", "manage")]])
    except BadRequest as exc:
        if "Message is not modified" not in str(exc):
            raise


async def deliver_broadcasts(application, limit=30):
    accepted = 0
    for _ in range(limit):
        delivery = broadcasts.claim(game_id())
        if not delivery:
            break
        recipient_id = delivery["recipient_id"]
        if not broadcasts.recipient_active(game_id(), recipient_id):
            broadcasts.finish(delivery, cancelled=True)
            continue
        user_lang = application.user_data.get(recipient_id, {}).get("lang", "ru")
        copy = COPY[user_lang if user_lang in COPY else "ru"]
        message = copy["broadcast_header"].format(body=html.escape(delivery["body"]))
        try:
            sent = await application.bot.send_message(recipient_id, message, parse_mode=ParseMode.HTML)
            broadcasts.finish(delivery, message_id=sent.message_id)
            accepted += 1
        except (Forbidden, BadRequest) as exc:
            broadcasts.finish(delivery, error=exc, permanent=True)
            logger.warning("Broadcast %s permanently failed for player %s: %s",
                           delivery["broadcast_id"], recipient_id, exc)
        except Exception as exc:
            broadcasts.finish(delivery, error=exc)
            logger.warning("Broadcast %s will be retried for player %s: %s",
                           delivery["broadcast_id"], recipient_id, exc)
    if accepted:
        logger.info("Broadcast messages accepted by Telegram: %s", accepted)


async def broadcast_loop(application):
    while True:
        try:
            await deliver_broadcasts(application)
        except Exception:
            logger.exception("Broadcast delivery failed")
        await asyncio.sleep(10)


async def deliver_draw_notifications(application, limit=50):
    """Send persisted draw notices and retry transient Telegram errors."""
    delivered = 0
    for _ in range(limit):
        notice = db.claim_draw_notification(game_id())
        if not notice:
            break
        user_id = notice["user_id"]
        user_lang = application.user_data.get(user_id, {}).get("lang", "ru")
        copy = COPY[user_lang if user_lang in COPY else "ru"]
        assignment = db.get_assignment(game_id(), user_id)
        if not assignment or not db.is_group_assigned(game_id()):
            db.finish_draw_notification(notice, error="assignment is no longer active", permanent=True)
            continue
        recipient = next((p for p in db.get_room_participants(game_id()) if p[0] == assignment[0]), None)
        display, real = person_identity(recipient) if recipient else (
            html.escape(assignment[2] or str(assignment[0])),
            html.escape("@" + assignment[1] if assignment[1] else str(assignment[0])))
        text = copy["draw_notice"].format(name=display, telegram=real)
        action, label = "result", copy["result_button"]
        markup = InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=f"ui:{action}")]])
        try:
            sent = await application.bot.send_message(user_id, text,
                                                      parse_mode=ParseMode.HTML, reply_markup=markup)
            db.finish_draw_notification(notice, message_id=sent.message_id)
            delivered += 1
        except (Forbidden, BadRequest) as exc:
            db.finish_draw_notification(notice, error=exc, permanent=True)
            logger.warning("Draw notice permanently failed for player %s: %s", user_id, exc)
        except Exception as exc:
            db.finish_draw_notification(notice, error=exc)
            logger.warning("Draw notice will be retried for player %s: %s", user_id, exc)
    if delivered:
        logger.info("Draw notices accepted by Telegram: %s", delivered)


async def draw_notification_loop(application):
    while True:
        try:
            await deliver_draw_notifications(application)
        except Exception:
            logger.exception("Draw notification delivery failed")
        await asyncio.sleep(10)


async def deliver_wish_change_notices(application, limit=30):
    """Retry Santa alerts and discard notices from obsolete draws or assignments."""
    delivered = 0
    for _ in range(limit):
        notice = db.claim_wish_change_notice(game_id())
        if not notice:
            break
        if not db.wish_change_notice_is_current(notice):
            db.finish_wish_change_notice(notice, cancelled=True)
            continue
        recipient = next((p for p in db.get_room_participants(game_id())
                          if p[0] == notice["recipient_id"]), None)
        name = person_identity(recipient)[0] if recipient else html.escape(str(notice["recipient_id"]))
        user_lang = application.user_data.get(notice["santa_id"], {}).get("lang", "ru")
        copy = COPY[user_lang if user_lang in COPY else "ru"]
        text = copy["wish_notice"].format(name=name)
        markup = InlineKeyboardMarkup([[InlineKeyboardButton(
            copy["wish_notice_open"], callback_data="ui:result")]])
        try:
            sent = await application.bot.send_message(notice["santa_id"], text,
                                                      parse_mode=ParseMode.HTML, reply_markup=markup)
            db.finish_wish_change_notice(notice, message_id=sent.message_id)
            delivered += 1
        except (Forbidden, BadRequest) as exc:
            db.finish_wish_change_notice(notice, error=exc, permanent=True)
            logger.warning("Wish notice permanently failed for Santa %s: %s", notice["santa_id"], exc)
        except Exception as exc:
            db.finish_wish_change_notice(notice, error=exc)
            logger.warning("Wish notice will be retried for Santa %s: %s", notice["santa_id"], exc)
    if delivered:
        logger.info("Wish notices accepted by Telegram: %s", delivered)


async def wish_change_notice_loop(application):
    while True:
        try:
            await deliver_wish_change_notices(application)
        except Exception:
            logger.exception("Wish notice delivery failed")
        await asyncio.sleep(10)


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
    rows = [[InlineKeyboardButton(copy["reaction_reply_button"],
                                  callback_data=f"ui:react:{message['sender_id']}:{message['id']}:{key}")
             for key in REACTIONS]]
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
    if not game or not game[4] or not db.get_assignment(game_id(), update.effective_user.id):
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
    assignment = db.get_assignment(game_id(), update.effective_user.id) if game and game[4] else None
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
    if action == "message" and not (game and game[4] and db.get_assignment(game_id(), update.effective_user.id)):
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
    count = len(db.get_room_participants(game_id()))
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
    await deliver_draw_notifications(context.application)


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
    elif action.startswith("rps"):
        await rps_callback(update, context, action, parts)
    elif action == "broadcast":
        await broadcast_prompt(update, context)
    elif action == "broadcast_confirm":
        await broadcast_confirm(update, context, parts[2] if len(parts) > 2 else "")
    elif action == "broadcast_status":
        await broadcast_status(update, context)
    elif action == "broadcast_cancel":
        context.user_data.pop("pending", None)
        context.user_data.pop("broadcast_draft", None)
        await card(update, context)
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
                if status == "added" and len(db.get_room_participants(game_id())) >= 2 and not db.can_assign_single_game():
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
        context.user_data.pop("broadcast_draft", None)
        await card(update, context)


async def private_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private" or not await open_game(update, context):
        return
    value = update.effective_message.text.strip()
    actions = {t(context, "kb_wish"): "wish", t(context, "kb_ready"): "ready",
               t(context, "kb_roster"): "roster", t(context, "kb_result"): "result",
               t(context, "kb_santa"): "message", t(context, "oracle_button"): "oracle",
               t(context, "rps_button"): "rps",
               t(context, "draw_button"): "draw", t(context, "stop_button"): "stop",
               t(context, "manage_button"): "manage",
               t(context, "broadcast_button"): "broadcast", "🎲 Жеребьёвка": "draw",
               "Создать комнату 🛠️": "card", "Войти в комнату 🚪": "card",
               "Мои комнаты 🎁": "card", "Кто в комнате 👥": "roster",
               "Ссылка на комнату 🔗": "card", "Мой ник 🎭": "nick"}
    action = actions.get(value)
    if action:
        context.user_data.pop("pending", None)
        if action != "broadcast":
            context.user_data.pop("broadcast_draft", None)
        if action in ("wish", "nick", "message", "message_recipient"):
            await prompt(update, context, action)
        elif action == "broadcast":
            await broadcast_prompt(update, context)
        elif action == "ready":
            await mark_ready(update, context)
        elif action == "roster":
            await roster(update, context)
        elif action == "result":
            await result(update, context)
        elif action == "oracle":
            await oracle_panel(update, context)
        elif action == "rps":
            await rps_panel(update, context)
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
    elif pending and pending.startswith("rps_challenge:"):
        try:
            await rps_challenge_input(update, context, int(pending.split(":")[1]), value)
        except (ValueError, IndexError):
            context.user_data.pop("pending", None)
            await rps_panel(update, context, t(context, "rps_invalid"))
    elif pending and pending.startswith("rps_bet:"):
        try:
            _, match_text, side_text = pending.split(":")
            await rps_bet_input(update, context, int(match_text), int(side_text), value)
        except (ValueError, IndexError):
            context.user_data.pop("pending", None)
            await rps_panel(update, context, t(context, "rps_invalid"))
    elif pending == "broadcast":
        await broadcast_preview(update, context, value)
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


async def rps_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await open_game(update, context):
        await rps_panel(update, context)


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
