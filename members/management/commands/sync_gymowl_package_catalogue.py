"""Put GymOWl package prices on the sale list and file memberships by real length."""
from __future__ import annotations

from decimal import Decimal

from django.core.management.base import BaseCommand

from members.models import MemberMembership, MembershipPackage

# Screen price is GymOWl rake_price. base_price is often 1 and must not be used.
CATALOGUE = [
    # name, months, sessions, price, active, program, category
    ('GYM WORKOUT', 1, 25, '3000', True, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('GYM WORKOUT', 3, 75, '7000', True, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('GYM WORKOUT', 6, 150, '11000', True, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('GYM WORKOUT', 12, 300, '18000', True, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('Gym Workout', 2, 50, '6000', False, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('GYM WORKOUT', 8, 200, '13000', False, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('GYM WORKOUT', 13, 325, '13000', False, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('Personal Training', 1, 12, '9000', True, 'PP', MembershipPackage.CATEGORY_PT),
    ('Personal Training', 2, 24, '18000', True, 'PP', MembershipPackage.CATEGORY_PT),
    ('Personal Training', 3, 36, '25000', True, 'PP', MembershipPackage.CATEGORY_PT),
]
MONTH_CHOICES = (1, 2, 3, 6, 8, 12, 13)


def _months(start, end) -> int | None:
    if not start or not end or end <= start:
        return None
    span = (end - start).days
    if span <= 10:
        return None
    return min(MONTH_CHOICES, key=lambda months: abs(span - round(months * 30.437)))


class Command(BaseCommand):
    help = 'Sync GymOWl package prices and point memberships at the matching duration.'

    def handle(self, *args, **options):
        by_key = {}
        catalogue_ids = set()
        # GymOWl list order within category: longer durations first, then shorter.
        sort_base = {
            MembershipPackage.CATEGORY_GENERAL: 10,
            MembershipPackage.CATEGORY_PT: 100,
        }
        for index, (name, months, sessions, price, active, program, category) in enumerate(CATALOGUE):
            price_d = Decimal(price)
            pkg = (
                MembershipPackage.objects.filter(
                    name=name,
                    duration_value=months,
                    duration_unit=MembershipPackage.UNIT_MONTHS,
                    program_type=program,
                )
                .order_by('pk')
                .first()
            )
            if pkg is None and name == 'GYM WORKOUT' and months == 3 and program == 'GP':
                pkg = MembershipPackage.objects.filter(
                    name='GYM WORKOUT',
                    duration_value=3,
                    program_type='GP',
                ).order_by('pk').first()
            if pkg is None and name == 'Gym Workout' and months == 2:
                pkg = MembershipPackage.objects.filter(name__iexact='Gym Workout', duration_value=2).order_by('pk').first()
            if pkg is None:
                pkg = MembershipPackage(name=name, duration_value=months, duration_unit=MembershipPackage.UNIT_MONTHS)
            pkg.name = name
            pkg.duration_value = months
            pkg.duration_unit = MembershipPackage.UNIT_MONTHS
            pkg.session_limit = sessions
            pkg.rack_rate = price_d
            pkg.base_rate = price_d
            pkg.is_active = active
            pkg.program_type = program
            pkg.category = category
            pkg.sort_order = sort_base.get(category, 200) + index
            pkg.save()
            catalogue_ids.add(pkg.pk)
            by_key[(program, months)] = pkg
            self.stdout.write(f'package {pkg.pk} {name} {months}m ₹{price_d} active={active}')

        extras = MembershipPackage.objects.exclude(pk__in=catalogue_ids)
        deactivated = 0
        for pkg in extras:
            if pkg.is_active:
                pkg.is_active = False
                pkg.save(update_fields=['is_active', 'updated_at'])
                deactivated += 1
                self.stdout.write(f'deactivated extra {pkg.pk} {pkg.name}')
        self.stdout.write(f'extras_deactivated={deactivated}')

        moved = 0
        for mm in MemberMembership.objects.select_related('package').iterator():
            if mm.package_id and mm.package.duration_unit == MembershipPackage.UNIT_DAYS:
                continue
            months = _months(mm.start_date, mm.end_date)
            if not months:
                continue
            program = 'PP' if mm.program_type == 'PP' else 'GP'
            target = by_key.get((program, months))
            if target and mm.package_id != target.pk:
                mm.package = target
                mm.save(update_fields=['package'])
                moved += 1
        self.stdout.write(f'retagged={moved}')
