# Contributing to Cal AI Nutrition Bot

Thank you for contributing! Please use the clean Branch + PR workflow:

1. Create a new branch from `main`:
   ```bash
   git checkout main
   git pull origin main
   git checkout -b feat/your-feature-name
   ```
2. Make focused, tested changes.
3. Run tests before pushing:
   ```bash
   python3 manage.py test bot
   ```
4. Commit with clear messages (e.g. `feat: ...`, `fix: ...`, `docs: ...`, `test: ...`).
5. Push your branch and open a Pull Request against `main`.
