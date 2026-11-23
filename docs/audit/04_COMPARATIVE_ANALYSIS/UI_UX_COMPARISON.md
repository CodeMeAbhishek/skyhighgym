# UI / UX Comparative Evaluation & Design System Blueprint

## Heuristic Usability Review

### 1. GymOwl UI/UX Patterns
- **Layout**: Classical sidebar rail navigation with top application bar and central card/table container.
- **Typography**: Clean modern sans-serif typography (`Poppins` and `Inter`).
- **Color Palette**: Clean white background (`#FFFFFF`), light gray structural cards (`#F8F9FA`), charcoal text (`#2D3748`), and energetic orange action accents (`#FF6B00` / `#FF7A00`).
- **Strengths**: Highly informative, dense operational tables; clear status badges (Active, Expired, Paid, Pending); instant visual feedback.
- **Weaknesses**: Some workflows are cluttered with too many form fields on single modals (e.g. Add Enquiry modal with 30+ inputs); lack of guided multi-step onboarding.

### 2. Our Application UI/UX Patterns
- **Layout**: Top horizontal navbar with basic container layout.
- **Typography & Components**: Standard Bootstrap 5 styling with FontAwesome icons.
- **Strengths**: Fast page loading; clean table presentation for member directory; prominent visual alert for unmapped punches.
- **Weaknesses**: High cognitive load on member creation (all registration, programme, member details, referral, and payment inputs on one page); dual GP/PP columns clutter the member table; lack of consistent status badges.

## Proposed Design System Blueprint for Our Product

### 1. Design Tokens
- **Primary Accent**: Deep Athletic Indigo (`#1E3A8A`) or Vital Orange (`#EA580C`)
- **Neutral Dark (Text)**: `#0F172A` (Slate 900)
- **Neutral Medium (Borders/Icons)**: `#64748B` (Slate 500)
- **Neutral Light (Backgrounds)**: `#F8FAFC` (Slate 50)
- **Surface (Cards/Modals)**: `#FFFFFF`
- **Success (Active/Paid)**: `#16A34A` (Green 600)
- **Warning (Due/Pending)**: `#D97706` (Amber 600)
- **Danger (Expired/Blocked)**: `#DC2626` (Red 600)

### 2. Reusable UI Components
- **Progressive Stepper**: Replace single-page member creation with a 4-step wizard:
  1. Profile & Identity
  2. Subscription Plan Selection
  3. Payment Collection & Tax Invoice
  4. Terminal User Association
- **Unified Subscription Status Pill**: Replace separate GP/PP columns with a single consolidated status badge and expiration timeline.
- **Audit Drawer**: Slide-over drawer for inspecting transaction logs and biometric sync events without leaving the current list.
