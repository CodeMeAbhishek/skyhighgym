# Staff Member Photo APK

Current release: **1.1.9+12** (`mobile/member_photo/build/app/outputs/flutter-apk/app-release.apk`).

Android app for desk staff: search members on `https://app.skyhighgym.fitness`, capture or pick a photo, save it as the Cloudinary **profile photo**, and queue **USERPIC** (verify-screen portrait) to both door readers.

Owner vault (5 taps on the search title): Select tab lists **all visible members** with ₹1 / UQ filters off by default; filters only narrow. Details: `docs/audit/10_SCREEN_PARITY/57_hidden_member_vault.md`.

Owner / developer notification bell (home AppBar, left of Account): login/logout logs, owner OTP codes for web downloads, and every member SMS sent/skipped/failed. Staff never see the bell. OTP and login-alert Gmail copies are stopped; codes are read in this app and typed on the web desk. Tap a row to open the full message. SMS rows show the exact SMS Report body. Each notification preview shows the sent time at the bottom-right, WhatsApp-style; the open message shows the full date and time the same way. Invoice links in that message are tappable in **1.1.8**, and **Open invoice** opens the public PDF page. Install **1.1.9** for the sent-time stamp. Long-press to mark read or unread. On first owner/developer open, Android asks for notification permission so new alerts can appear in the phone notification bar while SHG Photos is running.

## What it does / does not do

| Does | Does not |
|------|----------|
| Update member profile photo (Cloudinary) | Create face-unlock BIODATA from a phone JPEG |
| Push USERPIC to active eSSL readers | Replace a physical face scan at the door |
| Use existing staff login + edit-profile RBAC | Bypass Access Control / Config |

Face unlock still needs **one scan at either door**; SHG then copies the template to the other reader.

“Queued to door readers” means: the profile photo was also sent as the **small check-in picture** on the reader screen (USERPIC). Readers pick it up on their next poll (often under a minute). It is **not** face-unlock enrollment.

## Install (sideload)

1. Copy the release APK to the phone:
   - `mobile/member_photo/build/app/outputs/flutter-apk/app-release.apk`
2. On Android: allow install from that source (Files / Chrome).
3. Open **SHG Photos** → sign in with staff **email** + password.

Rebuild:

```bash
cd mobile/member_photo
flutter build apk --release
```

Local debug against `runserver` (Android emulator → host):

```bash
flutter run --dart-define=API_BASE=http://10.0.2.2:8000
```

Physical phone on LAN: use your PC’s LAN IP and ensure the phone can reach it over HTTPS or enable cleartext for debug only.

## Backend API

Mounted at `/api/mobile/` on the web app (Render):

| Method | Path | Auth |
|--------|------|------|
| POST | `/api/mobile/login/` | email + password → Bearer token |
| POST | `/api/mobile/logout/` | Bearer |
| GET | `/api/mobile/me/` | Bearer |
| GET | `/api/mobile/members/search/?q=&page=&page_size=` | Bearer + `Member.view` (empty/short `q` = paginated directory) |
| GET | `/api/mobile/members/<id>/` | Bearer + `Member.view` |
| POST | `/api/mobile/members/<id>/photo/` | Bearer + edit-profile RBAC; multipart field `photo` |
| GET | `/api/mobile/staff/search/?q=&page=&page_size=` | Bearer; any signed-in photo-app user; staff names for photo upload |
| GET | `/api/mobile/staff/<id>/` | Bearer; any signed-in photo-app user |
| POST | `/api/mobile/staff/<id>/photo/` | Bearer; any signed-in photo-app user; multipart field `photo` |
| GET | `/api/mobile/notifications/` | Bearer; owner/developer only (404 otherwise) |
| GET | `/api/mobile/notifications/unread-count/` | Bearer; owner/developer only |
| POST | `/api/mobile/notifications/<id>/read/` | Bearer; owner/developer only |
| POST | `/api/mobile/notifications/<id>/unread/` | Bearer; owner/developer only |
| POST | `/api/mobile/notifications/read-all/` | Bearer; owner/developer only |

Permissions match web edit profile:

- Upload: `Member.change` **or** `Member.edit_profile`, and Config `allow_edit_member_profile` (owners bypass Config).
- Also requires `MEMBER_PHOTOS_ENABLED` + Cloudinary on the server.

After a successful photo save, the API calls `push_member_userpic` when `allow_push_fingerprint` is on and the member has a door PIN (`client_id` / phone).

Deploy note: ship migration `0087_mobile_staff_token` with the web release (`migrate` on Render).

## Troubleshooting

| Symptom | Check |
|---------|--------|
| Login fails for staff | Employee must be **Active**; password = 10-digit mobile; same as web |
| Search empty / 403 | Role needs `Member.view` in Access Control |
| Upload 403 | Needs `edit_profile`/`change` + Config allow edit profile |
| Photo saved, no portrait on reader | Door access: `allow_push_fingerprint`; `DEVICE_COMMANDS_LIVE`; device online; member has PIN; queue USERPIC ACK on Devices |
| Face still not unlocking | Expected — enroll face **on the reader**, not from this APK |

## Tests

```bash
py -3 manage.py test members.tests.test_mobile_photo_api --keepdb
```

Do not live-notify owners/members while testing.
