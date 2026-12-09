# Cal AI - Nutrition Tracking Bot

Professional nutrition tracking bot for Telegram with AI-powered food analysis.

## Features

- **100% FREE** - Unlimited messages on Telegram
- **Food Image Analysis** - GPT-4 Vision analyzes photos
- **Meal Tracking** - Automatic calorie and macro logging
- **Daily Progress** - Track towards your goals
- **Professional** - Clean, developer-quality code

---

## Quick Start

### 1. Install Dependencies

```bash
pip3 install -r requirements.txt
```

### 2. Configure Environment

Copy `.env.example` to `.env` and fill in your credentials:
```bash
cp .env.example .env
```

Required variables:
```ini
TELEGRAM_BOT_TOKEN=your_bot_token
OPENAI_API_KEY=your_openai_key
```

See `.env.example` for optional Django, proxy, and Twilio/WhatsApp settings.

### 3. Setup Database

```bash
python3 manage.py migrate
```

### 4. Run Bot

```bash
python3 telegram_bot.py
```

---

## Usage

### On Telegram:

1. Find your bot
2. Send `/start`
3. Complete registration
4. Send food photos or descriptions

### Commands:

- `/start` - Begin or restart
- `/help` - Show help
- `/today` - View daily summary

---

## Project Structure

```
calai/
├── telegram_bot.py       # Main Telegram bot
├── manage.py             # Django management
├── .env                  # Configuration
├── bot/
│   ├── models.py         # Database models
│   ├── openai_service.py # AI integration
│   ├── registration.py   # User onboarding
│   └── admin.py          # Admin interface
└── calai_project/
    ├── settings.py       # Django config
    └── urls.py           # URL routing
```

---

## Tech Stack

- **Python 3.9+**
- **Django 4.2** - Backend framework
- **python-telegram-bot** - Telegram API
- **OpenAI GPT-4** - AI & vision
- **SQLite/PostgreSQL** - Database

---

## Cost

- **Telegram**: FREE (unlimited)
- **OpenAI API**: ~$10-30/month
- **Hosting**: Optional ($0-7/month)

**Total**: ~$10-30/month

---

## Deployment

See `DEPLOYMENT.md` for production deployment guide.

Quick deploy to Render:
1. Push to GitHub
2. Connect to Render
3. Deploy
4. Add environment variables

---

## Django Admin

Create superuser:
```bash
python3 manage.py createsuperuser
```

Access admin:
```
http://localhost:8000/admin
```

View all users, meals, and chat history.

---

## Development

All code follows Django best practices:
- Proper ORM usage
- Clean separation of concerns
- Professional message formatting
- Async/sync handling

---

## License

MIT

---

**Built with Django + Telegram + OpenAI**
