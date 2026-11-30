# Screen 31 — Gym Details — GymOWl ONLY

| Field | Value |
|-------|-------|
| App | GymOWl |
| Paths | `/gym/details` (view), `/gym/edit-details` (edit form, GET only) |
| Explored | 2026-11-27 |
| Side | **GymOWl only** |
| Evidence | Live CDP on logged-in `admin.gymowl.in` target (Page.navigate + DOM scrape). No Submit / Save. |
| Safety | Edit form opened read-only for field schema; returned to `/gym/details` without POST. |

## Entry

| Control | Location |
|---------|----------|
| Sidebar **Setting → Gym Details** | Icon `info`; sibling of Biometric |
| Workspace chrome | Top-right gym label “Skyhigh Gym and Fitness” / user AJAY PATHAK (name not edited on this page) |

## View — `/gym/details` (title: Gym Profile)

| Control / field | Observed |
|-----------------|----------|
| Heading | **Gym Information** |
| Primary CTA | **Edit** (`edit` icon) → `/gym/edit-details` |
| Contact Number | `8511149051` |
| Gym Address | `2nd Floor, Shop No. 3, The Iconic,` |
| GST No. | `24CBWPP4007K1Z8` |

No separate gym name / short name / branch fields on this view. Theme radios (light/dark) are chrome, not gym profile.

## Edit — `/gym/edit-details` (title: Edit Gym Details) — schema only

| Field | Input name | Type | Sample value |
|-------|------------|------|--------------|
| Heading | — | — | **Edit Gym** |
| Logo | `logo` | `file` + current `<img>` (S3) | Existing logo preview; file picker empty |
| Contact Number | `contact_no` | text | `8511149051` |
| Address | `address` | text | `2nd Floor, Shop No. 3, The Iconic,` |
| GST No. | `gst_no` | text | `24CBWPP4007K1Z8` |
| Submit | — | button | **Submit** (not clicked) |

### Explicit non-goals this pass

- No Submit / Save / logo replace.
- No branch-management / multi-gym admin screens (`gym/branch-*`, super-admin routes).
- Gym display name lives in workspace chrome, not this form.

## Buttons inventory (page body)

- **Edit** (view)
- **Submit** (edit — not invoked)
