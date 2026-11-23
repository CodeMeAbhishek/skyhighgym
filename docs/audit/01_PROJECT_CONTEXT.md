# 01. Project Context & Background

## Executive Context
The gym client currently utilizes **GymOwl** (a commercial SaaS gym management system hosted at `https://admin.gymowl.in`) to run all daily gym operations, including member subscriptions, billing, invoicing, CRM lead follow-ups, employee tracking, and biometric attendance.

The client has resolved to move away from the existing provider and transition to our custom in-house software platform. The client has provided administrative access to the existing GymOwl portal for a comprehensive comparative audit.

## Known Facts & Hardware Specifications
1. **Existing Physical Device**:
   - Hardware: **eSSL X2008**
   - Platform Architecture: **ZAM180_TFT**
   - Firmware Version: **ZAM180-NF50VA-Ver3.4.10**
   - Connectivity: Wi-Fi (connected to the gym local network)
   - Protocol / Operating Mode: **ADMS Push Mode** (configured in device menu under `COMM -> Cloud Server Setting`)
   - Enable Domain Name: Disabled
   - Configured Cloud Server Address: `223.235.65.153` (provided as historical context; ownership unverified; do NOT probe)
   - Configured Port: `80`
   - Proxy Server: Disabled

2. **Attendance Synchronization Reality**:
   - In GymOwl, attendance events from the physical eSSL device appear automatically in real-time.
   - When a member is registered in GymOwl, the member is synchronized to the attendance device.
   - The client has explicitly requested to **retain the existing attendance hardware** rather than replace it.
   - The existing provider permits member data export.

3. **Hardware Terminal Identity Confirmed (Phone Number == Device PIN)**:
   - **CONFIRMED BY GYM OWNER & RUNTIME EVIDENCE**: On the gym's physical eSSL X2008 machine, the unique User ID / PIN for each member is configured as their **10-digit mobile number** (e.g. `9714761297`, `8866292376`, as verified in today's biometric check-in stream).
   - When the terminal sends attendance punches (`POST /iclock/cdata.aspx?table=ATTLOG`), the `PIN` field contains the member's 10-digit phone number.
   - When enrolling or synchronizing members to the device, the `User ID` provisioned on the terminal must be their 10-digit phone number (digits only, no `+91` prefix, as ZKTeco/eSSL numeric keypad firmwares require numeric PINs).
   - In our database, `Member.phone_e164` (e.g. `+919714761297`) is stored as the unique tenant-scoped identifier, and a clean property or generated column `terminal_pin` (`9714761297`) provides direct 1:1 matching with the hardware.
   - The `DeviceUserMapping` table remains available as an optional extension for non-standard legacy entries (e.g. RFID cards, staff numeric IDs), but standard member attendance matching is direct by 10-digit phone number.

4. **Security & Privacy Boundaries**:
   - Strictly read-only audit. No production data modified, no biometric templates downloaded or dispatched, no messages sent, no device settings modified.
