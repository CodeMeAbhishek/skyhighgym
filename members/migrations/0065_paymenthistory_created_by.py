# Generated manually for PaymentHistory.created_by (invoice staff tracking)

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def backfill_created_by_from_audit(apps, schema_editor):
    """Best-effort: seed created_by from the earliest PaymentHistory CREATE audit row."""
    PaymentHistory = apps.get_model('members', 'PaymentHistory')
    AuditLog = apps.get_model('members', 'AuditLog')
    logs = (
        AuditLog.objects.filter(
            model_name='PaymentHistory',
            action='CREATE',
            changed_by_id__isnull=False,
        )
        .order_by('changed_at', 'pk')
        .values_list('object_id', 'changed_by_id')
    )
    seen = set()
    updates = []
    for object_id, changed_by_id in logs:
        if not object_id or object_id in seen:
            continue
        seen.add(object_id)
        try:
            pk = int(object_id)
        except (TypeError, ValueError):
            continue
        updates.append((pk, changed_by_id))
    for pk, changed_by_id in updates:
        PaymentHistory.objects.filter(pk=pk, created_by_id__isnull=True).update(
            created_by_id=changed_by_id
        )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('members', '0064_devicepinuser_device_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='paymenthistory',
            name='created_by',
            field=models.ForeignKey(
                blank=True,
                help_text='Staff user who created this payment / invoice',
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='recorded_payments',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(backfill_created_by_from_audit, noop_reverse),
    ]
