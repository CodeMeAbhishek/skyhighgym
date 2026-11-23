# API Specifications

## 1. Biometric Terminal Push Endpoints (ADMS Protocol)
These endpoints interface directly with on-premise biometric devices:
- `GET /iclock/cdata.aspx?SN={device_sn}&options={opt}`: Device registration & handshake. Replies with plain-text configuration block.
- `POST /iclock/cdata.aspx?SN={device_sn}&table=ATTLOG`: Receives real-time attendance punch packets.
- `GET /iclock/getrequest.aspx?SN={device_sn}`: Polled by terminal for pending server-side commands.
- `GET /iclock/devicecmd.aspx?SN={device_sn}&CmdID={id}&Return={ret}`: Device command result acknowledgement.
- `GET /iclock/ping.aspx`: Device heartbeat keepalive.

## 2. Core Application REST / Internal APIs
Grouped by module:
- `GET /api/v1/members/`: Filtered member listings with pagination.
- `POST /api/v1/members/`: Create member and initiate fresh subscription.
- `GET /api/v1/members/{id}/`: Member 360 profile payload.
- `POST /api/v1/members/{id}/freeze/`: Suspend active subscription.
- `POST /api/v1/members/{id}/transfer/`: Transfer subscription to recipient member.
- `GET /api/v1/attendance/unmapped/`: Unmapped punch queue.
- `POST /api/v1/attendance/unmapped/{id}/link/`: Reconcile punch with member.
- `GET /api/v1/reports/sales/`: Sales and tax report data with CSV/XLS export.
- `GET /api/v1/reports/attendance/`: Multi-day attendance analytics.
