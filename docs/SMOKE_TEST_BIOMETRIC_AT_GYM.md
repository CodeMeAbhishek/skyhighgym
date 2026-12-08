# Biometric smoke test (at the gym)

Do this when you are next to the **eSSL** machine and the desk/software is running.

**Goal:** Prove one live punch from the machine shows up on the correct member in Skyhigh software.

**Safety:** Do **not** change machine Cloud Server settings. Do **not** enroll/delete users from the app. Only punch and check the software.

---

## Before you start

- [ ] Desk app / `python manage.py runserver` is running (or packaged desk EXE), **or** use live web (`app.skyhighgym.fitness`)
- [ ] Readers push via ADMS (`adms.skyhighgym.fitness` → Cloudflare → Render); devices show recent `last_seen` on Door access
- [ ] You can open **Members**, **Attendance**, and **Unmapped punches** in the browser/app

---

## Pick a live machine user

Choose someone already enrolled on the eSSL:

- [ ] Write down their **User ID / PIN** on the machine (expect 10-digit mobile)
- [ ] Write down their **name** as shown on the machine (if available)

Example:

| Field | Value |
|--------|--------|
| Machine PIN | ________________ |
| Member name | ________________ |
| Phone in software (if already exists) | ________________ |

---

## Path A — Member already in software (preferred)

1. [ ] Open **Members** and find them by phone / name  
2. [ ] Confirm **Client ID / Door PIN** matches the machine User ID  
   - `Member.client_id` = machine PIN = **10-digit mobile** (no `+91`)  
   - Phone in software may show `+91XXXXXXXXXX` (same digits)  
3. [ ] Ask them to **punch once** on the machine  
4. [ ] Wait ~5–10 seconds  
5. [ ] Check **Attendance** for today’s date → member should be **Present**  
6. [ ] If not Present, open **Unmapped punches**  
   - If the PIN is listed → **Link PIN mapping** (or **Set phone & link** if phone missing)  
   - Then confirm Attendance shows Present  

**Pass:** Punch linked to the correct member + Present today.

---

## Path B — Member on machine, not in software yet

1. [ ] **Add member** in software with the **same 10-digit mobile** as the machine PIN  
2. [ ] Complete plan + payment steps as needed  
3. [ ] On **Device mapping** step → tick **Confirm device User ID / PIN mapping**  
4. [ ] Create member  
5. [ ] Ask them to **punch once**  
6. [ ] Confirm **Attendance → Present** (or resolve via Unmapped if needed)

**Pass:** Same as Path A.

---

## If it fails — quick checks

| What you see | What to check |
|--------------|----------------|
| No punch in app at all | Is app/web up? Does Door access show recent `last_seen`? Did the machine accept the punch? |
| Punch in **Unmapped** | PIN ≠ phone digits, or mapping not confirmed — link manually |
| Wrong member | Duplicate phone / wrong mapping — do not auto-overwrite; fix carefully |
| Present but “membership inactive” note | Membership dates/expired — punch still recorded |

---

## Record results (fill when done)

| Item | Result |
|------|--------|
| Date / time of test | |
| Machine PIN used | |
| Member name / reg no | |
| Path used (A or B) | |
| Punch appeared? (Y/N) | |
| Matched correct member? (Y/N) | |
| Marked Present? (Y/N) | |
| Notes / issues | |

---

## After a successful test

Phase 1 biometric loop is validated on live hardware. Next product work can continue with **Phase 2: Membership packages** (configurable plans), unless you want more punch edge-case testing first.
