# Device registry, DeviceUserMapping, and Member.phone → E.164

import re

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


def _ten_digit(raw):
    digits = re.sub(r'\D', '', str(raw or '').strip())
    if not digits:
        return None
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    if len(digits) != 10:
        return None
    return digits


def migrate_phones_to_e164(apps, schema_editor):
    Member = apps.get_model('members', 'Member')
    for member in Member.objects.all().iterator():
        ten = _ten_digit(member.phone)
        if not ten:
            if member.phone not in (None, ''):
                member.phone = None
                member.save(update_fields=['phone'])
            continue
        e164 = f'+91{ten}'
        if member.phone != e164:
            member.phone = e164
            member.save(update_fields=['phone'])


def reverse_phones_to_ten_digit(apps, schema_editor):
    Member = apps.get_model('members', 'Member')
    for member in Member.objects.all().iterator():
        ten = _ten_digit(member.phone)
        if ten and member.phone != ten:
            member.phone = ten
            member.save(update_fields=['phone'])


def backfill_device_user_mappings(apps, schema_editor):
    Member = apps.get_model('members', 'Member')
    DeviceUserMapping = apps.get_model('members', 'DeviceUserMapping')
    now = timezone.now()
    for member in Member.objects.exclude(phone__isnull=True).exclude(phone='').iterator():
        pin = _ten_digit(member.phone)
        if not pin:
            continue
        if DeviceUserMapping.objects.filter(device_user_id=pin, is_active=True).exists():
            continue
        DeviceUserMapping.objects.create(
            device=None,
            member_id=member.pk,
            device_user_id=pin,
            mapping_source='MIGRATION',
            is_active=True,
            linked_at=now,
        )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('members', '0022_punchlog_and_unique_phone'),
    ]

    operations = [
        migrations.CreateModel(
            name='Device',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('serial_number', models.CharField(max_length=100, unique=True)),
                ('name', models.CharField(blank=True, default='', max_length=100)),
                ('model', models.CharField(blank=True, default='', max_length=100)),
                ('is_active', models.BooleanField(default=True)),
                ('last_seen_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'verbose_name': 'Device',
                'verbose_name_plural': 'Devices',
                'ordering': ['name', 'serial_number'],
            },
        ),
        migrations.CreateModel(
            name='DeviceUserMapping',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('device_user_id', models.CharField(db_index=True, help_text='Numeric terminal User ID / PIN (typically 10-digit phone)', max_length=50)),
                ('mapping_source', models.CharField(choices=[('MIGRATION', 'Migration'), ('REGISTRATION', 'Registration'), ('MANUAL_LINK', 'Manual link')], default='MIGRATION', max_length=32)),
                ('is_active', models.BooleanField(default=True)),
                ('linked_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('device', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='user_mappings', to='members.device')),
                ('linked_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='device_user_mappings', to=settings.AUTH_USER_MODEL)),
                ('member', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='device_mappings', to='members.member')),
            ],
            options={
                'verbose_name': 'Device user mapping',
                'verbose_name_plural': 'Device user mappings',
                'ordering': ['-updated_at'],
            },
        ),
        migrations.AlterField(
            model_name='member',
            name='phone',
            field=models.CharField(blank=True, help_text='E.164 phone (+91XXXXXXXXXX). Terminal PIN is stored separately via DeviceUserMapping.', max_length=20, null=True),
        ),
        migrations.AddIndex(
            model_name='deviceusermapping',
            index=models.Index(fields=['member', 'is_active'], name='dum_member_active_idx'),
        ),
        migrations.AddConstraint(
            model_name='deviceusermapping',
            constraint=models.UniqueConstraint(condition=models.Q(('device__isnull', False)), fields=('device', 'device_user_id'), name='uniq_device_user_id_per_device'),
        ),
        migrations.AddConstraint(
            model_name='deviceusermapping',
            constraint=models.UniqueConstraint(condition=models.Q(('is_active', True)), fields=('device_user_id',), name='uniq_active_device_user_id'),
        ),
        migrations.RunPython(migrate_phones_to_e164, reverse_phones_to_ten_digit),
        migrations.RunPython(backfill_device_user_mappings, noop_reverse),
    ]
