# Skyhigh Gym & Fitness

Gym management software (desk EXE + optional web) for Skyhigh Gym & Fitness (SHG).

Website: https://skyhighgym.fitness/

## Agent / test safety

Automated tests and AI agents must **not** email, SMS, or WhatsApp the gym owners (or live members). See `CLAUDE.md` Dev rules and `.cursor/rules/no-owner-notify-in-tests.mdc`. `manage.py test` forces locmem email and disables WhatsApp/TextBee.
