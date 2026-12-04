"""Button-based interface and private invite links."""
import html
import logging
import random
from datetime import datetime
from urllib.parse import quote, parse_qs, urlsplit

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from bot.utils import db, get_lang

logger = logging.getLogger(__name__)

WISH_COMPLIMENTS = {
    "ru": [
        "Твой вкус флиртует с бюджетом, и бюджет явно не против. 😏",
        "Санта просит минуту наедине с этим списком. Подозрительно. 🎅",
        "Северный полюс слегка перегрелся от такого выбора. 🔥",
        "Эльфы покраснели. Причину в протоколе писать отказались. 🧝",
        "Это пожелание так дерзко выглядит, что Санта поправил колпак. 😉",
        "Совет эльфов признал твой вкус чрезвычайно притягательным. ✨",
        "Если бы за хороший вкус штрафовали, ты бы уже торговался с судьёй. ⚖️",
        "Санта прочитал и прошептал: «Вот это у нас химия». 🧪",
        "Такой выбор мог бы соблазнить даже строгую ведомость расходов. 💸",
        "Твоё пожелание только что повысило температуру в мастерской эльфов. 🌡️",
        "Санта прочитал пожелание и сказал «хо-хо-хо» с интонацией, которую эльфам лучше не слышать. 🎅",
        "Бюджет нервно расстегнул верхнюю пуговицу. 😏",
        "Эльфы закрыли дверь мастерской: твоё пожелание, говорят, требует уединения. 🚪",
        "Санта попросил не смотреть на его колпак. Причину не объяснил. 🧑‍🎄",
        "Между тобой и этим подарком уже искра, а Санта тут явно третий лишний. ⚡",
        "Твой список выглядит как приглашение на свидание с курьером. 💌",
        "Санта приглушил свет в мастерской и назвал это «оценкой пожелания». 🕯️",
        "Снеговик увидел твой выбор и попросил перенести разговор в холодильник. ☃️",
        "Эльфы внесли пожелание в раздел «18+ для бухгалтерии». 📒",
        "Санта теперь называет этот список «нашим маленьким секретом». 🤫",
    ],
    "en": [
        "Your taste is flirting with the budget, and the budget seems into it. 😏",
        "Santa asked for a moment alone with this wish list. Suspicious. 🎅",
        "The North Pole got a little warmer after that choice. 🔥",
        "The elves blushed and refused to put the reason in the minutes. 🧝",
        "That wish looks so bold Santa had to straighten his hat. 😉",
        "The elf council has declared your taste dangerously charming. ✨",
        "If great taste were fined, you would be negotiating with the judge. ⚖️",
        "Santa read it and whispered: ‘Now that's chemistry.’ 🧪",
        "That choice could seduce even the strictest expense report. 💸",
        "Your wish just raised the temperature in the elves' workshop. 🌡️",
        "Santa read your wish and said ‘ho-ho-ho’ in a tone the elves should not hear. 🎅",
        "The budget nervously unbuttoned its top button. 😏",
        "The elves shut the workshop door. Your wish needs privacy, apparently. 🚪",
        "Santa asked you not to look at his hat. He would not say why. 🧑‍🎄",
        "There's already a spark between you and that gift. Santa is the third wheel. ⚡",
        "Your wish list looks like a date invitation for the delivery driver. 💌",
        "Santa dimmed the workshop lights and called it ‘evaluating the wish’. 🕯️",
        "The snowman saw your choice and asked to continue this in the fridge. ☃️",
        "The elves filed your wish under ‘18+ for accounting’. 📒",
        "Santa now calls this list ‘our little secret’. 🤫",
    ],
}


def wish_compliment(context, lang):
    options = WISH_COMPLIMENTS[lang if lang in WISH_COMPLIMENTS else "ru"]
    previous = context.user_data.get("last_wish_compliment")
    choice = random.choice([option for option in options if option != previous])
    context.user_data["last_wish_compliment"] = choice
    return choice

