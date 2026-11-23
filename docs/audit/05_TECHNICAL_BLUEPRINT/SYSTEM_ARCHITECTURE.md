# System Architecture Blueprint

## 1. High-Level Architecture Overview
The upgraded gym management platform uses a modular, multi-tenant web application architecture designed to run reliably on modern containerized hosting (e.g. Render, Railway, or VPS) while interfacing with on-premise biometric hardware.

```
+-------------------------------------------------------------+
|                     Client Web Browsers                     |
|         (Admin Portal, Staff Portal, Member Portal)         |
+------------------------------+------------------------------+
                               | HTTPS
                               v
+-------------------------------------------------------------+
|                   Web Application Gateway                   |
|                (Nginx / Cloudflare / Render)                |
+------------------------------+------------------------------+
                               |
            +------------------+------------------+
            |                                     |
            v                                     v
+---------------------------+       +---------------------------+
|    Core Django Service    |       |   ADMS Ingress Receiver   |
| (Members, Billing, CRM,   |       |  (Dedicated HTTP Gateway  |
|  Reports, Staff, Config)  |       |   for Biometric Pushes)   |
+-------------+-------------+       +-------------+-------------+
              |                                   |
              |     +-----------------------+     |
              +---->| Celery / Redis Queue  |<----+
                    |  (Async Tasks, Sync)  |
                    +-----------+-----------+
                                |
                                v
                    +-----------------------+
                    | PostgreSQL Database   |
                    | (Multi-Tenant Schema) |
                    +-----------------------+
```

## 2. Ingress & Biometric Hardware Boundary
- **Core Web Application**: Handles interactive administrative traffic, member dashboards, report generation, and payment processing over standard secure HTTPS.
- **Dedicated ADMS Receiver**: Biometric terminals (eSSL X2008) communicate via periodic polling (`getrequest.aspx` every 5-10 seconds) and push events (`cdata.aspx`). Isolating this receiver prevents terminal connection floods from degrading administrative user sessions.
