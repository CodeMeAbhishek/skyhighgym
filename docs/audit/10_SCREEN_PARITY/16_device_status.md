# Screen 16 addendum — Device status truthfulness

| Field | Value |
|-------|-------|
| Related | Header profile menu H07 |
| Explored | 2026-11-27 |
| Status | **SHG refined** (GymOWl unchanged) |

**Side notes:** [`16_device_status_GYMOWL_ONLY.md`](16_device_status_GYMOWL_ONLY.md) · [`16_device_status_SHG_ONLY.md`](16_device_status_SHG_ONLY.md)

## Gap

| ID | Feature | GymOWl | SHG before | Decision |
|----|---------|--------|------------|----------|
| D01 | Server `device_status` + LastPing | Yes (`/dashboard/counts`) | Punch `last_seen` only → false Offline | **SHG improve** — sync + activity labels |
| D02 | Fly ADMS heartbeat in header | No (their LastPing ≠ Fly getrequest) | No devices API | **defer** until Fly exposes device last-ping |

## Post-implement verification

| ID | Result | Notes |
|----|--------|-------|
| D01 | **closed** | Pull OK + quiet device → `No recent punch (P)` + Last punch time; sync fail → `Sync unreachable (P)` |
| D02 | **deferred** | Fly `/gym/devices` 404 |

### Ready for next screen?

- [x] Yes