COPY = {
    "ru": {
        "home": "🎄 <b>Тайный Санта</b>\n\nСоздайте комнату прямо здесь или откройте ссылку от организатора. Добавлять бота в групповой чат не нужно.",
        "empty": "Пока нет игр. Создайте комнату или откройте ссылку-приглашение.",
        "games": "🎁 <b>Мои игры</b>\n\nВыберите игру:",
        "game": "🎁 <b>{title}</b>\n\n📅 Дата: {date}\n💰 Бюджет: {price}\n👥 Готовы: {ready}/{count}\n🎲 Статус: {status}\n📝 Пожелание: {wish}\n🎭 Ник: {nickname}",
        "onboarding": "🎄 <b>Комната «{title}»</b>\n\nВы уже в комнате. Хотите написать пожелание к подарку? Нажмите «Пожелание» или пропустите этот шаг, затем нажмите «Готово». До этого ваш статус — «не готов».\n\n👥 Готовы: {ready}/{count}\n📝 Пожелание: {wish}\n🎭 Ник: {nickname}\n\nНик тоже необязателен. Пожелание и ник можно изменить позже.",
        "create_prompt": "✍️ Напишите название новой комнаты одним сообщением (до 60 символов).",
        "create_error": "Не удалось создать комнату. Попробуйте позже.",
        "room_created": "Комната создана. Заполните пожелание или нажмите «Готово».",
        "room_name_invalid": "Название должно содержать от 2 до 60 символов.",
        "waiting": "ожидаем жеребьёвку",
        "assigned": "жеребьёвка проведена",
        "not_set": "не указано",
        "join_ok": "Вы попали в комнату «{title}». Укажите пожелание или пропустите этот шаг, затем нажмите «Готово».",
        "join_already": "Вы уже в этой комнате.",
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
        "assignment": "🎁 <b>Вы дарите подарок: {name}</b>\n\nTelegram: {username}\n📅 Дата: {date}\n💰 Бюджет: {price}\n📝 Пожелание: {wish}\n\n🤫 Сохраните имя получателя в секрете.",
        "wish_prompt": "📝 Отправьте пожелание одним сообщением (до 1000 символов).",
        "nick_prompt": "🎭 Напишите ник для этой комнаты (до 40 символов). Настоящее имя Telegram тоже будет видно в списке.",
        "nick_saved": "✅ Ник сохранён.",
        "nick_invalid": "Ник должен содержать от 1 до 40 символов.",
        "ready_notice": "✅ <b>{person}</b> присоединился к комнате «{title}» и готов к игре.",
        "ready_saved": "✅ Вы готовы к игре. Остальные участники получили уведомление.",
        "ready_already": "Вы уже готовы к игре.",
        "ready_closed": "Жеребьёвка уже проведена. Завершить вступление нельзя.",
        "ready_error": "Не удалось сохранить статус. Попробуйте позже.",
        "ready_not_member": "Вы больше не состоите в комнате.",
        "ready_label": "готов",
        "pending_label": "не готов",
        "roster_line": "{status} {nick} · Telegram: {telegram}",
        "skip_notice": "Пожелание можно добавить позже. Нажмите «Готово», когда будете готовы.",
        "room_owner_only": "Это действие доступно только создателю комнаты.",
        "date_prompt": "📅 Напишите дату в формате ГГГГ-ММ-ДД.",
        "date_invalid": "Нужна дата в формате ГГГГ-ММ-ДД.",
        "price_prompt": "💰 Напишите максимальную стоимость подарка числом.",
        "price_invalid": "Нужна положительная сумма.",
        "settings_saved": "✅ Настройки сохранены.",
        "draw_notice": "🎲 В комнате «{title}» прошла жеребьёвка. Нажмите кнопку, чтобы узнать, кому дарить подарок.",
        "draw_error": "Не удалось провести жеребьёвку. Проверьте число готовых участников.",
        "message_prompt": "💬 Напишите сообщение своему Тайному Санте (до 2000 символов). Он увидит ваше имя Telegram и сможет ответить вам анонимно.",
        "message_recipient_prompt": "🎁 Напишите сообщение тому, кому дарите подарок (до 2000 символов). Ваше имя не будет показано.",
        "too_long": "Сообщение слишком длинное. Отправьте более короткий текст.",
        "wish_saved": "✅ Пожелание сохранено.",
        "message_sent": "✅ Сообщение отправлено Санте. Он видит, кто вы.",
        "message_recipient_sent": "✅ Сообщение отправлено получателю анонимно.",
        "message_error": "Не удалось отправить сообщение. Попробуйте позже.",
        "choose_room_chat": "Выберите комнату, в которой хотите написать Санте, и повторите сообщение.",
        "wish_notice": "📝 Получатель обновил пожелание:\n\n{wish}",
        "message_notice": "💬 <b>Сообщение от получателя</b>\n🎄 Комната: {title}\n👤 {person}\n\n{message}",
        "message_recipient_notice": "🎅 <b>Сообщение от вашего Тайного Санты</b>\n🎄 Комната: {title}\n\n{message}",
        "invite_button": "🔗 Пригласить",
        "create_button": "➕ Создать комнату",
        "games_button": "🎁 Мои игры",
        "participants_button": "👥 Участники",
        "room_participants_button": "👥 Кто в комнате",
        "ready_button": "✅ Готово",
        "skip_button": "Пропустить пожелание",
        "nick_button": "🎭 Изменить ник",
        "date_button": "📅 Дата",
        "price_button": "💰 Бюджет",
        "kb_create": "Создать комнату 🛠️",
        "kb_join": "Войти в комнату 🚪",
        "kb_games": "Мои комнаты 🎁",
        "kb_roster": "Кто в комнате 👥",
        "kb_wish": "Пожелание 🎁",
        "kb_nick": "Мой ник 🎭",
        "kb_ready": "Готово ✅",
        "kb_result": "Кому дарю 🎅",
        "kb_message_santa": "Написать Санте 💬",
        "kb_message_recipient": "Написать получателю 🎁",
        "kb_invite": "Ссылка на комнату 🔗",
        "kb_language": "Поменять язык 🌐",
        "kb_hint": "Выберите действие на клавиатуре ниже.",
        "join_link_prompt": "Отправьте ссылку-приглашение, которую прислал организатор.",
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
        "message_recipient_button": "🎁 Написать получателю",
        "cancel_button": "Отмена",
        "help_button": "❔ Как это работает",
        "help": "🎄 <b>Как играть</b>\n\n1. Создайте комнату в боте и отправьте ссылку друзьям.\n2. Каждый открывает ссылку, нажимает Start, указывает пожелание и нажимает «Готово».\n3. Список участников и их готовность видны всем в комнате.\n4. Создатель проводит жеребьёвку, когда готовы хотя бы двое.\n5. После жеребьёвки получатель может написать Санте — тот видит его имя. Санта отвечает без раскрытия себя.\n\nБота не нужно добавлять в групповой чат.",
    },
    "en": {
        "home": "🎄 <b>Secret Santa</b>\n\nCreate a room here or open an organizer's link. The bot does not need to join your group chat.",
        "empty": "No games yet. Create a room or open an invite link.",
        "games": "🎁 <b>My games</b>\n\nChoose a game:",
        "game": "🎁 <b>{title}</b>\n\n📅 Date: {date}\n💰 Budget: {price}\n👥 Ready: {ready}/{count}\n🎲 Status: {status}\n📝 Wish: {wish}\n🎭 Nickname: {nickname}",
        "onboarding": "🎄 <b>Room “{title}”</b>\n\nYou are in the room. Want to add a gift wish? Tap Wish or skip it, then tap Done. Your status stays “not ready” until then.\n\n👥 Ready: {ready}/{count}\n📝 Wish: {wish}\n🎭 Nickname: {nickname}\n\nA nickname is optional too. Both can be changed later.",
        "create_prompt": "✍️ Send a room name in one message (up to 60 characters).",
        "create_error": "Could not create the room. Try again later.",
        "room_created": "Room created. Add a wish or tap Done.",
        "room_name_invalid": "The name must be 2–60 characters long.",
        "waiting": "waiting for the draw",
        "assigned": "draw completed",
        "not_set": "not set",
        "join_ok": "You entered “{title}”. Add a wish or skip it, then tap Done.",
        "join_already": "You are already in this room.",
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
        "assignment": "🎁 <b>Your recipient: {name}</b>\n\nTelegram: {username}\n📅 Date: {date}\n💰 Budget: {price}\n📝 Wish: {wish}\n\n🤫 Keep your match secret.",
        "wish_prompt": "📝 Send your wish in one message (up to 1000 characters).",
        "nick_prompt": "🎭 Send a nickname for this room (up to 40 characters). Your real Telegram identity will also be shown.",
        "nick_saved": "✅ Nickname saved.",
        "nick_invalid": "The nickname must be 1–40 characters long.",
        "ready_notice": "✅ <b>{person}</b> joined “{title}” and is ready to play.",
        "ready_saved": "✅ You are ready. The other participants were notified.",
        "ready_already": "You are already ready.",
        "ready_closed": "The draw has happened. You cannot finish joining now.",
        "ready_error": "Could not save your status. Try again later.",
        "ready_not_member": "You are no longer in this room.",
        "ready_label": "ready",
        "pending_label": "not ready",
        "roster_line": "{status} {nick} · Telegram: {telegram}",
        "skip_notice": "You can add a wish later. Tap Done when you are ready.",
        "room_owner_only": "Only the room creator can do this.",
        "date_prompt": "📅 Send the date as YYYY-MM-DD.",
        "date_invalid": "Use YYYY-MM-DD for the date.",
        "price_prompt": "💰 Send a positive number for the gift budget.",
        "price_invalid": "Enter a positive amount.",
        "settings_saved": "✅ Settings saved.",
        "draw_notice": "🎲 The draw in “{title}” is complete. Tap the button to see your recipient.",
        "draw_error": "Could not run the draw. Check the number of ready participants.",
        "message_prompt": "💬 Send a message to your Secret Santa (up to 2000 characters). They will see your Telegram identity and can reply anonymously.",
        "message_recipient_prompt": "🎁 Send a message to your gift recipient (up to 2000 characters). Your identity will not be shown.",
        "too_long": "That is too long. Send a shorter message.",
        "wish_saved": "✅ Wish saved.",
        "message_sent": "✅ Message sent to Santa. They can see who you are.",
        "message_recipient_sent": "✅ Message sent anonymously to your recipient.",
        "message_error": "Could not send the message. Please try again later.",
        "choose_room_chat": "Choose the room where you want to message Santa, then send your message again.",
        "wish_notice": "📝 Your recipient updated their wish:\n\n{wish}",
        "message_notice": "💬 <b>Message from your recipient</b>\n🎄 Room: {title}\n👤 {person}\n\n{message}",
        "message_recipient_notice": "🎅 <b>Message from your Secret Santa</b>\n🎄 Room: {title}\n\n{message}",
        "invite_button": "🔗 Invite",
        "create_button": "➕ Create room",
        "games_button": "🎁 My games",
        "participants_button": "👥 Participants",
        "room_participants_button": "👥 Who is here",
        "ready_button": "✅ Done",
        "skip_button": "Skip wish",
        "nick_button": "🎭 Change nickname",
        "date_button": "📅 Date",
        "price_button": "💰 Budget",
        "kb_create": "Create room 🛠️",
        "kb_join": "Join room 🚪",
        "kb_games": "My rooms 🎁",
        "kb_roster": "Who is here 👥",
        "kb_wish": "Gift wish 🎁",
        "kb_nick": "My nickname 🎭",
        "kb_ready": "Done ✅",
        "kb_result": "My recipient 🎅",
        "kb_message_santa": "Message Santa 💬",
        "kb_message_recipient": "Message recipient 🎁",
        "kb_invite": "Room link 🔗",
        "kb_language": "Change language 🌐",
        "kb_hint": "Choose an action from the keyboard below.",
        "join_link_prompt": "Send the invite link from the organizer.",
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
        "message_recipient_button": "🎁 Message recipient",
        "cancel_button": "Cancel",
        "help_button": "❔ How it works",
        "help": "🎄 <b>How to play</b>\n\n1. Create a room in the bot and share its link.\n2. Each person opens it, presses Start, adds an optional wish, and taps Done.\n3. Everyone can see who is in the room and who is ready.\n4. The creator runs the draw once at least two people are ready.\n5. After the draw, recipients can message their Santa, who sees their identity. Santa replies without revealing theirs.\n\nThe bot does not need to join a group chat.",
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


async def sync_keyboard(update, context, group_id=None):
    """Keep the native Telegram keyboard in sync with the current room."""
    lang = private_lang(context)
    game = member_game(update.effective_user.id, group_id) if group_id else None
    meta = db.get_room_meta(group_id) if game else None
    owner = bool(meta and meta[1] and meta[2] == update.effective_user.id)
    if game:
        rows = [[t(lang, "kb_wish"), t(lang, "kb_nick")],
                [t(lang, "kb_roster")]]
        if not game[6] and not game[4]:
            rows[-1].append(t(lang, "kb_ready"))
        row = []
        if game[4] and game[6]:
            row.append(t(lang, "kb_result"))
        if owner:
            row.append(t(lang, "kb_invite"))
        if row:
            rows.append(row)
        if game[4] and game[6]:
            rows.append([t(lang, "kb_message_santa"), t(lang, "kb_message_recipient")])
        rows.extend([[t(lang, "kb_games"), t(lang, "kb_join")],
                     [t(lang, "kb_create")],
                     [t(lang, "kb_language")]])
    else:
        rows = [[t(lang, "kb_create"), t(lang, "kb_join")],
                [t(lang, "kb_games"), t(lang, "kb_language")]]
    signature = (lang, group_id if game else None, bool(game and game[6]),
                 bool(game and game[4]), owner)
    if context.user_data.get("keyboard_signature") == signature:
        return
    context.user_data["keyboard_signature"] = signature
    await update.effective_message.reply_text(
        t(lang, "kb_hint"),
        reply_markup=ReplyKeyboardMarkup(rows, resize_keyboard=True,
                                         is_persistent=True, input_field_placeholder=t(lang, "kb_hint")),
    )


async def game_title(context, group_id):
    meta = db.get_room_meta(group_id)
    if meta and meta[0]:
        return meta[0]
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
    context.user_data.pop("active_room", None)
    rows = [[button(lang, "create_button", "ui:create_room")],
            [button(lang, "games_button", "ui:games")],
            [button(lang, "help_button", "ui:help")]]
    rows.append([InlineKeyboardButton("English / Русский", callback_data="ui:language")])
    await render(update, (html.escape(note) + "\n\n" if note else "") + t(lang, "home"), rows)
    await sync_keyboard(update, context)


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
    context.user_data["active_room"] = group_id
    _, date, price, group_lang, assigned, wish, ready, nickname = game
    title = html.escape(await game_title(context, group_id))
    missing = t(lang, "not_set")
    participants = db.get_room_participants(group_id)
    ready_count = sum(bool(person[4]) for person in participants)
    wish_text = html.escape(wish[:160]) + ("…" if len(wish) > 160 else "") if wish else missing
    nick_text = html.escape(nickname) if nickname else missing
    if ready:
        text = t(lang, "game", title=title, date=html.escape(date) if date else missing,
                 price=f"{price:g}" if price else missing, count=len(participants), ready=ready_count,
                 status=t(lang, "assigned" if assigned else "waiting"),
                 wish=wish_text, nickname=nick_text)
    else:
        text = t(lang, "onboarding", title=title, count=len(participants), ready=ready_count,
                 wish=wish_text, nickname=nick_text)
    if note:
        text = html.escape(note) + "\n\n" + text
    rows = [[button(lang, "wish_button", f"ui:wish:{group_id}"),
             button(lang, "nick_button", f"ui:nick:{group_id}")],
            [button(lang, "room_participants_button", f"ui:room_roster:{group_id}")]]
    if not ready and not assigned:
        rows.append([button(lang, "skip_button", f"ui:skipwish:{group_id}"),
                     button(lang, "ready_button", f"ui:ready:{group_id}")])
    if ready and assigned:
        rows.append([button(lang, "result_button", f"ui:result:{group_id}")])
        rows.append([button(lang, "message_button", f"ui:message:{group_id}"),
                     button(lang, "message_recipient_button", f"ui:message_recipient:{group_id}")])
    meta = db.get_room_meta(group_id)
    if meta and meta[1] and meta[2] == update.effective_user.id:
        rows.append([button(lang, "invite_button", f"ui:room_invite:{group_id}")])
        rows.append([button(lang, "date_button", f"ui:date:{group_id}"),
                     button(lang, "price_button", f"ui:price:{group_id}")])
        if not assigned:
            rows.append([button(lang, "draw_button", f"ui:room_draw:{group_id}")])
    rows.append([button(lang, "back_button", "ui:games")])
    await render(update, text, rows)
    await sync_keyboard(update, context, group_id)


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
    recipient_id, username, name, wish = assignment
    _, date, price, _, _, _ = game[:6]
    missing = t(lang, "not_set")
    person = next((p for p in db.get_room_participants(group_id) if p[0] == recipient_id), None)
    nickname = person[3] if person else None
    real_identity = "@" + username if username else f"{name or missing} · ID {recipient_id}"
    text = t(lang, "assignment", name=html.escape(nickname or name or missing),
             username=html.escape(real_identity),
             date=html.escape(date) if date else missing, price=f"{price:g}" if price else missing,
             wish=html.escape(wish) if wish else missing)
    await render(update, text, [[button(lang, "message_recipient_button", f"ui:message_recipient:{group_id}")],
                                [button(lang, "back_button", f"ui:game:{group_id}")]])


def parse_invite_token(value):
    """Accept only this bot's deep-link payload shape."""
    value = value.strip()
    if value.startswith("join_"):
        payload = value
    else:
        try:
            parsed = urlsplit(value)
            if parsed.scheme not in ("http", "https") or parsed.hostname not in ("t.me", "telegram.me"):
                return None
            payload = parse_qs(parsed.query).get("start", [""])[0]
        except ValueError:
            return None
    token = payload[5:] if payload.startswith("join_") else ""
    return token if len(token) == 24 and all(c.isalnum() or c in "_-" for c in token) else None


def invite_url(username, token):
    return f"https://t.me/{username}?start=join_{token}"


def person_label(lang, person):
    user_id, username, first_name, nickname, ready = person
    real = "@" + username if username else f"{first_name or user_id} · ID {user_id}"
    return t(lang, "roster_line",
             status=("✅ " + t(lang, "ready_label")) if ready else ("⏳ " + t(lang, "pending_label")),
             nick=html.escape(nickname or first_name or real),
             telegram=html.escape(real))


def chat_sender_label(person):
    user_id, username, first_name, nickname, _ = person
    real = "@" + username if username else f"{first_name or user_id} · ID {user_id}"
    display = nickname or first_name or real
    return f"<b>{html.escape(display)}</b> · Telegram: {html.escape(real)}"


async def relay_chat_message(update, context, group_id, direction, message):
    """Relay within one assigned room, revealing only the recipient to Santa."""
    game = member_game(update.effective_user.id, group_id)
    if not game or not game[4] or not game[6]:
        return "assignment_wait"
    if not message or len(message) > 2000:
        return "too_long"
    lang = game[3]
    title = html.escape(await game_title(context, group_id))
    if direction == "message":
        santa = db.get_secret_santa_for_user(group_id, update.effective_user.id)
        if not santa:
            return "message_error"
        person = next((p for p in db.get_room_participants(group_id)
                       if p[0] == update.effective_user.id), None)
        if not person:
            return "message_error"
        target_id = santa[0]
        text = t(lang, "message_notice", title=title, person=chat_sender_label(person),
                 message=html.escape(message))
        reply_key, reply_action = "message_recipient_button", "message_recipient"
        success_key = "message_sent"
    elif direction == "message_recipient":
        assignment = db.get_assignment(group_id, update.effective_user.id)
        if not assignment:
            return "message_error"
        target_id = assignment[0]
        text = t(lang, "message_recipient_notice", title=title, message=html.escape(message))
        reply_key, reply_action = "message_button", "message"
        success_key = "message_recipient_sent"
    else:
        return "message_error"
    try:
        await context.bot.send_message(
            target_id, text, parse_mode=ParseMode.HTML,
            reply_markup=markup([[button(lang, reply_key, f"ui:{reply_action}:{group_id}")]]),
        )
    except Exception as exc:
        logger.warning("Could not relay chat message in room %s: %s", group_id, exc)
        return "message_error"
    return success_key


async def room_roster(update, context, group_id):
    lang = private_lang(context) if update.effective_chat.type == "private" else get_lang(group_id)
    if update.effective_chat.type == "private" and not member_game(update.effective_user.id, group_id):
        await private_home(update, context, t(lang, "not_member"))
        return
    people = db.get_room_participants(group_id)
    names = "\n".join(f"{i}. {person_label(lang, person)}" for i, person in enumerate(people[:50], 1))
    if len(people) > 50:
        names += f"\n… +{len(people) - 50}"
    back = f"ui:game:{group_id}" if update.effective_chat.type == "private" else "ui:group"
    await render(update, t(lang, "roster", count=len(people), names=names or t(lang, "no_roster")),
                 [[button(lang, "back_button", back)]])


async def create_room_prompt(update, context):
    lang = private_lang(context)
    context.user_data["pending_input"] = ("create_room", 0)
    await render(update, t(lang, "create_prompt"), [[button(lang, "cancel_button", "ui:home")]])


async def room_invite_panel(update, context, group_id):
    lang = private_lang(context)
    meta = db.get_room_meta(group_id)
    if not meta or not meta[1] or meta[2] != update.effective_user.id:
        await game_card(update, context, group_id, t(lang, "room_owner_only"))
        return
    token = db.get_invite_token(group_id)
    if not token:
        await game_card(update, context, group_id, t(lang, "invite_error"))
        return
    username = (await context.bot.get_me()).username
    link = invite_url(username, token)
    rows = [[button(lang, "share_button", url="https://t.me/share/url?url=" + quote(link, safe=""))],
            [button(lang, "rotate_button", f"ui:room_rotate_confirm:{group_id}")],
            [button(lang, "back_button", f"ui:game:{group_id}")]]
    await render(update, t(lang, "invite", title=html.escape(meta[0] or str(group_id)),
                           link=html.escape(link)), rows)


async def notify_ready(context, group_id, joining_user_id, lang):
    people = db.get_room_participants(group_id)
    joining = next((person for person in people if person[0] == joining_user_id), None)
    if not joining:
        return
    title = html.escape(await game_title(context, group_id))
    label = person_label(lang, joining)
    for user_id, _, _, _, _ in people:
        if user_id == joining_user_id:
            continue
        try:
            await context.bot.send_message(
                user_id, t(lang, "ready_notice", person=label, title=title),
                parse_mode=ParseMode.HTML,
                reply_markup=markup([[button(lang, "room_participants_button", f"ui:room_roster:{group_id}")]]),
            )
        except Exception as exc:
            logger.warning("Could not notify participant %s in room %s: %s", user_id, group_id, exc)


async def notify_draw(context, group_id, lang):
    title = html.escape(await game_title(context, group_id))
    for user_id, _, _, _ in db.get_ready_participants(group_id):
        try:
            await context.bot.send_message(
                user_id, t(lang, "draw_notice", title=title), parse_mode=ParseMode.HTML,
                reply_markup=markup([[button(lang, "result_button", f"ui:result:{group_id}")]]),
            )
        except Exception as exc:
            logger.warning("Could not send draw notice to %s in room %s: %s", user_id, group_id, exc)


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
    token = parse_invite_token(payload)
    if not token:
        await private_home(update, context, t(private_lang(context), "join_invalid"))
        return
    await enter_room_token(update, context, token)


async def enter_room_token(update, context, token):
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


async def handle_keyboard_text(update, context):
    """Route native reply-keyboard labels to the same actions as inline buttons."""
    lang = private_lang(context)
    value = update.effective_message.text.strip()
    action = next((key for key in ("kb_create", "kb_join", "kb_games", "kb_roster", "kb_wish",
                                   "kb_nick", "kb_ready", "kb_result", "kb_invite", "kb_language",
                                   "kb_message_santa", "kb_message_recipient")
                   if value == t(lang, key)), None)
    if not action:
        return False
    context.user_data.pop("pending_input", None)
    group_id = context.user_data.get("active_room")
    if action == "kb_create":
        await create_room_prompt(update, context)
    elif action == "kb_join":
        context.user_data["pending_input"] = ("join_link", 0)
        await render(update, t(lang, "join_link_prompt"), [[button(lang, "cancel_button", "ui:home")]])
    elif action == "kb_games":
        await games_menu(update, context)
    elif action == "kb_language":
        context.user_data["menu_lang"] = "en" if lang == "ru" else "ru"
        context.user_data.pop("keyboard_signature", None)
        if group_id and member_game(update.effective_user.id, group_id):
            await game_card(update, context, group_id)
        else:
            await private_home(update, context)
    elif not group_id or not member_game(update.effective_user.id, group_id):
        await games_menu(update, context)
    elif action == "kb_roster":
        await room_roster(update, context, group_id)
    elif action == "kb_ready":
        await private_ui_callback(update, context, f"ui:ready:{group_id}")
    elif action == "kb_result":
        await result_card(update, context, group_id)
    elif action == "kb_invite":
        await room_invite_panel(update, context, group_id)
    elif action in ("kb_message_santa", "kb_message_recipient"):
        direction = "message" if action == "kb_message_santa" else "message_recipient"
        await private_ui_callback(update, context, f"ui:{direction}:{group_id}")
    else:
        await private_ui_callback(update, context, f"ui:{'wish' if action == 'kb_wish' else 'nick'}:{group_id}")
    return True


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("pending_input", None)
    if update.effective_chat.type == "private":
        await private_home(update, context)
    else:
        await group_panel(update, context)


async def private_ui_callback(update, context, data):
    lang = private_lang(context)
    if data == "ui:language":
        context.user_data.pop("pending_input", None)
        context.user_data["menu_lang"] = "en" if lang == "ru" else "ru"
        await private_home(update, context)
        return
    if data in ("ui:home", "ui:cancel"):
        context.user_data.pop("pending_input", None)
        await private_home(update, context)
        return
    if data == "ui:games":
        context.user_data.pop("pending_input", None)
        await games_menu(update, context)
        return
    if data == "ui:help":
        context.user_data.pop("pending_input", None)
        await render(update, t(lang, "help"), [[button(lang, "back_button", "ui:home")]])
        return
    if data == "ui:create_room":
        await create_room_prompt(update, context)
        return

    parts = data.split(":")
    if len(parts) != 3:
        return
    _, action, room_text = parts
    try:
        group_id = int(room_text)
    except ValueError:
        return
    game = member_game(update.effective_user.id, group_id)
    if not game:
        await private_home(update, context, t(lang, "not_member"))
        return
    if action == "game":
        context.user_data.pop("pending_input", None)
        await game_card(update, context, group_id)
    elif action == "result":
        context.user_data.pop("pending_input", None)
        await result_card(update, context, group_id)
    elif action == "room_roster":
        context.user_data.pop("pending_input", None)
        await room_roster(update, context, group_id)
    elif action == "skipwish":
        await game_card(update, context, group_id, t(lang, "skip_notice"))
    elif action == "ready":
        status = db.mark_ready(group_id, update.effective_user.id)
        note = t(lang, "ready_saved" if status == "ready" else "ready_" + status)
        await game_card(update, context, group_id, note)
        if status == "ready":
            await notify_ready(context, group_id, update.effective_user.id, game[3])
    elif action in ("wish", "nick", "message", "message_recipient", "date", "price"):
        if action in ("message", "message_recipient") and (not game[4] or not game[6]):
            await game_card(update, context, group_id, t(lang, "assignment_wait"))
            return
        if action in ("date", "price"):
            meta = db.get_room_meta(group_id)
            if not meta or not meta[1] or meta[2] != update.effective_user.id:
                await game_card(update, context, group_id, t(lang, "room_owner_only"))
                return
        context.user_data["pending_input"] = (action, group_id)
        await render(update, t(lang, action + "_prompt"),
                     [[button(lang, "cancel_button", f"ui:game:{group_id}")]])
    elif action.startswith("room_"):
        meta = db.get_room_meta(group_id)
        if not meta or not meta[1] or meta[2] != update.effective_user.id:
            await game_card(update, context, group_id, t(lang, "room_owner_only"))
            return
        if action == "room_invite":
            await room_invite_panel(update, context, group_id)
        elif action == "room_rotate_confirm":
            await render(update, t(lang, "rotate_confirm"),
                         [[button(lang, "confirm_button", f"ui:room_rotate:{group_id}")],
                          [button(lang, "back_button", f"ui:room_invite:{group_id}")]])
        elif action == "room_rotate":
            if db.rotate_invite_token(group_id):
                await room_invite_panel(update, context, group_id)
            else:
                await game_card(update, context, group_id, t(lang, "invite_error"))
        elif action in ("room_draw", "room_draw_confirm"):
            if db.is_group_assigned(group_id):
                await game_card(update, context, group_id, t(lang, "draw_done"))
                return
            count = len(db.get_ready_participants(group_id))
            if count < 2:
                await game_card(update, context, group_id, t(lang, "draw_few"))
                return
            if action == "room_draw":
                await render(update, t(lang, "draw_confirm", count=count),
                             [[button(lang, "draw_button", f"ui:room_draw_confirm:{group_id}")],
                              [button(lang, "back_button", f"ui:game:{group_id}")]])
            elif db.assign_secret_santas(group_id):
                await game_card(update, context, group_id, t(lang, "draw_done"))
                await notify_draw(context, group_id, game[3])
            else:
                await game_card(update, context, group_id, t(lang, "draw_error"))


async def ui_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    chat = update.effective_chat
    if chat.type == "private":
        await private_ui_callback(update, context, data)
        return
    if not data.startswith("ui:"):
        return
    lang = get_lang(chat.id)
    if data == "ui:group":
        await group_panel(update, context)
    elif data == "ui:invite":
        await invite_panel(update, context)
    elif data == "ui:roster":
        await room_roster(update, context, chat.id)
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
            count = len(db.get_ready_participants(chat.id))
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
    if update.effective_chat.type != "private":
        return
    if await handle_keyboard_text(update, context):
        return
    pending = context.user_data.get("pending_input")
    if not pending:
        return
    action, group_id = pending
    lang = private_lang(context)
    value = update.effective_message.text.strip()
    if action == "create_room":
        title = " ".join(value.split())
        if not 2 <= len(title) <= 60:
            await update.effective_message.reply_text(t(lang, "room_name_invalid"))
            return
        group_id = db.create_private_room(update.effective_user.id,
                                          update.effective_user.username,
                                          update.effective_user.first_name, title)
        if not group_id:
            await update.effective_message.reply_text(t(lang, "create_error"))
            return
        context.user_data.pop("pending_input", None)
        await game_card(update, context, group_id, t(lang, "room_created"))
        return
    if action == "join_link":
        token = parse_invite_token(value)
        if not token:
            await update.effective_message.reply_text(t(lang, "join_invalid"))
            return
        context.user_data.pop("pending_input", None)
        await enter_room_token(update, context, token)
        return
    game = member_game(update.effective_user.id, group_id)
    if not game:
        context.user_data.pop("pending_input", None)
        await private_home(update, context, t(lang, "not_member"))
        return
    if action in ("date", "price"):
        meta = db.get_room_meta(group_id)
        if not meta or not meta[1] or meta[2] != update.effective_user.id:
            context.user_data.pop("pending_input", None)
            await game_card(update, context, group_id, t(lang, "room_owner_only"))
            return
    if action == "nick":
        nickname = " ".join(value.split())
        if not 1 <= len(nickname) <= 40:
            await update.effective_message.reply_text(t(lang, "nick_invalid"))
            return
        if not db.set_nickname(group_id, update.effective_user.id, nickname):
            await update.effective_message.reply_text(t(lang, "join_error"))
            return
        note = t(lang, "nick_saved")
    elif action == "date":
        try:
            if len(value) != 10 or datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d") != value:
                raise ValueError
        except ValueError:
            await update.effective_message.reply_text(t(lang, "date_invalid"))
            return
        if not db.update_group_settings(group_id, event_date=value):
            await update.effective_message.reply_text(t(lang, "join_error"))
            return
        note = t(lang, "settings_saved")
    elif action == "price":
        try:
            price = float(value.replace(",", "."))
            if not 0 < price <= 1_000_000_000:
                raise ValueError
        except ValueError:
            await update.effective_message.reply_text(t(lang, "price_invalid"))
            return
        if not db.update_group_settings(group_id, max_price=price):
            await update.effective_message.reply_text(t(lang, "join_error"))
            return
        note = t(lang, "settings_saved")
    elif not value or len(value) > (1000 if action == "wish" else 2000):
        await update.effective_message.reply_text(t(lang, "too_long"))
        return
    elif action == "wish":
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
        note = t(lang, "wish_saved") + "\n" + wish_compliment(context, lang)
    elif action in ("message", "message_recipient"):
        result = await relay_chat_message(update, context, group_id, action, value)
        if result not in ("message_sent", "message_recipient_sent"):
            await update.effective_message.reply_text(t(lang, result))
            return
        note = t(lang, result)
    else:
        context.user_data.pop("pending_input", None)
        return
    context.user_data.pop("pending_input", None)
    await game_card(update, context, group_id, note)
