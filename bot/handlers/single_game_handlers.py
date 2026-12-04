"""One bot-wide Secret Santa game, managed in private chat by one admin."""

import html
import logging
from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from bot.compliments import wish_compliment
from bot.utils import db

logger = logging.getLogger(__name__)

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
        "message_prompt": "💬 Напишите своему Санте (до 2000 символов). Он увидит ваше имя Telegram.",
        "message_recipient_prompt": "🎁 Напишите получателю (до 2000 символов). Ваше имя ему не покажу.",
        "wish_saved": "✅ Пожелание сохранено.",
        "nick_saved": "✅ Ник сохранён.",
        "date_saved": "✅ Дата сохранена.",
        "price_saved": "✅ Бюджет сохранён.",
        "message_sent": "✅ Сообщение Санте отправлено. Он видит, кто вы.",
        "message_recipient_sent": "✅ Сообщение получателю отправлено анонимно.",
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
        "assignment": "🎁 <b>Вы дарите подарок: {name}</b>\n\nTelegram: {telegram}\n📅 Дата: {date}\n💰 Бюджет: {price}\n📝 Пожелание: {wish}\n\n🤫 Не раскрывайте себя получателю.",
        "wish_notice": "📝 Ваш получатель изменил пожелание:\n\n{wish}",
        "message_notice": "💬 <b>Сообщение от получателя</b>\n👤 {person}\n\n{message}",
        "message_recipient_notice": "🎅 <b>Сообщение от вашего Тайного Санты</b>\n\n{message}",
        "help": "🎄 <b>Как играть</b>\n\n1. Откройте ссылку на бота и нажмите Start — вы сразу в игре.\n2. Напишите пожелание, если хотите, затем нажмите «Готово».\n3. Все видят список участников и готовность.\n4. Админ проводит жеребьёвку. После неё можно переписываться через бота: Санта видит получателя, а получатель не видит Санту.",
        "kb_wish": "Пожелание 🎁", "kb_ready": "Готово ✅", "kb_roster": "Участники 👥",
        "kb_result": "Кому дарю 🎅", "kb_santa": "Написать Санте 💬",
        "kb_recipient": "Написать получателю 🎁", "kb_hint": "Кнопки игры — под полем ввода.",
        "nick_button": "🎭 Изменить ник", "date_button": "📅 Дата", "price_button": "💰 Бюджет",
        "draw_button": "🎲 Жеребьёвка", "stop_button": "⏸ Остановить игру",
        "confirm_draw": "Да, провести", "confirm_stop": "Да, остановить",
        "cancel_button": "Отмена", "back_button": "‹ Назад", "result_button": "🎁 Мой результат",
        "reply_santa": "💬 Ответить Санте", "reply_recipient": "🎁 Ответить получателю",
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
        "message_prompt": "💬 Message your Santa (up to 2000 characters). They will see your Telegram identity.",
        "message_recipient_prompt": "🎁 Message your recipient (up to 2000 characters). Your identity will not be shown.",
        "wish_saved": "✅ Wish saved.",
        "nick_saved": "✅ Nickname saved.",
        "date_saved": "✅ Date saved.",
        "price_saved": "✅ Budget saved.",
        "message_sent": "✅ Message sent to Santa. They can see who you are.",
        "message_recipient_sent": "✅ Message sent anonymously to your recipient.",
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
        "assignment": "🎁 <b>Your recipient: {name}</b>\n\nTelegram: {telegram}\n📅 Date: {date}\n💰 Budget: {price}\n📝 Wish: {wish}\n\n🤫 Keep your identity secret from the recipient.",
        "wish_notice": "📝 Your recipient changed their wish:\n\n{wish}",
        "message_notice": "💬 <b>Message from your recipient</b>\n👤 {person}\n\n{message}",
        "message_recipient_notice": "🎅 <b>Message from your Secret Santa</b>\n\n{message}",
        "help": "🎄 <b>How to play</b>\n\n1. Open the bot link and tap Start to enter the game.\n2. Add an optional wish, then tap Done.\n3. Everyone can see players and readiness.\n4. The admin runs the draw. You can then message through the bot: Santa knows the recipient, but the recipient doesn't see Santa's identity.",
        "kb_wish": "Gift wish 🎁", "kb_ready": "Done ✅", "kb_roster": "Players 👥",
        "kb_result": "My recipient 🎅", "kb_santa": "Message Santa 💬",
        "kb_recipient": "Message recipient 🎁", "kb_hint": "Game buttons are below the message field.",
        "nick_button": "🎭 Change nickname", "date_button": "📅 Date", "price_button": "💰 Budget",
        "draw_button": "🎲 Draw", "stop_button": "⏸ Stop game",
        "confirm_draw": "Yes, draw", "confirm_stop": "Yes, stop",
        "cancel_button": "Cancel", "back_button": "‹ Back", "result_button": "🎁 My result",
        "reply_santa": "💬 Reply to Santa", "reply_recipient": "🎁 Reply to recipient",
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


