"""Button-based interface and private invite links."""
import html
from urllib.parse import quote

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from bot.utils import db, get_lang


COPY = {
    "ru": {
        "home": "🎄 <b>Тайный Санта</b>\n\nВыберите игру, чтобы посмотреть детали, указать пожелания или узнать результат.",
        "empty": "Пока нет игр. Попросите организатора прислать ссылку-приглашение.",
        "games": "🎁 <b>Мои игры</b>\n\nВыберите игру:",
        "game": "🎁 <b>{title}</b>\n\n📅 Дата: {date}\n💰 Бюджет: {price}\n👥 Участников: {count}\n🎲 Статус: {status}\n📝 Пожелание: {wish}",
        "waiting": "ожидаем жеребьёвку",
        "assigned": "жеребьёвка проведена",
        "not_set": "не указано",
        "join_ok": "✅ Вы участвуете в игре «{title}». Укажите пожелание, чтобы Санте было проще выбрать подарок.",
        "join_already": "Вы уже участвуете в этой игре.",
        "join_closed": "В этой игре жеребьёвка уже проведена. Вступить нельзя.",
        "join_invalid": "Ссылка недействительна. Попросите организатора прислать новую.",
        "join_error": "Не удалось присоединиться. Попробуйте позже.",
        "invite_error": "Не удалось создать ссылку. Попробуйте позже.",
        "group": "🎄 <b>Тайный Санта · {title}</b>\n\n📅 Дата: {date}\n💰 Бюджет: {price}\n👥 Участников: {count}\n🎲 Статус: {status}\n\nПриглашайте друзей ссылкой на бота: им не нужно вступать в групповой чат.",
        "group_unset": "Бот ещё не настроен. Администратор может выполнить /setup.",
        "invite": "🔗 <b>Приглашение в игру «{title}»</b>\n\n{link}\n\nОтправьте ссылку участникам. При открытии бота они сразу попадут в эту игру.",
        "settings": "⚙️ <b>Настройки игры</b>\n\nДата: /setdate ГГГГ-ММ-ДД\nБюджет: /setprice СУММА\nЯзык группы: /lang ru или /lang en",
        "roster": "👥 <b>Участники ({count})</b>\n\n{names}",
        "no_roster": "Пока никто не участвует.",
        "draw_confirm": "🎲 <b>Провести жеребьёвку?</b>\n\nУчастников: {count}. После жеребьёвки новые участники не смогут вступить.",
        "draw_few": "Для жеребьёвки нужны хотя бы два участника.",
        "draw_done": "Жеребьёвка уже проведена.",
        "admin_only": "Эта кнопка доступна только администраторам группы.",
        "not_member": "Вы больше не участвуете в этой игре.",
        "assignment_wait": "Результат появится после жеребьёвки.",
        "assignment": "🎁 <b>Вы дарите подарок: {name}</b>\n\n{username}📅 Дата: {date}\n💰 Бюджет: {price}\n📝 Пожелание: {wish}\n\n🤫 Сохраните имя получателя в секрете.",
        "wish_prompt": "📝 Отправьте пожелание одним сообщением (до 1000 символов).",
        "message_prompt": "💬 Напишите сообщение своему Тайному Санте. Я передам его анонимно только в этой игре (до 2000 символов).",
        "too_long": "Сообщение слишком длинное. Отправьте более короткий текст.",
        "wish_saved": "✅ Пожелание сохранено.",
        "message_sent": "✅ Сообщение отправлено анонимно.",
        "message_error": "Не удалось отправить сообщение. Возможно, получатель ещё не открыл бота.",
        "wish_notice": "📝 Получатель обновил пожелание:\n\n{wish}",
        "message_notice": "💬 Анонимное сообщение от получателя подарка:\n\n{message}",
        "invite_button": "🔗 Пригласить",
        "games_button": "🎁 Мои игры",
        "participants_button": "👥 Участники",
        "settings_button": "⚙️ Настройки",
        "draw_button": "🎲 Жеребьёвка",
        "open_button": "🎁 Открыть бота",
        "share_button": "↗️ Поделиться",
        "rotate_button": "🔄 Сменить ссылку",
        "rotate_confirm": "Старая ссылка перестанет работать. Создать новую?",
        "confirm_button": "Да, сменить",
        "back_button": "‹ Назад",
        "home_button": "⌂ Главное меню",
        "wish_button": "📝 Пожелание",
        "result_button": "🎁 Мой результат",
        "message_button": "💬 Написать Санте",
        "cancel_button": "Отмена",
        "help_button": "❔ Как это работает",
        "help": "🎄 <b>Как играть</b>\n\n1. Откройте ссылку от организатора и нажмите Start.\n2. Укажите пожелание в карточке игры.\n3. После жеребьёвки получите имя получателя.\n4. Кнопка «Написать Санте» передаёт сообщение анонимно.",
    },
    "en": {
        "home": "🎄 <b>Secret Santa</b>\n\nChoose a game to see details, add a wish or check your match.",
        "empty": "No games yet. Ask an organizer for an invite link.",
        "games": "🎁 <b>My games</b>\n\nChoose a game:",
        "game": "🎁 <b>{title}</b>\n\n📅 Date: {date}\n💰 Budget: {price}\n👥 Participants: {count}\n🎲 Status: {status}\n📝 Wish: {wish}",
        "waiting": "waiting for the draw",
        "assigned": "draw completed",
        "not_set": "not set",
        "join_ok": "✅ You joined “{title}”. Add a wish to help your Santa choose a gift.",
        "join_already": "You are already in this game.",
        "join_closed": "The draw has already happened. This game is closed.",
        "join_invalid": "This link is invalid. Ask the organizer for a new one.",
        "join_error": "Could not join. Please try again later.",
        "invite_error": "Could not create an invite link. Please try again later.",
        "group": "🎄 <b>Secret Santa · {title}</b>\n\n📅 Date: {date}\n💰 Budget: {price}\n👥 Participants: {count}\n🎲 Status: {status}\n\nInvite friends with a bot link. They do not need to join the group chat.",
        "group_unset": "This group is not set up. An admin can run /setup.",
        "invite": "🔗 <b>Invite to “{title}”</b>\n\n{link}\n\nShare this link. People will join this game when they start the bot.",
        "settings": "⚙️ <b>Game settings</b>\n\nDate: /setdate YYYY-MM-DD\nBudget: /setprice AMOUNT\nGroup language: /lang ru or /lang en",
        "roster": "👥 <b>Participants ({count})</b>\n\n{names}",
        "no_roster": "No participants yet.",
        "draw_confirm": "🎲 <b>Run the draw?</b>\n\nParticipants: {count}. Nobody can join after the draw.",
        "draw_few": "At least two participants are required.",
        "draw_done": "The draw is already complete.",
        "admin_only": "Only group admins can use this button.",
        "not_member": "You are no longer in this game.",
        "assignment_wait": "Your match will appear after the draw.",
        "assignment": "🎁 <b>Your recipient: {name}</b>\n\n{username}📅 Date: {date}\n💰 Budget: {price}\n📝 Wish: {wish}\n\n🤫 Keep your match secret.",
        "wish_prompt": "📝 Send your wish in one message (up to 1000 characters).",
        "message_prompt": "💬 Send a message to your Santa. It will go anonymously to this game only (up to 2000 characters).",
        "too_long": "That is too long. Send a shorter message.",
        "wish_saved": "✅ Wish saved.",
        "message_sent": "✅ Anonymous message sent.",
        "message_error": "Could not send. The recipient may not have started the bot yet.",
        "wish_notice": "📝 Your recipient updated their wish:\n\n{wish}",
        "message_notice": "💬 Anonymous message from your recipient:\n\n{message}",
        "invite_button": "🔗 Invite",
        "games_button": "🎁 My games",
        "participants_button": "👥 Participants",
        "settings_button": "⚙️ Settings",
        "draw_button": "🎲 Draw",
        "open_button": "🎁 Open bot",
        "share_button": "↗️ Share",
        "rotate_button": "🔄 Replace link",
        "rotate_confirm": "The old link will stop working. Create a new one?",
        "confirm_button": "Yes, replace",
        "back_button": "‹ Back",
        "home_button": "⌂ Main menu",
        "wish_button": "📝 Wish",
        "result_button": "🎁 My match",
        "message_button": "💬 Message Santa",
        "cancel_button": "Cancel",
        "help_button": "❔ How it works",
        "help": "🎄 <b>How to play</b>\n\n1. Open the organizer's link and press Start.\n2. Add a wish in your game card.\n3. After the draw, see your recipient.\n4. Message Santa anonymously from your game card.",
    },
}


