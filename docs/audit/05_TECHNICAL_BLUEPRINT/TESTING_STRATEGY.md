# Quality Assurance & Testing Strategy

## 1. Automated Test Suites
1. **Unit Tests**:
   - Phone number E.164 normalization and tenant uniqueness validators.
   - Subscription date calculation (start date, duration, add-on days, leap years).
   - GST tax calculation (inclusive vs. exclusive tax rounding).
2. **Integration Tests**:
   - Member creation -> Subscription creation -> Invoice generation -> Device mapping pipeline.
   - Punch ingestion -> Event deduplication -> Daily attendance derivation.
   - Unmapped punch queue -> Manual linking -> Historic punch backfilling.
3. **ADMS Mock Simulator**:
   - Automated test client simulating eSSL X2008 ADMS handshake (`GET /cdata.aspx`), punch push (`POST ATTLOG`), and command polling.

## 2. Hardware Acceptance Plan (Separately Approved)
- Hardware testing on physical eSSL X2008 terminals must occur only in an approved maintenance window using dedicated test credentials.
- Verify Wi-Fi reconnection, offline punch buffering, and command acknowledgement before full production cutover.
