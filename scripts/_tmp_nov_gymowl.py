import json
from collections import Counter
from datetime import date

BASE = 'artifacts/gymowl-extract/RUN_20261128_170249/normalized/'
rows = []
with open(BASE + 'payments.jsonl', encoding='utf-8') as fh:
    for line in fh:
        line = line.strip()
        if line:
            rows.append(json.loads(line))

lo, hi = date(2026, 11, 1), date(2026, 11, 29)
sel = [r for r in rows if r.get('package_start') and lo <= date.fromisoformat(r['package_start'][:10]) <= hi]
print('rows in Nov window', len(sel))
print('invoice sum', round(sum(float(r.get('invoice_amount') or 0) for r in sel), 2))
print('paid sum', round(sum(float(r.get('paid_amount') or 0) for r in sel), 2))
by_plan = Counter()
amts = Counter()
for r in sel:
    by_plan[(r.get('plan_name'), r.get('membership_type'))] += 1
    amts[(r.get('plan_name'), r.get('invoice_amount'))] += 1
print(by_plan)
for k, v in sorted(amts.items(), key=lambda x: -x[1])[:15]:
    print('  ', k, v)
print('unique invoices', len({r.get('invoice_number') for r in sel}))
