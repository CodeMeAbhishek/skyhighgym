"""Align MembershipPackage rack/base rates with GymOWl catalogue (2026-12-04).

Match key: category + duration_value (months) + session_limit.
Rack stays the list/MRP price; Base becomes the GymOWl minimum floor
(₹1 on most active GT plans; real floors on PT and some inactive GT).
"""

from decimal import Decimal

from django.db import migrations, models


# (category, duration_value, session_limit) -> (rack, base)
GYMOWL_RATES = {
    ('GENERAL_TRAINING', 1, 25): (Decimal('3000.00'), Decimal('1.00')),
    ('GENERAL_TRAINING', 2, 50): (Decimal('6000.00'), Decimal('6000.00')),
    ('GENERAL_TRAINING', 3, 75): (Decimal('7000.00'), Decimal('1.00')),
    ('GENERAL_TRAINING', 6, 150): (Decimal('11000.00'), Decimal('1.00')),
    ('GENERAL_TRAINING', 8, 200): (Decimal('13000.00'), Decimal('9500.00')),
    ('GENERAL_TRAINING', 12, 300): (Decimal('18000.00'), Decimal('1.00')),
    ('GENERAL_TRAINING', 13, 325): (Decimal('13000.00'), Decimal('1.00')),
    ('PT', 1, 12): (Decimal('9000.00'), Decimal('6000.00')),
    ('PT', 2, 24): (Decimal('18000.00'), Decimal('16000.00')),
    ('PT', 3, 36): (Decimal('25000.00'), Decimal('25000.00')),
}


def forwards(apps, schema_editor):
    MembershipPackage = apps.get_model('members', 'MembershipPackage')
    for pkg in MembershipPackage.objects.all():
        key = (pkg.category, pkg.duration_value, pkg.session_limit)
        rates = GYMOWL_RATES.get(key)
        if not rates:
            continue
        rack, base = rates
        changed = False
        if pkg.rack_rate != rack:
            pkg.rack_rate = rack
            changed = True
        if pkg.base_rate != base:
            pkg.base_rate = base
            changed = True
        if changed:
            pkg.save(update_fields=['rack_rate', 'base_rate', 'updated_at'])


def backwards(apps, schema_editor):
    # Restore previous SHG state where base == rack for these catalogue rows.
    MembershipPackage = apps.get_model('members', 'MembershipPackage')
    for pkg in MembershipPackage.objects.all():
        key = (pkg.category, pkg.duration_value, pkg.session_limit)
        rates = GYMOWL_RATES.get(key)
        if not rates:
            continue
        rack, _base = rates
        pkg.rack_rate = rack
        pkg.base_rate = rack
        pkg.save(update_fields=['rack_rate', 'base_rate', 'updated_at'])


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0072_employee_type_help_text'),
    ]

    operations = [
        migrations.AlterField(
            model_name='membershippackage',
            name='base_rate',
            field=models.DecimalField(
                decimal_places=2,
                help_text='Minimum authorized sell price (hard floor after discount)',
                max_digits=10,
            ),
        ),
        migrations.AlterField(
            model_name='membershippackage',
            name='rack_rate',
            field=models.DecimalField(
                decimal_places=2,
                help_text='List / MRP price shown on the catalogue and used as the default sale amount',
                max_digits=10,
            ),
        ),
        migrations.RunPython(forwards, backwards),
    ]
