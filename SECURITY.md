# Security Policy

## Environment & Secrets

- Never commit `.env` files, API keys (`OPENAI_API_KEY`, `TELEGRAM_BOT_TOKEN`), or Twilio credentials (`TWILIO_AUTH_TOKEN`, `TWILIO_ACCOUNT_SID`).
- Use `.env` locally and configure environment variables in your hosting provider (e.g., Render) for production.

## Webhook & Input Validation

- Keep `DEBUG=False` in production.
- Ensure `SKIP_TWILIO_SIGNATURE_CHECK` is disabled (`False`) in production so `bot/security.py` enforces Twilio request signature validation.
- Report security issues privately to the repository maintainer before opening a public issue.
