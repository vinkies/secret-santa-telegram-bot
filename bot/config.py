"""
Configuration module for Secret Santa Bot
"""
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


def get_bot_token() -> str:
    """Get bot token from environment variables"""
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise ValueError("BOT_TOKEN not found in environment variables!")
    return token


def get_bot_admin_id() -> int:
    """The only user allowed to change game settings or run the draw."""
    raw = os.getenv("BOT_ADMIN_ID", "")
    if not raw.isdigit() or int(raw) <= 0:
        raise ValueError("BOT_ADMIN_ID must be a positive Telegram user ID")
    return int(raw)
