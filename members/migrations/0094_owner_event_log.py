# Owner mobile notification inbox: durable event log + per-recipient rows.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def backfill_sms_logs(apps, schema_editor):
    MemberSmsLog = apps.get_model('members', 'MemberSmsLog')
    OwnerEventLog = apps.get_model('members', 'OwnerEventLog')
    OwnerNotification = apps.get_model('members', 'OwnerNotification')
    User = apps.get_model(settings.AUTH_USER_MODEL)
    Member = apps.get_model('members', 'Member')
    UserRole = apps.get_model('members', 'UserRole')
    Role = apps.get_model('members', 'Role')

    member_qs = getattr(Member, 'all_objects', Member._default_manager)
    hidden_ids = set(
        member_qs.filter(is_hidden=True).values_list('pk', flat=True)
    ) if hasattr(Member, 'is_hidden') else set()

    gym_owner_ids = set()
    try:
        owner_role = Role.objects.filter(name='Gym Owner').first()
        if owner_role:
            gym_owner_ids = set(
                UserRole.objects.filter(role=owner_role, is_active=True).values_list('user_id', flat=True)
            )
    except Exception:
        gym_owner_ids = set()

    recipients = []
    for user in User.objects.filter(is_active=True):
        if user.is_superuser or user.pk in gym_owner_ids:
            recipients.append(user)

    kind_labels = {
        'new': 'New membership payment',
        'renew': 'Renew / resale payment',
        'upgrade': 'Upgrade payment',
        'balance': 'Balance / collect dues',
        'thank_you': 'Thank you for visiting',
        'due': 'Membership due reminder',
        'birthday': 'Birthday wish',
    }

    sms_qs = getattr(MemberSmsLog, 'all_objects', MemberSmsLog._default_manager)
    for log in sms_qs.select_related('member').order_by('pk'):
        if log.member_id in hidden_ids:
            continue
        source_key = f'sms:{log.member_id}:{log.kind}:{log.ref_key}'
        if OwnerEventLog.objects.filter(source_key=source_key).exists():
            continue
        member_name = ''
        try:
            member_name = log.member.name or ''
        except Exception:
            member_name = ''
        label = kind_labels.get(log.kind, log.kind)
        event = OwnerEventLog.objects.create(
            kind='sms',
            event='sms_sent',
            status='sent',
            title=f'SMS delivered: {member_name or "Member"}',
            detail=f'{label} · {log.phone or ""}'.strip(' ·'),
            member_id=log.member_id,
            surface='',
            source_key=source_key,
        )
        # Preserve original send time on the backfilled row.
        OwnerEventLog.objects.filter(pk=event.pk).update(created_at=log.sent_at)
        for user in recipients:
            OwnerNotification.objects.get_or_create(
                recipient=user,
                event=event,
                defaults={'created_at': log.sent_at},
            )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0093_pending_sale_device_sync'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='OwnerEventLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(choices=[('login', 'Login'), ('otp', 'OTP'), ('sms', 'SMS')], max_length=16)),
                ('event', models.CharField(max_length=24)),
                ('status', models.CharField(default='info', max_length=16)),
                ('title', models.CharField(max_length=200)),
                ('detail', models.TextField(blank=True, default='')),
                ('surface', models.CharField(blank=True, default='', max_length=16)),
                ('ip_address', models.GenericIPAddressField(blank=True, null=True)),
                ('user_agent', models.TextField(blank=True, default='')),
                ('source_key', models.CharField(blank=True, db_index=True, default='', max_length=96)),
                ('otp_purpose', models.CharField(blank=True, default='', max_length=24)),
                ('otp_code', models.CharField(blank=True, default='', max_length=12)),
                ('otp_consumed_at', models.DateTimeField(blank=True, null=True)),
                ('expires_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='owner_event_logs', to=settings.AUTH_USER_MODEL)),
                ('member', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='owner_event_logs', to='members.member')),
            ],
            options={
                'ordering': ['-created_at', '-id'],
            },
        ),
        migrations.CreateModel(
            name='OwnerNotification',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('read_at', models.DateTimeField(blank=True, null=True)),
                ('event', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='notifications', to='members.ownereventlog')),
                ('recipient', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='owner_notifications', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-created_at', '-id'],
            },
        ),
        migrations.AddIndex(
            model_name='ownereventlog',
            index=models.Index(fields=['kind', 'created_at'], name='members_own_kind_7c1a2e_idx'),
        ),
        migrations.AddIndex(
            model_name='ownereventlog',
            index=models.Index(fields=['event', 'created_at'], name='members_own_event_4b9d11_idx'),
        ),
        migrations.AddIndex(
            model_name='ownereventlog',
            index=models.Index(fields=['otp_purpose', 'created_at'], name='members_own_otp_pur_91aa02_idx'),
        ),
        migrations.AddIndex(
            model_name='ownernotification',
            index=models.Index(fields=['recipient', 'read_at', 'created_at'], name='members_own_recipie_2f8c44_idx'),
        ),
        migrations.AddConstraint(
            model_name='ownernotification',
            constraint=models.UniqueConstraint(fields=('recipient', 'event'), name='uniq_owner_notification_recipient_event'),
        ),
        migrations.RunPython(backfill_sms_logs, noop_reverse),
    ]
