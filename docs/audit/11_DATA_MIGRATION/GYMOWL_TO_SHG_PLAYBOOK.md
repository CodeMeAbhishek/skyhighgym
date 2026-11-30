# GymOWl → SHG migration playbook

Shapes/counts only — no PII rows, cookies, or tokens.

## Lanes

| Lane | Source | Notes |
|------|--------|-------|
| A | CDP GET JSON on `admin.gymowl.in` | Mandatory; IDs + detail |
| B | OTP XLS under `reports/` → `RUN_*/exports/` | Bulk truth / fill gaps |

## Commands

```bash
# 0) Init run meta (after copying reports/*.xlsx into RUN_*/exports/)
py -3 manage.py extract_gymowl_cdp --run RUN_<ts> --init-only

# Normalize + validate exports (and any raw JSON already scraped)
py -3 manage.py import_gymowl_run --run RUN_<ts> --dry-run

# Wipe test data (keeps auth users)
py -3 manage.py reset_gymowl_staging --yes --backup

# Commit import
py -3 manage.py import_gymowl_run --run RUN_<ts> --commit --skip-normalize

# Reconcile
py -3 manage.py reconcile_gymowl_run --run RUN_<ts>
```

## Insert order

Settings/packages → employees/devices → members → memberships → payments → leads/follow-ups → expenses → series bump.

Members get **Reg No** from SHG series `A` (`allocate_reg_no`) and **Client ID / Door PIN** from 10-digit phone (GymOWl Client Id). Never invent `GYM#####`.

After a legacy import that used `GYM…` regs:

```bash
py -3 manage.py fix_gymowl_reg_and_client_id
```

## Safety

- GET-only scrape; no GymOWl save/delete/SMS/device enroll.
- Human OTP only for gated exports.
- `artifacts/` and `reports/` are gitignored.

## Cutover checklist

See `CUTOVER_CHECKLIST.md` in this folder.
