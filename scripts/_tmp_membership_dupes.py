import json
import os
import sys
from collections import Counter

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import Member, MemberMembership, PaymentHistory

BASE = 'artifacts/gymowl-extract/RUN_20261128_170249/normalized/'
mem = []
with open(BASE + 'memberships.jsonl', encoding='utf-8') as fh:
    for line in fh:
        line = line.strip()
        if line:
            mem.append(json.loads(line))
print('extract memberships', len(mem))
print('shg memberships', MemberMembership.objects.count())
print('shg members', Member.objects.count())
print('extract members', len(open(BASE + 'members.jsonl', encoding='utf-8').readlines()))

keys = Counter()
for r in mem:
    keys[(r.get('gymowl_membership_id'), r.get('phone'), (r.get('start_date') or '')[:10], (r.get('end_date') or '')[:10])] += 1
print('extract dup keys', sum(1 for v in keys.values() if v > 1))

phone_start = Counter()
for r in mem:
    phone_start[((r.get('phone') or '').strip(), (r.get('start_date') or '')[:10])] += 1
print('extract dup phone+start', sum(1 for v in phone_start.values() if v > 1))
for k, v in phone_start.items():
    if v > 1:
        plan_types = [x.get('plan_type') for x in mem if ((x.get('phone') or '').strip(), (x.get('start_date') or '')[:10]) == k]
        print('  ', k, v, plan_types)

print('\nshg duplicate groups (member+start+end):')
g = Counter()
for mm in MemberMembership.objects.all():
    g[(mm.member_id, mm.start_date, mm.end_date)] += 1
print('  groups', sum(1 for v in g.values() if v > 1))