def t(lang, key, **values):
    return COPY[lang if lang in COPY else "ru"][key].format(**values)


def button(lang, key, data=None, url=None):
    return InlineKeyboardButton(t(lang, key), callback_data=data, url=url)


def markup(rows):
    return InlineKeyboardMarkup(rows)


def private_lang(context):
    return context.user_data.get("menu_lang", "ru")


async def game_title(context, group_id):
    try:
        return (await context.bot.get_chat(group_id)).title or str(group_id)
    except Exception:
        return str(group_id)


async def render(update, text, rows):
    query = update.callback_query
    reply_markup = markup(rows) if rows else None
    if query:
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=reply_markup)
    else:
        await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=reply_markup)


async def private_home(update, context, note=None):
    lang = private_lang(context)
    rows = [[button(lang, "games_button", "ui:games")], [button(lang, "help_button", "ui:help")]]
    rows.append([InlineKeyboardButton("English / Русский", callback_data="ui:language")])
    await render(update, (html.escape(note) + "\n\n" if note else "") + t(lang, "home"), rows)


async def games_menu(update, context):
    lang = private_lang(context)
    games = db.get_participating_groups(update.effective_user.id)
    rows = []
    for group_id, *_ in games[:30]:
        title = await game_title(context, group_id)
        rows.append([InlineKeyboardButton("🎁 " + title[:35], callback_data=f"ui:game:{group_id}")])
    rows.append([button(lang, "home_button", "ui:home")])
    await render(update, t(lang, "games") + ("\n\n" + t(lang, "empty") if not games else ""), rows)


