"""Help command for the button-based interface."""
from telegram import Update
from telegram.ext import ContextTypes

from bot.handlers.menu_handlers import button, private_lang, render, group_panel, t


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show the short help card or the group menu."""
    if update.effective_chat.type == "private":
        context.user_data.pop("pending_input", None)
        lang = private_lang(context)
        await render(update, t(lang, "help"), [[button(lang, "back_button", "ui:home")]])
    else:
        await group_panel(update, context)
