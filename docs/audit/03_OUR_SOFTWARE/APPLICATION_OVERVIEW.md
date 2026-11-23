# Our Application — System Architecture & Product Overview

## Stack & Environment
- **Backend Framework**: Python / Django (observed via debug URL configuration `gym_manager.urls`)
- **Hosting Environment**: Local development server (`http://localhost:8000`)
- **Database**: Relational (PostgreSQL / SQLite)
- **Frontend Layer**: Bootstrap / FontAwesome with Django HTML templates and custom scripts (`shg_loaders.js`, `notifications.js`)
- **Branding**: Skyhigh Gym & Fitness (Developed by Macwin Productions)

## Functional Scope Discovered
1. **Members Directory (`/members/`)**: Core member listing with filters for Registration Series (A-E, UQ, Numeric), Program Types (GP/PP), Gender, and Expiry sorting.
2. **Member Creation (`/members/add/`)**: Comprehensive single-page intake form capturing member details, referral rules, plan selection, and payment collection.
3. **Biometric Attendance Ingestion (`/members/attendance/`)**: Real-time logging of face check-in events from eSSL terminals. Declared as strictly biometric-only (no manual marking).
4. **Unmapped Punches Queue (`/members/punches/unmapped/`)**: Dedicated triage queue for reconciling device punches that failed automated member matching.
5. **CRM System (`/crm/`)**: Dedicated dashboard for tracking prospective member inquiries, lead statuses, and conversion analytics.
