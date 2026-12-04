"""Set package display order to 1..n by duration within each category."""

from django.db import migrations


def forwards(apps, schema_editor):
    MembershipPackage = apps.get_model('members', 'MembershipPackage')
    categories = (
        MembershipPackage.objects.order_by('category')
        .values_list('category', flat=True)
        .distinct()
    )
    for category in categories:
        pkgs = list(
            MembershipPackage.objects.filter(category=category).order_by(
                'duration_unit',
                'duration_value',
                'name',
                'pk',
            )
        )
        for index, pkg in enumerate(pkgs, start=1):
            if pkg.sort_order != index:
                pkg.sort_order = index
                pkg.save(update_fields=['sort_order', 'updated_at'])


def backwards(apps, schema_editor):
    # Previous seed used GT base 10 + catalogue index, PT base 100 + index.
    # Not reconstructed precisely; leave values as-is on reverse.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0073_sync_package_base_rates_gymowl'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
