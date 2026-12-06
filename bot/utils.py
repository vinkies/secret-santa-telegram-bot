"""
Utility functions for Secret Santa Bot
"""
from bot.database import Database
from bot.broadcasts import BroadcastStore
from bot.rps import RpsStore

# Initialize database
db = Database()
rps = RpsStore(db)
broadcasts = BroadcastStore(db)
