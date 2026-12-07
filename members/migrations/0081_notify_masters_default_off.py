from django.db import migrations, models


def notify_masters_off(apps, schema_editor):
    GymProfileSettings = apps.get_model('members', 'GymProfileSettings')
    GymProfileSettings.objects.filter(pk=1).update(
        allow_sms=False,
        allow_email=False,
        allow_owner_email=False,
        allow_owner_login_email=False,
        allow_owner_sms=False,
    )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0080_member_notify_log'),
    ]

    operations = [
        migrations.AlterField(
            model_name='gymprofilesettings',
            name='allow_email',
            field=models.BooleanField(
                default=False,
                help_text='Master: auto email to members (gated further by notify_* flags). Off by default.',
            ),
        ),
        migrations.AlterField(
            model_name='gymprofilesettings',
            name='allow_owner_email',
            field=models.BooleanField(
                default=False,
                help_text='Master: email gym owners on new member / payment / expiry digest. Off by default.',
            ),
        ),
        migrations.AlterField(
            model_name='gymprofilesettings',
            name='allow_owner_login_email',
            field=models.BooleanField(
                default=False,
                help_text='Email owners when staff/admin log in or log out. Off by default.',
            ),
        ),
        migrations.AlterField(
            model_name='gymprofilesettings',
            name='allow_owner_sms',
            field=models.BooleanField(
                default=False,
                help_text='Unused — owner alerts are email-only. Kept for older rows.',
            ),
        ),
        migrations.AlterField(
            model_name='gymprofilesettings',
            name='allow_sms',
            field=models.BooleanField(
                default=False,
                help_text='Master: auto SMS to members (payment / thank-you / due / birthday). Off by default.',
            ),
        ),
        migrations.RunPython(notify_masters_off, noop_reverse),
    ]
