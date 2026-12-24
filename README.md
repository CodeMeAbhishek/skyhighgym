# Skyhigh Gym & Fitness

Gym management software (desk EXE + optional web) for Skyhigh Gym & Fitness (SHG).

Website: https://skyhighgym.fitness/

## Agent / test safety

Automated tests and AI agents must **not** email, SMS, or WhatsApp the gym owners (or live members). See `CLAUDE.md` Dev rules and `.cursor/rules/no-owner-notify-in-tests.mdc`. `manage.py test` forces locmem email and disables WhatsApp/TextBee. Local `runserver`, SQLite, and desk login are not safe by default: force `SMS_LIVE=False` and disable TextBee before any local sign-in, or the desk daily job can text real members.
