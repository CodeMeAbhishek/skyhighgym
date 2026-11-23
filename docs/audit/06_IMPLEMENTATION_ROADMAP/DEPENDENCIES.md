# Implementation Technical Dependencies

```
[Phase 1: Tenant & Member Models] 
       |
       +---> [Phase 2: Packages & Billing]
       |            |
       |            +---> [Phase 4: Sales & Financial Reports]
       |
       +---> [Phase 3: ADMS Push & DeviceUserMapping]
       |            |
       |            +---> [Phase 4: Multi-Day Attendance Reports]
       |
       +---> [Phase 5: Staff & Trainer Management]
                    |
                    +---> [Phase 6: CRM Lead Assignment & Routing]
```

### Critical Path Constraints
1. **DeviceUserMapping before Hardware Migration**: The device mapping table must exist and be seeded with legacy terminal IDs before redirecting the physical eSSL device to our server.
2. **Package Config before Member Registration**: Member creation requires selecting an active membership package from the database.
3. **Payments before Financial Reporting**: Sales reports aggregate records from the immutable payment ledger.
