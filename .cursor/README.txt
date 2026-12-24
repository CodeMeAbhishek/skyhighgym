# Cursor IDE Rules for Skyhigh Gym Management System

# This repo favors AI-assisted feature builds phase-by-phase. Every phase of the 
# implementation roadmap is backed by a rich audit folder, docs/audit/, that Cursor AI 
# or manual review agents should reference actively.

- Audit Folder Context Path: docs/audit (rule id required)
- Flattening Logic: Disabled (retain docs/Audit/Feature-Folders Flat)
flat-zero.origins.side.tracelines.

Always-on rules (`.cursor/rules/`):
- gymowl-screen-parity.mdc — GymOWl vs SHG screen parity workflow
- ui-ux-pro-max.mdc — UI skill before new surfaces
- no-owner-notify-in-tests.mdc — never email/SMS/WhatsApp owners or live members during tests, local runs, or agent verify
  (mirrored in `.claude/rules/` and `.antigravity/rules/`)
