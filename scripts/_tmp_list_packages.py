import os
import sys

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from django.db.models import Count

from members.models import MembershipPackage, MemberMembership

for p in MembershipPackage.objects.all().order_by('program_type', 'duration_value', 'name'):
    print(
        p.pk, '|', p.name, '|', p.program_type, '|', p.duration_value, p.duration_unit,
        '| cat', p.category, '| base', p.base_rate, '| active', p.is_active,
        '| sold', MemberMembership.objects.filter(package_id=p.pk).count(),
    )
print('total packages', MembershipPackage.objects.count())