async def sync_keyboard(update, context, game):
    if game[4] and game[6]:
        rows = [[t(context, "kb_wish"), t(context, "kb_roster")],
                [t(context, "kb_result")],
                [t(context, "kb_santa"), t(context, "kb_recipient")]]
    elif game[6] or game[4]:
        rows = [[t(context, "kb_wish"), t(context, "kb_roster")]]
    else:
        rows = [[t(context, "kb_wish"), t(context, "kb_ready")],
                [t(context, "kb_roster")]]
    signature = (lang(context), bool(game[4]), bool(game[6]))
    if context.user_data.get("keyboard_signature") == signature:
        return
    context.user_data["keyboard_signature"] = signature
    await update.effective_message.reply_text(
        t(context, "kb_hint"),
        reply_markup=ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True),
    )


async def card(update, context, note=None):
    game = member(update.effective_user.id)
    if not game:
        await update.effective_message.reply_text(t(context, "not_member"))
        return
    _, date, price, _, assigned, wish, ready, nickname = game
    people = db.get_room_participants(game_id())
    params = dict(ready=sum(bool(p[4]) for p in people), total=len(people),
                  date=html.escape(date) if date else t(context, "not_set"),
                  price=f"{price:g}" if price else t(context, "not_set"),
                  wish=html.escape(wish[:160]) if wish else t(context, "not_set"),
                  nickname=html.escape(nickname) if nickname else t(context, "not_set"))
    key = "drawn" if assigned and ready else "ready" if ready else "pending"
    text = t(context, key, **params)
    if assigned and not ready:
        text += "\n\n" + t(context, "missed")
    if is_admin(update.effective_user.id):
        text += t(context, "owner_link", link=html.escape(await bot_link(context)))
    if note:
        text = html.escape(note) + "\n\n" + text
    rows = [[button(context, "nick_button", "nick")]]
    if is_admin(update.effective_user.id):
        rows.append([button(context, "date_button", "date"), button(context, "price_button", "price")])
        rows.append([button(context, "stop_button" if assigned else "draw_button",
                            "stop" if assigned else "draw")])
    await render(update, text, rows)
    await sync_keyboard(update, context, game)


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
        await card(update, context)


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
    user_id, username, first_name, nickname, _ = person
    real = "@" + username if username else f"{first_name or user_id} · ID {user_id}"
    return html.escape(nickname or first_name or real), html.escape(real)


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
    await render(update, text, [[button(context, "reply_recipient", "message_recipient")],
                                [button(context, "back_button", "card")]])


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
            markup = InlineKeyboardMarkup([[button(context, "result_button", "result")]]) if key == "draw_notice" else None
            await context.bot.send_message(person[0], t(context, key), reply_markup=markup)
        except Exception as exc:
            logger.warning("Could not notify player %s: %s", person[0], exc)


async def relay(update, context, action, message):
    game = member(update.effective_user.id)
    if not game or not game[4] or not game[6]:
        return "assignment_wait"
    if not 1 <= len(message) <= 2000:
        return "message_invalid"
    if action == "message":
        santa = db.get_secret_santa_for_user(game_id(), update.effective_user.id)
        person = next((p for p in db.get_room_participants(game_id()) if p[0] == update.effective_user.id), None)
        if not santa or not person:
            return "message_error"
        display, real = person_identity(person)
        target = santa[0]
        text = t(context, "message_notice", person=f"<b>{display}</b> · Telegram: {real}",
                 message=html.escape(message))
        reply_action, reply_key, success = "message_recipient", "reply_recipient", "message_sent"
    else:
        assignment = db.get_assignment(game_id(), update.effective_user.id)
        if not assignment:
            return "message_error"
        target = assignment[0]
        text = t(context, "message_recipient_notice", message=html.escape(message))
        reply_action, reply_key, success = "message", "reply_santa", "message_recipient_sent"
    try:
        await context.bot.send_message(target, text, parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[button(context, reply_key, reply_action)]]))
    except Exception as exc:
        logger.warning("Could not relay game message: %s", exc)
        return "message_error"
    return success


async def prompt(update, context, action):
    game = member(update.effective_user.id)
    if action in ("date", "price") and not is_admin(update.effective_user.id):
        await card(update, context, t(context, "admin_only"))
        return
    if action in ("message", "message_recipient") and not (game and game[4] and game[6]):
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
    if action in ("message", "message_recipient"):
        return await relay(update, context, action, value)
    return "error"


async def apply_input(update, context, action, value):
    result = await handle_input(update, context, action, value)
    if result in ("wish_invalid", "nick_invalid", "date_invalid", "price_invalid", "message_invalid",
                  "save_error", "admin_only", "assignment_wait", "message_error", "error"):
        await update.effective_message.reply_text(t(context, result))
        return
    context.user_data.pop("pending", None)
    await card(update, context, result if action == "wish" else t(context, result))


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
    if not confirm:
        await render(update, t(context, "draw_confirm", count=count),
                     [[button(context, "confirm_draw", "draw_confirm")],
                      [button(context, "cancel_button", "card")]])
        return
    if not db.assign_secret_santas(game_id()):
        await card(update, context, t(context, "draw_error"))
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
    await update.callback_query.answer()
    data = update.callback_query.data or ""
    action = data.split(":")[1] if data.startswith("ui:") else "card"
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
    elif action in ("wish", "nick", "date", "price", "message", "message_recipient"):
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
               t(context, "kb_santa"): "message", t(context, "kb_recipient"): "message_recipient",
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
        else:
            await card(update, context)
        return
    pending = context.user_data.get("pending")
    if pending:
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
