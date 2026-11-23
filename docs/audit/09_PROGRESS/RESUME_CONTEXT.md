# Resume Context

## Connection setup (re-verify on every new session)
- Browser: Perplexity Comet/Chromium exposed a local CDP endpoint at `http://127.0.0.1:9222` during this session.
- Scope restriction: only inspect targets on `https://admin.gymowl.in` and `http://localhost:8000`.
- Do not inspect unrelated targets. Do not extract cookies/storage values/tokens.

## Current identified targets at initial check
- GymOwl: target ID `66BF19D8B29808CC5566730C97DA401A`; title `Payments - GymOWl`; URL path `/payment/list?payment_type=all`.
- Local app: target ID `6A0846E9A7FCDAE60F6E31608EBF62C0`; title `Member List | SHG`; URL path `/members/`.

Target IDs are ephemeral: re-list targets on resume. No secret material has been recorded.