def member_game(user_id, group_id):
    return next((row for row in db.get_participating_groups(user_id) if row[0] == group_id), None)


async def game_card(update, context, group_id, note=None):
    game = member_game(update.effective_user.id, group_id)
    lang = private_lang(context)
    if not game:
        await private_home(update, context, t(lang, "not_member"))
        return
    _, date, price, group_lang, assigned, wish = game
    title = html.escape(await game_title(context, group_id))
    missing = t(lang, "not_set")
    text = t(lang, "game", title=title, date=html.escape(date) if date else missing,
             price=f"{price:g}" if price else missing, count=len(db.get_participants(group_id)),
             status=t(lang, "assigned" if assigned else "waiting"),
             wish=html.escape(wish[:160]) + ("…" if len(wish) > 160 else "") if wish else missing)
    if note:
        text = html.escape(note) + "\n\n" + text
    rows = [[button(lang, "wish_button", f"ui:wish:{group_id}")]]
    if assigned:
        rows.append([button(lang, "result_button", f"ui:result:{group_id}")])
        rows.append([button(lang, "message_button", f"ui:message:{group_id}")])
    rows.append([button(lang, "back_button", "ui:games")])
    await render(update, text, rows)


async def result_card(update, context, group_id):
    game = member_game(update.effective_user.id, group_id)
    lang = private_lang(context)
    if not game:
        await private_home(update, context, t(lang, "not_member"))
        return
    assignment = db.get_assignment(group_id, update.effective_user.id)
    if not assignment:
        await game_card(update, context, group_id, t(lang, "assignment_wait"))
        return
    _, username, name, wish = assignment
    _, date, price, _, _, _ = game
    missing = t(lang, "not_set")
    text = t(lang, "assignment", name=html.escape(name or missing),
             username=html.escape("@" + username) + "\n" if username else "",
             date=html.escape(date) if date else missing, price=f"{price:g}" if price else missing,
             wish=html.escape(wish) if wish else missing)
    await render(update, text, [[button(lang, "back_button", f"ui:game:{group_id}")]])


def invite_url(username, token):
    return f"https://t.me/{username}?start=join_{token}"


