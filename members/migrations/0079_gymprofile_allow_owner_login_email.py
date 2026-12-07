from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0078_gymprofile_sms_email_gates_and_sms_log'),
    ]

    operations = [
        migrations.AddField(
            model_name='gymprofilesettings',
            name='allow_owner_login_email',
            field=models.BooleanField(
                default=True,
                help_text='Email owners when staff/admin log in or log out (login alerts).',
            ),
        ),
    ]
