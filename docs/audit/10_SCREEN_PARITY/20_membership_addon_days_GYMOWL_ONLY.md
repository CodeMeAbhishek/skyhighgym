# 20 — Membership Add-On Days (GymOWl ONLY)

Date: 2026-11-26  
Scope: live UI only on `https://admin.gymowl.in` (no submit).  
Member: Bhavin Desai (`id=842372`), Active Membership `1412005` (GYM WORKOUT, end 23 Dec 2026, **Add On Days = 0**).

## Entry

| Path | Detail |
|------|--------|
| Active Membership row `more_vert` | **Add-On Days** (button; also Edit / Delete / Transfer / Freeze / Upgrade / Renew / Resale / Print ID Card) |
| UI | Modal overlay on memberships page (bundle `AddonDaysModal-*.js`) — no separate GET route |
| Submit API | `POST membership/addon-date-days` (not exercised) |
| Remove API | `POST membership/remove-addon-days` + `RemoveAddonDaysModal-*.js` (not opened; row currently has 0 add-on days) |
| Permission token | `addondays` seen in guard list |

## Active row columns (context)

Membership ID | Name | Duration | Sessions | Start Date | End Date | **Add On Days** | **Add On Days Remark** | Assigned Trainer | Status  

Observed: Add On Days `0`, remark empty.

## Modal fields (opened; Cancel/Escape — no Submit)

| Control | Name / notes |
|---------|----------------|
| Add on Days* | `input[name=add_on_days]` text |
| Remark | `input[name=add_on_days_remark]` text |
| Unit | radios `addOn_days_type`: **1 = Days**, **2 = Months** (labels Days / Months) |
| Attribution | Read-only **Add on By: {staff name}** (AJAY PATHAK) |
| Actions | Cancel, Submit |

## Behaviour (from catalog / business docs + UI; submit not run)

- Extends membership end date by complimentary days/months **without a payment/invoice**
- Stored as `add_on_days` (+ remark) on membership payload
- Separate remove flow exists when add-ons present

## Safety

No Add-On Submit, no remove-addon, no save/delete/SMS, no live device commands.