async def group_panel(update, context):
    group_id = update.effective_chat.id
    lang = get_lang(group_id)
    group = db.get_group(group_id)
    if not group:
        await render(update, t(lang, "group_unset"), [])
        return
    _, _, date, price, _, assigned = group
    title = html.escape(update.effective_chat.title or str(group_id))
    token = db.get_invite_token(group_id)
    rows = []
    if token:
        bot_name = (await context.bot.get_me()).username
        rows.append([button(lang, "open_button", url=invite_url(bot_name, token))])
    rows.extend([[button(lang, "invite_button", "ui:invite"), button(lang, "participants_button", "ui:roster")],
                 [button(lang, "settings_button", "ui:settings"), button(lang, "draw_button", "ui:draw")]])
    await render(update, t(lang, "group", title=title, date=html.escape(date) if date else t(lang, "not_set"),
                           price=f"{price:g}" if price else t(lang, "not_set"),
                           count=len(db.get_participants(group_id)),
                           status=t(lang, "assigned" if assigned else "waiting")), rows)


async def invite_panel(update, context):
    group_id = update.effective_chat.id
    lang = get_lang(group_id)
    token = db.get_invite_token(group_id)
    if not token:
        await render(update, t(lang, "invite_error"), [[button(lang, "back_button", "ui:group")]])
        return
    username = (await context.bot.get_me()).username
    link = invite_url(username, token)
    share = "https://t.me/share/url?url=" + quote(link, safe="")
    rows = [[button(lang, "open_button", url=link), button(lang, "share_button", url=share)],
            [button(lang, "rotate_button", "ui:rotate_confirm")],
            [button(lang, "back_button", "ui:group")]]
    await render(update, t(lang, "invite", title=html.escape(update.effective_chat.title or str(group_id)),
                           link=html.escape(link)), rows)


async def menu_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == "private":
        context.user_data.pop("pending_input", None)
        await private_home(update, context)
    else:
        await group_panel(update, context)


async def invite_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    lang = get_lang(chat.id)
    if chat.type == "private":
        await private_home(update, context)
        return
    if not db.get_group(chat.id):
        await group_panel(update, context)
        return
    member = await chat.get_member(update.effective_user.id)
    if member.status not in ("creator", "administrator"):
        await update.effective_message.reply_text(t(lang, "admin_only"))
        return
    await invite_panel(update, context)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if chat.type != "private":
        await group_panel(update, context)
        return
    context.user_data.pop("pending_input", None)
    payload = context.args[0] if context.args else ""
    if not payload.startswith("join_"):
        await private_home(update, context)
        return
    token = payload[5:]
    if len(token) != 24 or not all(c.isalnum() or c in "_-" for c in token):
        await private_home(update, context, t(private_lang(context), "join_invalid"))
        return
    status, group_id = db.join_by_token(token, update.effective_user.id,
                                        update.effective_user.username, update.effective_user.first_name)
    if status in ("joined", "already"):
        group = db.get_group(group_id)
        context.user_data["menu_lang"] = group[4] if group else "ru"
        title = await game_title(context, group_id)
        await game_card(update, context, group_id,
                        t(private_lang(context), "join_ok" if status == "joined" else "join_already", title=title))
    else:
        await private_home(update, context, t(private_lang(context), "join_" + status))


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("pending_input", None)
    if update.effective_chat.type == "private":
        await private_home(update, context)
    else:
        await group_panel(update, context)


