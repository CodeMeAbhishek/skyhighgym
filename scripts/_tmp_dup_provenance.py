import json
import os
import sys
from collections import Counter

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import MemberMembership
from members.utils.phone import normalize_member_phone

extract = Counter()
with open('artifacts/gymowl-extract/RUN_20261128_170249/normalized/memberships.jsonl', encoding='utf-8') as fh:
    for line in fh:
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        extract[((r.get('phone') or '').strip(), (r.get('start_date') or '')[:10], (r.get('end_date') or '')[:10])] += 1

ours = Counter()
for mm in MemberMembership.objects.select_related('member'):
    ours[((mm.member.phone or '').strip(), mm.start_date.isoformat(), mm.end_date.isoformat())] += 1

only_ours = {k: v for k, v in ours.items() if k not in extract}
print('our period keys not in GymOWl extract:', len(only_ours))
for k, v in list(only_ours.items())[:10]:
    print('  ', k, v, 'extract count', extract.get(k, 0))

mismatch = {k: (v, extract[k]) for k, v in ours.items() if k in extract and v != extract[k]}
print('key present but count differs:', len(mismatch))
for k, (a, b) in list(mismatch.items())[:15]:
    print('  ', k, 'ours', a, 'gymowl', b)
