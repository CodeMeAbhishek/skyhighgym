# eSSL X2008 / ADMS Integration — Discovery and Proposed Design

## Safety and evidence boundary

This document does not operate the device. It does not contact, probe, replay, or authenticate to the former provider’s server. No ADMS setting, device user, biometric record, attendance record, or device command was changed during this audit.

Evidence labels:

- **PROJECT CONTEXT**: device/configuration facts supplied by the project owner.
- **OBSERVED**: rendered in an authorized application screen.
- **DOCUMENTED**: described in retrieved public documentation.
- **INFERRED**: reasonable technical interpretation, not device-tested.
- **UNKNOWN / NOT TESTED ON EXACT DEVICE**: not established in this audit.
- **RECOMMENDATION**: proposed behavior for the replacement product.

## Known device context

| Item | Value | Classification |
|---|---|---|
| Device | eSSL X2008 | PROJECT CONTEXT |
| Platform | ZAM180_TFT | PROJECT CONTEXT |
| Firmware | ZAM180-NF50VA-Ver3.4.10 | PROJECT CONTEXT |
| Network | Wi-Fi | PROJECT CONTEXT |
| Current server mode | ADMS | PROJECT CONTEXT |
| Domain-name option | disabled | PROJECT CONTEXT |
| Existing server address | 223.235.65.153 | PROJECT CONTEXT; ownership intentionally not verified |
| Existing port | 80 | PROJECT CONTEXT |
| Proxy | disabled | PROJECT CONTEXT |

The existing server address must not be probed. The audit did not send device traffic or change device configuration.

## What GymOwl visibly exposes

GymOwl’s Biometric page rendered a device list containing Id, Serial No., Device Type, Model No., Device Name, and per-row action menus. Two listed rows were named ESSL with Device Type FACE and Model No. AI MARS. **OBSERVED / EV-REA-004.**

The visible list did not establish connection state, last-seen time, attendance download, user sync, template enrollment, terminal user/PIN mappings, command history, failure recovery, or command acknowledgement. Those are **UNKNOWN** on the observed screen.

## Public ADMS research

A public ADMS receiver project describes an eSSL X2008 on the ZAM180_TFT platform as its primary test hardware, and calls ADMS push mode the relevant channel when direct pull access is unavailable.[1][2]

The public project describes device-initiated endpoints as candidates—not guaranteed exact-device routes for this audit:

| Candidate method/path | Publicly documented purpose | Classification |
|---|---|---|
| `GET /iclock/cdata.aspx` | registration/options exchange | DOCUMENTED [3] |
| `POST /iclock/cdata.aspx` | attendance/enrollment data push | DOCUMENTED [3] |
| `GET /iclock/getrequest.aspx` | device command polling | DOCUMENTED [3] |
| `GET /iclock/devicecmd.aspx` | command-result reply | DOCUMENTED [3] |
| `GET /iclock/ping.aspx` | heartbeat | DOCUMENTED [3] |

The public wire-format guide illustrates tab-separated `ATTLOG` rows and describes check-in/check-out status values and verification types. It also illustrates `OPERLOG` records containing user/template operations, including fingerprint or face template fields.[3] This audit must never store or process raw biometric templates in its evidence package.

The public device setup guide calls for ADMS Cloud Server configuration and shows HTTPS disabled for the example X2008 configuration.[2] The troubleshooting guide warns that some firmware may still emit TLS ClientHello bytes despite an “HTTPS Off” setting and says a reboot may be required after changing the setting.[4] These are public-project findings, not tests of the client’s device or firmware.

eSSL’s public integration page offers third-party integration middleware links, including eBioserver and eTimeTrackLite integration.[5] It does not, from this inspection, establish an X2008-specific public ADMS implementation contract.

## Proposed integration architecture

### Recommended boundaries

```mermaid
flowchart LR
  D[eSSL X2008 terminal]
  G[Dedicated ADMS ingress / relay]
  Q[Durable command + event queue]
  A[Gym application backend]
  DB[(Tenant-scoped database)]
  UI[Admin UI]

  D -->|ADMS device-initiated HTTP(S), exact behavior to be hardware-tested| G
  G -->|validated normalized event| Q
  Q --> A
  A --> DB
  UI --> A
  A -->|approved device command only| Q
  Q --> G
  G --> D
```

### Why an ingress/relay boundary is recommended

- Exact X2008 TLS behavior, hostname/certificate support, and firmware quirks are **UNKNOWN / NOT TESTED ON EXACT DEVICE**.
- A general Render web service may provide public HTTPS, but direct terminal compatibility, certificate validation, persistent command-poll latency, and retry behavior are **UNKNOWN** without controlled hardware acceptance testing.
- Do not expose a plaintext, unauthenticated public endpoint. **RECOMMENDATION**
- Use a small dedicated ingress service with strict device allowlisting, serial/device registration, rate limiting, request size limits, replay/deduplication, structured logging without biometric template storage, and an internal authenticated queue. **RECOMMENDATION**

