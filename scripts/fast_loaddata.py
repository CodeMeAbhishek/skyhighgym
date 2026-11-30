"""
Fast alternative to `manage.py loaddata` using bulk_create with savepoints.
Sends ~500 rows per SQL round trip. Each model runs in its own savepoint so
one failure does not abort the entire import.

Usage (from project root, with DATABASE_URL set):
    py -3 scripts/fast_loaddata.py desk_snapshot_clean.json
"""
import os, sys, json
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import django
django.setup()

from collections import defaultdict
from django.core import serializers
from django.db import connection, transaction
from django.contrib.auth import get_user_model

BATCH = 500
fixture_path = sys.argv[1] if len(sys.argv) > 1 else 'desk_snapshot_clean.json'

print(f'Reading {fixture_path}...')
with open(fixture_path, 'r', encoding='utf-8') as f:
    raw = f.read()
data = json.loads(raw)

# Pre-load users so DeviceUserMapping and other User FK natural keys resolve
print('Pre-loading users...')
User = get_user_model()
for entry in [d for d in data if d['model'] == 'auth.user']:
    f = entry['fields']
    User.objects.update_or_create(
        username=f['username'],
        defaults=dict(
            password=f.get('password', ''),
            email=f.get('email', ''),
            first_name=f.get('first_name', ''),
            last_name=f.get('last_name', ''),
            is_staff=f.get('is_staff', False),
            is_active=f.get('is_active', True),
            is_superuser=f.get('is_superuser', False),
            date_joined=f.get('date_joined', '2020-01-01T00:00:00Z'),
        )
    )
print(f'  {User.objects.count()} users ready')

# Deserialize full fixture — natural key lookups will now find users in DB
print('Deserializing...')
objects = list(serializers.deserialize('json', raw, ignorenonexistent=True))
print(f'  {len(objects)} objects')

by_model = defaultdict(list)
m2m_data = []
for obj in objects:
    by_model[obj.object._meta.label_lower].append(obj.object)
    if obj.m2m_data:
        m2m_data.append(obj)
print(f'  {len(by_model)} distinct models')

# Insertion order — satisfies FK dependencies
ORDER = [
    'auth.user',
    'auth.group',
    'members.role',
    'members.permissionmatrix',
    'members.userrole',
    'members.gymprofilesettings',
    'members.gymtaxsettings',
    'members.membershipsettings',
    'members.securitysettings',
    'members.memberplan',
    'members.membershippackage',
    'members.invoiceseries',
    'members.regnoseries',
    'members.member',
    'members.membermembership',
    'members.paymenthistory',
    'members.paymentauditlog',
    'members.paymentinvoiceline',
    'members.attendanceingestevent',
    'members.attendancerecord',
    'members.punchlog',
    'members.deviceusermapping',
    'members.memberbodyprofile',
    'members.memberreportcard',
    'members.coupon',
    'members.expense',
    'members.employee',
    'members.staffshift',
    'members.activitylog',
    'members.auditlog',
    'members.userprofile',
    'crm.crmsettings',
    'crm.leadsource',
    'crm.leadstatus',
    'crm.lead',
    'crm.leadfollowup',
    'classes.gymclass',
    'classes.groupclass',
    'classes.classschedule',
    'classes.classbooking',
]
remaining = [m for m in by_model if m not in ORDER]
full_order = [m for m in ORDER if m in by_model] + remaining

total_inserted = 0
total_errors = 0

# Outer transaction keeps SET CONSTRAINTS ALL DEFERRED alive for all inserts
with transaction.atomic():
    with connection.cursor() as cur:
        cur.execute('SET CONSTRAINTS ALL DEFERRED')

    for idx, label in enumerate(full_order, 1):
        objs = by_model[label]
        model = objs[0].__class__
        inserted = 0
        # Users are pre-loaded via update_or_create — skip conflicts on bulk re-insert
        ignore = label == 'auth.user'
        print(f'[{idx}/{len(full_order)}] {label} ({len(objs)} rows)...', end='', flush=True)

        for i in range(0, len(objs), BATCH):
            chunk = objs[i:i + BATCH]
            try:
                with transaction.atomic():  # savepoint — failure rolls back only this chunk
                    model.objects.bulk_create(chunk, batch_size=BATCH, ignore_conflicts=ignore)
                inserted += len(chunk)
                print(f'\r[{idx}/{len(full_order)}] {label} — {inserted}/{len(objs)} rows', end='', flush=True)
            except Exception as exc:
                print(f'\n  ERROR chunk {i}-{i+len(chunk)}: {exc}')
                total_errors += 1

        total_inserted += inserted
        print(f'\r[{idx}/{len(full_order)}] {label} — {inserted} rows  {"OK" if inserted else "FAILED"}')

# M2M relations (user groups, permissions etc.)
if m2m_data:
    print(f'Loading {len(m2m_data)} M2M relations...')
    with transaction.atomic():
        for obj in m2m_data:
            for field, values in obj.m2m_data.items():
                try:
                    getattr(obj.object, field).set(values)
                except Exception as exc:
                    print(f'  M2M error {obj.object}: {exc}')

# Reset sequences so new inserts don't collide with loaded PKs
print('Resetting sequences...')
from io import StringIO
from django.core.management import call_command
app_labels = list({label.split('.')[0] for label in full_order})
buf = StringIO()
call_command('sqlsequencereset', *app_labels, stdout=buf, no_color=True)
sql = buf.getvalue()
if sql.strip():
    with connection.cursor() as cur:
        cur.execute(sql)
print('  Sequences reset.')

print(f'\nDone. Inserted {total_inserted} objects. Errors: {total_errors}')