async def ui_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    chat = update.effective_chat
    if chat.type == "private":
        if data == "ui:language":
            context.user_data.pop("pending_input", None)
            context.user_data["menu_lang"] = "en" if private_lang(context) == "ru" else "ru"
            await private_home(update, context)
        elif data == "ui:home" or data == "ui:cancel":
            context.user_data.pop("pending_input", None)
            await private_home(update, context)
        elif data == "ui:games":
            context.user_data.pop("pending_input", None)
            await games_menu(update, context)
        elif data == "ui:help":
            context.user_data.pop("pending_input", None)
            lang = private_lang(context)
            await render(update, t(lang, "help"), [[button(lang, "back_button", "ui:home")]])
        elif data.startswith(("ui:game:", "ui:result:", "ui:wish:", "ui:message:")):
            parts = data.split(":")
            try:
                group_id = int(parts[2])
            except (ValueError, IndexError):
                return
            action = parts[1]
            if action == "game":
                context.user_data.pop("pending_input", None)
                await game_card(update, context, group_id)
            elif action == "result":
                context.user_data.pop("pending_input", None)
                await result_card(update, context, group_id)
            else:
                game = member_game(update.effective_user.id, group_id)
                lang = private_lang(context)
                if not game:
                    await private_home(update, context, t(lang, "not_member"))
                    return
                if action == "message" and not game[4]:
                    await game_card(update, context, group_id, t(lang, "assignment_wait"))
                    return
                context.user_data["pending_input"] = (action, group_id)
                await render(update, t(lang, "wish_prompt" if action == "wish" else "message_prompt"),
                             [[button(lang, "cancel_button", f"ui:game:{group_id}")]])
        return
    if not data.startswith("ui:"):
        return
    lang = get_lang(chat.id)
    if data == "ui:group":
        await group_panel(update, context)
    elif data == "ui:invite":
        await invite_panel(update, context)
    elif data == "ui:roster":
        names = [html.escape(name or username or str(user_id))
                 for user_id, username, name, _ in db.get_participants(chat.id)]
        await render(update, t(lang, "roster", count=len(names),
                               names="\n".join(f"{i}. {name}" for i, name in enumerate(names, 1)) or t(lang, "no_roster")),
                     [[button(lang, "back_button", "ui:group")]])
    elif data == "ui:settings":
        await render(update, t(lang, "settings"), [[button(lang, "back_button", "ui:group")]])
    elif data in ("ui:draw", "ui:rotate_confirm", "ui:rotate"):
        member = await chat.get_member(query.from_user.id)
        if member.status not in ("creator", "administrator"):
            await render(update, t(lang, "admin_only"), [[button(lang, "back_button", "ui:group")]])
            return
        if data == "ui:draw":
            if db.is_group_assigned(chat.id):
                await render(update, t(lang, "draw_done"), [[button(lang, "back_button", "ui:group")]])
                return
            count = len(db.get_participants(chat.id))
            if count < 2:
                await render(update, t(lang, "draw_few"), [[button(lang, "back_button", "ui:group")]])
                return
            await render(update, t(lang, "draw_confirm", count=count),
                         [[button(lang, "draw_button", f"assign_{chat.id}")],
                          [button(lang, "back_button", "ui:group")]])
        elif data == "ui:rotate_confirm":
            await render(update, t(lang, "rotate_confirm"),
                         [[button(lang, "confirm_button", "ui:rotate")],
                          [button(lang, "back_button", "ui:invite")]])
        elif db.rotate_invite_token(chat.id):
            await invite_panel(update, context)
        else:
            await render(update, t(lang, "invite_error"), [[button(lang, "back_button", "ui:group")]])


async def private_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pending = context.user_data.get("pending_input")
    if not pending or update.effective_chat.type != "private":
        return
    action, group_id = pending
    lang = private_lang(context)
    game = member_game(update.effective_user.id, group_id)
    if not game:
        context.user_data.pop("pending_input", None)
        await private_home(update, context, t(lang, "not_member"))
        return
    value = update.effective_message.text.strip()
    limit = 1000 if action == "wish" else 2000
    if not value or len(value) > limit:
        await update.effective_message.reply_text(t(lang, "too_long"))
        return
    if action == "wish":
        if not db.set_wish(group_id, update.effective_user.id, value):
            await update.effective_message.reply_text(t(lang, "join_error"))
            return
        if game[4]:
            santa = db.get_secret_santa_for_user(group_id, update.effective_user.id)
            if santa:
                try:
                    await context.bot.send_message(santa[0], t(game[3], "wish_notice", wish=html.escape(value)),
                                                   parse_mode=ParseMode.HTML)
                except Exception:
                    pass
        note = t(lang, "wish_saved")
    else:
        if not game[4]:
            await game_card(update, context, group_id, t(lang, "assignment_wait"))
            return
        santa = db.get_secret_santa_for_user(group_id, update.effective_user.id)
        if not santa:
            await update.effective_message.reply_text(t(lang, "message_error"))
            return
        try:
            await context.bot.send_message(santa[0], t(game[3], "message_notice", message=html.escape(value)),
                                           parse_mode=ParseMode.HTML)
        except Exception:
            await update.effective_message.reply_text(t(lang, "message_error"))
            return
        note = t(lang, "message_sent")
    context.user_data.pop("pending_input", None)
    await game_card(update, context, group_id, note)