## Proposed domain model

| Entity | Essential fields | Notes |
|---|---|---|
| `Device` | id, tenant_id, branch_id, serial_number, vendor, model, transport_mode, enabled_at, last_seen_at, status | Serial number unique within a tenant; never use phone as device identity. |
| `DeviceUserMapping` | id, device_id, member_id nullable, device_user_id, state, source, linked_by, linked_at, last_sync_state | Door User ID per device; for members `device_user_id` = `Member.client_id` (10-digit mobile). Phone stays E.164 on `Member`. |
| `DeviceCommand` | id, device_id, command_type, payload_reference, idempotency_key, state, queued_at, polled_at, acknowledged_at, error_code | Command payload must never contain unsupported biometric templates by default. |
| `AttendanceIngestEvent` | id, device_id, raw_event_hash, device_user_id, occurred_at_device, received_at_server, event_kind, verify_type, source_sequence | Immutable append-only event. |
| `AttendanceRecord` | id, member_id nullable, ingest_event_id, attendance_date, state, match_state | Derived operational view; retain link to raw normalized event. |
| `DeviceSyncAudit` | id, device_id, operation, result, actor/source, occurred_at, redacted_details | Required for troubleshooting/migration traceability. |

## Core business rules

1. `Member.phone_e164` is separately normalized and tenant-scoped unique. **RECOMMENDATION**
2. Device User ID / PIN matches member 10-digit mobile number: Enforce `terminal_pin = RIGHT(phone_e164, 10)` for direct matching of ATTLOG punches. **CONFIRMED BY OWNER & LIVE LOGS**
3. Historic terminal user IDs must be preserved from imports where available; no automatic renumbering. **RECOMMENDATION**
4. Device events are deduplicated using a device-aware idempotency key; raw source event data should be minimized and access-controlled. **RECOMMENDATION**
5. An unknown terminal identifier produces an unmapped event queue entry; it must not silently overwrite member phone data. **RECOMMENDATION**
6. Operator mapping/remapping requires confirmation, records actor/time/reason, and preserves prior mapping history. **RECOMMENDATION**
7. A command is considered successful only after an observed device acknowledgement and appropriate reconciliation; merely queuing/sending is not success. **RECOMMENDATION**

## Command safety policy

Do not enable these until separately approved controlled hardware tests establish exact firmware support:

- user add/update/delete commands;
- face/fingerprint template enrollment, transfer, or deletion;
- attendance deletion/download commands;
- reboot/time-setting commands;
- any command that may disrupt existing service.

The public reference illustrates examples such as `DATA QUERY ATTLOG`, `DATA DELETE ATTLOG`, and `REBOOT`.[3] Their presence in public documentation is not authorization and does not establish safety on the client device.

## Hardware acceptance plan (future, separately approved)

1. Use an isolated test terminal or explicitly approved maintenance window.
2. Record existing device serial/model/firmware and current configuration without changing it.
3. Configure a newly owned, access-controlled ingress endpoint only after rollback is agreed.
4. Verify registration/options exchange.
5. Verify one controlled non-biometric attendance event if the terminal supports it and owner approves.
6. Verify duplicate/retry behavior and timezone interpretation.
7. Verify unmapped-device-user workflow without overwriting a production member phone.
8. Verify one safe, reversible user synchronization operation only after an exact vendor/protocol compatibility decision.
9. Exercise command acknowledgement, queue timeout, offline/reconnect, and audit logging.
10. Restore/retain the previous configuration only according to a documented owner-approved cutover plan.

## Open questions

1. Does the exact ZAM180-NF50VA-Ver3.4.10 firmware support HTTPS reliably, and which TLS/certificate modes does it accept?
2. Does the terminal use the public reference’s exact endpoint and command format?
3. Is the current ESSL/AI MARS device list in GymOwl the same physical X2008 referenced in project context, or are there multiple devices?
4. Which data was historically provisioned to the terminal: phone, numeric terminal user ID, card ID, or another identifier?
5. Does the physical device require access-control decisions in addition to attendance ingestion?

## Sources

[1] https://github.com/Vibhav-Aggarwal/zkteco-adms-server
[2] https://github.com/Vibhav-Aggarwal/zkteco-adms-server/blob/main/docs/device-setup.md
[3] https://github.com/Vibhav-Aggarwal/zkteco-adms-server/blob/main/docs/wire-format.md
[4] https://github.com/Vibhav-Aggarwal/zkteco-adms-server/blob/main/docs/troubleshooting.md
[5] https://esslsecurity.com/software-integration
