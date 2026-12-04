# Secret Santa Telegram Bot

A Telegram bot for organizing Secret Santa gift exchanges with your friends and family.

## Features

- Create Secret Santa groups in Telegram
- Set event date and maximum gift price
- Easy participant management via private bot invite links
- Private bot invite links: participants can join without entering the group chat
- Button menus for games, wishes, results, invitations, and the draw
- Random Secret Santa assignment ensuring no one gets themselves
- Private DM notifications with assignments
- Admin-controlled assignment process
- Anonymous messaging with your Secret Santa
- Multi-language support (English & Russian)
- Production-ready with PostgreSQL database
- Connection pooling for better performance
- Docker deployment with health checks

## Quick Start

### Docker Deployment (Recommended)

```bash
# 1. Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# 2. Clone and configure
git clone <repository-url> secret-santa-bot
cd secret-santa-bot
cp .env.example .env
nano .env  # Add your BOT_TOKEN

# 3. Start the bot
docker compose up -d

# 4. Check logs
docker compose logs -f bot
```

**📖 See [UBUNTU_SETUP.md](UBUNTU_SETUP.md) for detailed Ubuntu deployment instructions.**

---

## Setup

### Prerequisites

- Python 3.13 or higher
- [uv](https://github.com/astral-sh/uv) package manager
- PostgreSQL 12 or higher
- A Telegram Bot Token from [@BotFather](https://t.me/botfather)

### Installation

1. Clone this repository or navigate to the project directory

2. Install dependencies using uv:
```bash
uv sync
```

3. Set up PostgreSQL database and create a `.env` file:
```bash
cp .env.example .env
```

4. Edit `.env` and configure your settings:
```
BOT_TOKEN=your_actual_bot_token_here
DATABASE_URL=postgresql://user:password@localhost:5432/secretsanta
```

### Getting a Bot Token

1. Open Telegram and search for [@BotFather](https://t.me/botfather)
2. Send `/newbot` command
3. Follow the instructions to choose a name and username for your bot
4. Copy the token provided by BotFather
5. Paste it in your `.env` file

## Running the Bot

### Local Development

Start the bot using uv:

```bash
uv run run.py
```

Or with Python directly:

```bash
python run.py
```

The bot will start and begin polling for messages.

### Docker Deployment (Recommended for Production)

The easiest way to deploy the bot is using Docker Compose, which includes PostgreSQL.

**📚 For Ubuntu Server deployment, see [UBUNTU_SETUP.md](UBUNTU_SETUP.md) for a complete step-by-step guide.**

#### Prerequisites

- Docker and Docker Compose installed
- A Telegram Bot Token from [@BotFather](https://t.me/botfather)

#### Quick Start

1. Create a `.env` file from the example:
```bash
cp .env.example .env
```

2. Edit `.env` and configure your settings:
```bash
# Required: Your Telegram Bot Token
BOT_TOKEN=your_actual_bot_token_here

# Optional: PostgreSQL credentials (defaults are fine for development)
POSTGRES_USER=secretsanta
POSTGRES_PASSWORD=your_secure_password_here
POSTGRES_DB=secretsanta
```

3. Build and start the services:
```bash
docker compose up -d
```

This will start:
- **PostgreSQL database** with automatic health checks
- **Secret Santa bot** with connection pooling

4. View logs:
```bash
# All services
docker compose logs -f

# Bot only
docker compose logs -f bot

# Database only
docker compose logs -f db
```

5. Stop the services:
```bash
docker compose down
```

6. Stop and remove all data (⚠️ destructive):
```bash
docker compose down -v
```

#### Production Deployment

For production, make sure to:

1. **Use strong passwords** in your `.env` file
2. **Backup the database** regularly:
```bash
docker compose exec db pg_dump -U secretsanta secretsanta > backup.sql
```
3. **Restore from backup**:
```bash
docker compose exec -T db psql -U secretsanta secretsanta < backup.sql
```
4. **Monitor logs** for errors
5. **Set proper resource limits** in `docker-compose.yml` if needed

The PostgreSQL data is persisted in a Docker volume named `postgres-data`, ensuring your Secret Santa assignments survive container restarts.

---

## Usage

### Setting Up a Secret Santa Group

1. Add the bot to a Telegram group
2. An admin uses `/setup` to initialize Secret Santa
3. Open `/menu` or `/invite` in the group and share the bot link
4. Set the event date with `/setdate YYYY-MM-DD` and the gift budget with `/setprice AMOUNT`

The invite link looks like `https://t.me/<bot_username>?start=join_<random_token>`. Each group has a stable, random link. An admin can replace it from the invite screen; the previous link then stops working. A person with the link can join the game, so share it only with intended participants.

### Joining as a Participant

1. Open the bot link and press **Start**
2. The bot enrolls you and opens your game card; you do not need to join the group chat
3. Use **Wish** to write a private gift wish
4. Use **My games** to switch between games

The old `/join` group command also works. It gives participants a button to open the bot privately.

### Assigning Secret Santas

1. Admin opens `/menu` in the group and taps **Draw** after everyone has joined
2. Confirm the draw
3. Each participant receives a private DM with their assignment
4. Participants can revisit the result and send an anonymous message using buttons in that game card

The bot still supports `/assign` and the existing commands. In the new button menu, wishes and anonymous messages are scoped to the selected game.

## Commands

**Group Commands:**
- `/setup` - Initialize Secret Santa (admin only)
- `/menu` - Open the group dashboard
- `/invite` - Show the bot invite link (admin only)
- `/setdate YYYY-MM-DD` - Set event date (admin only)
- `/setprice <amount>` - Set max gift price (admin only)
- `/join` - Join the Secret Santa
- `/participants` - View all participants
- `/info` - View group settings
- `/assign` - Assign Secret Santas with confirmation button (admin only)
- `/lang <code>` - Change language (en/ru) (admin only)

**Private Commands:**
- `/start` - Get bot information
- `/menu` - Open the private game menu
- `/cancel` - Cancel a wish or message prompt
- `/myassignment` - View your assignment (received after admin assigns)
- `/chat <message>` - Send anonymous message to your Secret Santa

## Anonymous Messaging

After Secret Santas are assigned, participants can communicate anonymously with their Secret Santa:

1. **To send a message:** Open a private chat with the bot and use `/chat <your message>`
   - Example: `/chat Do you have any preferences for the gift?`

2. **Your Secret Santa receives:** An anonymous message saying it's from their Secret Santa recipient

3. **Privacy:** Messages are completely anonymous - your Secret Santa won't see your name

4. **Multiple groups:** If you're in multiple Secret Santa groups, messages will be sent to all your Secret Santas

**Example conversation:**
- You send: `/chat I love mystery novels!`
- Your Secret Santa receives: "📨 Anonymous message from your Secret Santa recipient: I love mystery novels!"

## Language Support

The bot supports multiple languages:
- **Russian** (default)
- **English**

To change the language in your group:
1. Use `/lang en` to switch to English
2. Use `/lang ru` to switch to Russian

Only admins can change the language. All messages, including assignments and notifications, will be in the selected language.

## How It Works

1. When the admin clicks "Assign Secret Santas", the bot randomly assigns each participant to another
2. The algorithm ensures:
   - No one is assigned to themselves
   - Everyone gives and receives a gift
   - Assignments are completely random
3. Each participant receives a private DM with:
   - Who they are Secret Santa for
   - Event date (if set)
   - Maximum gift price (if set)
4. Participants can send anonymous messages to their Secret Santa using `/chat`
5. Only the bot knows all the assignments - they remain secret!

---

## Project Structure

```
secret-santa-telegram-bot/
├── bot/
│   ├── handlers/
│   │   ├── admin_handlers.py       # Admin commands (setup, assign, etc.)
│   │   ├── participant_handlers.py # User commands (join, chat, etc.)
│   │   └── base_handlers.py        # Basic commands (start, help)
│   ├── main.py                     # Bot application setup
│   ├── database.py                 # PostgreSQL database operations
│   ├── translations.py             # Multi-language support
│   ├── config.py                   # Configuration management
│   └── utils.py                    # Utility functions
├── run.py                          # Entry point
├── .env                            # Environment variables (not in git)
├── .env.example                    # Example environment file
├── Dockerfile                      # Docker image configuration
├── docker-compose.yml              # Docker Compose setup
├── pyproject.toml                  # Project dependencies
├── CHANGELOG.md                    # Version history
├── DEPLOYMENT.md                   # Production deployment guide
├── UBUNTU_SETUP.md                 # Ubuntu server setup guide
└── README.md                       # This file
```

## Database

The bot uses PostgreSQL to store:
- Group information (admin, event date, max price, language preference)
- Participants (user ID, username, name)
- Secret Santa assignments

### Database Features

- **Connection pooling** for better performance (2-10 concurrent connections)
- **Automatic schema initialization** on first run
- **Foreign key constraints** to maintain data integrity
- **Transaction support** for reliable data operations
- **Indexed queries** for fast lookups

## Privacy & Security

- **Admin controls**: Only group admins can create groups and assign Secret Santas
- **Secure storage**: Assignments are stored in a PostgreSQL database with proper authentication
- **Private notifications**: Each user receives their assignment via private DM
- **Data isolation**: Users can only see their own assignment, not others
- **Non-root containers**: Bot runs as a non-privileged user in Docker
- **Network isolation**: Database is not exposed outside the Docker network
- **Connection security**: Database credentials are managed via environment variables

---

## Troubleshooting

### Bot doesn't respond

- Check that the bot token is correct in `.env`
- Ensure the bot is running (`docker compose logs -f bot` for Docker)
- Verify the bot is added to the group
- Check database connectivity (see below)

### Database connection errors

- Verify PostgreSQL is running: `docker compose ps`
- Check database credentials in `.env`
- Ensure `DATABASE_URL` is properly formatted
- Wait for PostgreSQL health check to pass (10-20 seconds on first start)
- Check logs: `docker compose logs -f db`

### Can't create a bot invite link

- Run `/setup` in the group first
- Run `/invite` as a group admin
- Make sure the bot has a Telegram username
- The group must be a regular group (not a channel)

### Participants don't receive DMs

- Users must have started a conversation with the bot first
- Tell participants to search for your bot and click "Start" before assignments

### Performance issues

- Check connection pool settings in `bot/database.py`
- Monitor database performance: `docker stats secret-santa-db`
- Increase pool size if needed for high-traffic groups

---

## Documentation

- **[UBUNTU_SETUP.md](UBUNTU_SETUP.md)** - Complete Ubuntu server deployment guide
- **[DEPLOYMENT.md](DEPLOYMENT.md)** - Advanced production deployment guide
- **[CHANGELOG.md](CHANGELOG.md)** - Version history and release notes

## License

MIT License - feel free to modify and use for your Secret Santa events!
