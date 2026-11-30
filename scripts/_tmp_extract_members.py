import json

BASE = 'artifacts/gymowl-extract/RUN_20261128_170249/normalized/'

def load(name):
    out = []
    with open(BASE + name, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out

mem = load('memberships.jsonl')
pay = load('payments.jsonl')

phones = {'+917383502793': 'Angella', '+919924670562': 'Dhwani', '+919924468600': 'Rangam',
          '+916353641679': 'Vrushti?', '+919909009078': 'Kevin', '+919898500632': 'Sapan'}
for ph, label in phones.items():
    print('=' * 70)
    print(label, ph)
    for r in mem:
        if (r.get('phone') or '').strip() == ph:
            print('  M', r.get('gymowl_membership_id'), '|', r.get('plan_name'), '|', r.get('plan_type'),
                  '|', r.get('start_date'), r.get('end_date'), '| status', r.get('membership_status'),
                  '| paid', r.get('paid_amount'), '| plan_id', r.get('gymowl_plan_id'))
    for r in pay:
        if (r.get('phone') or '').strip() == ph:
            print('  P', r.get('invoice_number'), '|', r.get('plan_name'), '| start', r.get('package_start'),
                  '| paid', r.get('paid_amount'), '| inv', r.get('invoice_amount'), '| bal', r.get('balance'),
                  '|', r.get('sale_type'), '|', r.get('payment_date'))
