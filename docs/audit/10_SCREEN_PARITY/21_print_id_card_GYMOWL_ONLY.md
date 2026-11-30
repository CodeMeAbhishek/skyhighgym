# 21 — Print ID Card (GymOWl ONLY)

Date: 2026-11-26  
Scope: live UI on `https://admin.gymowl.in` (no save/delete; print endpoint observed empty shell only).  
Member: Bhavin Desai (`id=842372`), Active Membership `1412005`.

## Entry

| Path | Detail |
|------|--------|
| Active Membership `more_vert` | **Print ID Card** (`target=_blank`) |
| Menu href (from row) | `/members/profile/id-card-print?member_id={memberId}&membership_id={membershipId}` |
| Working preview | `/members/profile/id-card?id={memberId}` (component `Members/MemberIDCard`) |
| Generate CTA on preview | **Generate & Print ID Card** → `/members/profile/id-card-print?id={memberId}` |
| Routes | `GET members/profile/id-card`, `GET members/profile/id-card-print` |

Note: `id-card-print?member_id=&membership_id=` and `id-card-print?id=` returned an empty HTML document in this browser session (likely print/PDF handoff). Preview page is the inventory source of truth for layout/fields.

## Preview page (ID Card)

Chrome: Member Profile sidebar (same as other member tabs).  
H1: **ID Card**  
Header contact strip: Mobile, Email ID, DOB, Anniversary, Emergency Contact Name/No.

Primary action: **Generate & Print ID Card** (`file_download`).

### Card face (front — fields shown)

- Gym name (Skyhigh Gym and Fitness) + logo
- Member photo (placeholder if none)
- Membership No
- Name
- Contact No
- Blood Group
- Enrolled For
- Batch
- Valid Till
- Footer: “Subject to Ahmedabad Jurisdiction” / Authorised Signature

### Card reverse (fields shown)

- Gym name + logo
- Address
- Receipt No
- Duration
- Fees
- Payment Type
- Transaction
- GSTIN
- Footer contact line (“For queries, contact …”)

Observed for this member: several fields rendered as `-` / `₹-` (no photo uploaded; membership-linked print may fill more when print handoff works).

## Safety

No Generate/print submit beyond opening GET URLs; no save/delete/SMS; no live device commands. No PII copied into other docs beyond what’s needed for field labels.
