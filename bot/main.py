"""
Secret Santa Telegram Bot
Main application entry point
"""
import logging
import asyncio
from contextlib import suppress
from telegram import Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes, MessageHandler, filters

from bot.config import get_bot_token, get_bot_admin_id
from bot.utils import db
from bot.handlers.single_game_handlers import (
    start, help_command, menu_command, invite_command, cancel_command,
    setup, set_date, set_price, assign, lang_command, join,
    participants, info, my_assignment, chat_command, oracle_command, rps_command, wish,
    ui_callback, private_text, reminder_loop, chat_delivery_loop, rps_loop,
    draw_notification_loop, broadcast_loop, wish_change_notice_loop,
    deadline_command, exclude_command,
)

# Enable logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Suppress verbose httpx logs (only show warnings and errors)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


async def start_reminders(application):
    application.bot_data["reminder_task"] = asyncio.create_task(reminder_loop(application))
    application.bot_data["chat_delivery_task"] = asyncio.create_task(chat_delivery_loop(application))
    application.bot_data["rps_task"] = asyncio.create_task(rps_loop(application))
    application.bot_data["draw_notification_task"] = asyncio.create_task(draw_notification_loop(application))
    application.bot_data["broadcast_task"] = asyncio.create_task(broadcast_loop(application))
    application.bot_data["wish_notice_task"] = asyncio.create_task(wish_change_notice_loop(application))


async def stop_reminders(application):
    tasks = [application.bot_data.pop(key, None) for key in
             ("reminder_task", "chat_delivery_task", "rps_task", "draw_notification_task",
              "broadcast_task", "wish_notice_task")]
    for task in tasks:
        if task:
            task.cancel()
    for task in tasks:
        if task:
            with suppress(asyncio.CancelledError):
                await task


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Log errors caused by updates."""
    logger.error("Exception while handling an update:", exc_info=context.error)

    # Try to notify the user about the error
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "❌ Произошла ошибка. Попробуйте позже."
            )
        except Exception:
            # If we can't send a message, just log it
            logger.error("Could not send error message to user")


def main():
    """Start the bot."""
    try:
        token = get_bot_token()
        db.configure_single_game(get_bot_admin_id())
    except ValueError as e:
        logger.error(str(e))
        return

    # Create the Application
    application = (Application.builder().token(token)
                   .post_init(start_reminders).post_shutdown(stop_reminders).build())

    # Register command handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("menu", menu_command))
    application.add_handler(CommandHandler("invite", invite_command))
    application.add_handler(CommandHandler("cancel", cancel_command))
    application.add_handler(CommandHandler("setup", setup))
    application.add_handler(CommandHandler("setdate", set_date))
    application.add_handler(CommandHandler("setprice", set_price))
    application.add_handler(CommandHandler("deadline", deadline_command))
    application.add_handler(CommandHandler("exclude", exclude_command))
    application.add_handler(CommandHandler("join", join))
    application.add_handler(CommandHandler("participants", participants))
    application.add_handler(CommandHandler("info", info))
    application.add_handler(CommandHandler("assign", assign))
    application.add_handler(CommandHandler("myassignment", my_assignment))
    application.add_handler(CommandHandler("lang", lang_command))
    application.add_handler(CommandHandler("wish", wish))
    application.add_handler(CommandHandler("chat", chat_command))
    application.add_handler(CommandHandler("oracle", oracle_command))
    application.add_handler(CommandHandler("rps", rps_command))
    application.add_handler(CallbackQueryHandler(ui_callback, pattern=r"^(ui:|assign_)"))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, private_text))

    # Register error handler
    application.add_error_handler(error_handler)

    # Run the bot
    logger.info("Starting Secret Santa bot...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
