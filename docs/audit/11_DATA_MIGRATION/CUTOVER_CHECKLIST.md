# Production cutover checklist

1. Announce GymOWl write freeze to staff.
2. Final Lane A CDP delta extract (members/payments/enquiries since last RUN).
3. Final Lane B OTP exports if counts drifted; copy into new `RUN_* /exports/`.
4. Backup production SHG DB.
5. `reset_gymowl_staging --yes --backup` (or production-equivalent wipe preserving logins).
6. `import_gymowl_run --run RUN_* --dry-run` then `--commit`.
7. `reconcile_gymowl_run --run RUN_*`.
8. UI smoke: member detail, invoice print, renew/resale, enquiry list, payments hub.
9. Point staff to SHG; GymOWl read-only archive.
10. New sales use SHG invoice/reg allocators only.
