# Membership end date

As of 2026-12-12, a new membership end date is the last day the member can use the plan.

The software used to set the end date to the same calendar date in the next period. A 1-month plan starting 15-01-2026 ended on 15-02-2026. It now ends one day earlier: 14-02-2026.

| Plan | Start | End date |
| --- | --- | --- |
| 1 day | 15-01-2026 | 15-01-2026 |
| 7 days | 15-01-2026 | 21-01-2026 |
| 4 weeks | 15-01-2026 | 11-02-2026 |
| 1 month | 15-01-2026 | 14-02-2026 |
| 3 months | 27-11-2026 | 26-02-2027 |
| 1 year | 15-01-2026 | 14-01-2027 |

Add-on days are added after that end date. A 1-month plan starting 15-01-2026 with 5 add-on days ends on 19-02-2026.

This applies to new member sales, renewals and upgrades. Imported memberships keep the end date stored on them.

On 2026-12-12, 19 memberships sold in SHG (not imported) still had the old same-date end. Each of those end dates was moved one day earlier, the matching invoice line was updated, and the pending door-expiry block was moved to the day after the new end date. Each change is in the audit log.

On 2026-12-21, after the inclusive formula was wired into `compute_end_date`, another 40 SHG-sold same-day ends were corrected the same way (including memberships sold after the Dec-12 pass while the backend still used the old anniversary rule).

The new-member, renewal and edit-membership forms show the same date as soon as the start date or package changes.

Code: `members/utils/membership_dates.py`, used by `MembershipPackage.compute_end_date`. Tests: `members/tests/test_inclusive_end_date.py`.

Due SMS still go 15, 7 and 1 day before the stored `end_date`. Door expiry blocks still run the day after `end_date`.
