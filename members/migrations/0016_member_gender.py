from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0015_securitysettings_member_email_verified'),
    ]

    operations = [
        migrations.AddField(
            model_name='member',
            name='gender',
            field=models.CharField(
                blank=True,
                choices=[('male', 'Male'), ('female', 'Female')],
                help_text='Male or Female',
                max_length=10,
                null=True,
                verbose_name='Gender',
            ),
        ),
    ]
