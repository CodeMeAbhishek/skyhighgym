"""Put GymOWl package prices on the sale list and file memberships by real length."""
from __future__ import annotations

from decimal import Decimal

from django.core.management.base import BaseCommand

from members.models import MemberMembership, MembershipPackage

# GymOWl rake_price (list) + base_price (hard floor). Active GT bases are ₹1 by design.
CATALOGUE = [
    # name, months, sessions, rack, base, active, program, category
    ('GYM WORKOUT', 1, 25, '3000', '1', True, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('GYM WORKOUT', 3, 75, '7000', '1', True, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('GYM WORKOUT', 6, 150, '11000', '1', True, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('GYM WORKOUT', 12, 300, '18000', '1', True, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('Gym Workout', 2, 50, '6000', '6000', False, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('GYM WORKOUT', 8, 200, '13000', '9500', False, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('GYM WORKOUT', 13, 325, '13000', '1', False, 'GP', MembershipPackage.CATEGORY_GENERAL),
    ('Personal Training', 1, 12, '9000', '6000', True, 'PP', MembershipPackage.CATEGORY_PT),
    ('Personal Training', 2, 24, '18000', '16000', True, 'PP', MembershipPackage.CATEGORY_PT),
    ('Personal Training', 3, 36, '25000', '25000', True, 'PP', MembershipPackage.CATEGORY_PT),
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
    help = (
        'Sync GymOWl package catalogue onto SHG. '
        'Use --delete-extras to remove packages that are not in GymOWl.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--delete-extras',
            action='store_true',
            help=(
                'Hard-delete packages not in the GymOWl catalogue after retagging '
                'memberships onto the matching catalogue row (FK is SET_NULL).'
            ),
        )

    def handle(self, *args, **options):
        delete_extras = bool(options.get('delete_extras'))
        by_key = {}
        catalogue_ids = set()
        # Display order: 1..n by duration within each category (shortest first).
        sort_by_category = {}
        for name, months, sessions, rack, base, active, program, category in CATALOGUE:
            rack_d = Decimal(rack)
            base_d = Decimal(base)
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
            pkg.rack_rate = rack_d
            pkg.base_rate = base_d
            pkg.is_active = active
            pkg.program_type = program
            pkg.category = category
            pkg.save()
            catalogue_ids.add(pkg.pk)
            by_key[(program, months)] = pkg
            sort_by_category.setdefault(category, []).append(pkg)
            self.stdout.write(
                f'package {pkg.pk} {name} {months}m rack=₹{rack_d} base=₹{base_d} active={active}'
            )

        for _category, pkgs in sort_by_category.items():
            pkgs.sort(key=lambda p: (p.duration_value, p.name, p.pk))
            for index, pkg in enumerate(pkgs, start=1):
                if pkg.sort_order != index:
                    pkg.sort_order = index
                    pkg.save(update_fields=['sort_order', 'updated_at'])
                self.stdout.write(f'  sort {pkg.pk} → {index}')

        # Retag memberships onto catalogue packages before deactivating/deleting extras.
        moved = 0
        for mm in MemberMembership.all_objects.select_related('package').iterator():
            if mm.package_id and mm.package.duration_unit == MembershipPackage.UNIT_DAYS:
                continue
            months = _months(mm.start_date, mm.end_date)
            if not months:
                # Fall back: Imported Plan / seed month packages with no span → 1m GP
                if mm.package_id and mm.package_id not in catalogue_ids:
                    target = by_key.get(('PP' if mm.program_type == 'PP' else 'GP', 1))
                    if target and mm.package_id != target.pk:
                        mm.package = target
                        mm.save(update_fields=['package'])
                        moved += 1
                continue
            program = 'PP' if mm.program_type == 'PP' else 'GP'
            target = by_key.get((program, months))
            if target and mm.package_id != target.pk:
                mm.package = target
                mm.save(update_fields=['package'])
                moved += 1
        self.stdout.write(f'retagged={moved}')

        extras = list(MembershipPackage.objects.exclude(pk__in=catalogue_ids))
        if delete_extras:
            deleted = 0
            for pkg in extras:
                self.stdout.write(f'deleting extra {pkg.pk} {pkg.name}')
                pkg.delete()
                deleted += 1
            self.stdout.write(f'extras_deleted={deleted}')
        else:
            deactivated = 0
            for pkg in extras:
                if pkg.is_active:
                    pkg.is_active = False
                    pkg.save(update_fields=['is_active', 'updated_at'])
                    deactivated += 1
                    self.stdout.write(f'deactivated extra {pkg.pk} {pkg.name}')
            self.stdout.write(f'extras_deactivated={deactivated}')
