from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0037_paymenthistory_resale_type'),
    ]

    operations = [
        migrations.AddField(
            model_name='member',
            name='blood_group',
            field=models.CharField(
                blank=True,
                choices=[
                    ('A+', 'A+'),
                    ('A-', 'A-'),
                    ('B+', 'B+'),
                    ('B-', 'B-'),
                    ('AB+', 'AB+'),
                    ('AB-', 'AB-'),
                    ('O+', 'O+'),
                    ('O-', 'O-'),
                    ('Unknown', 'Unknown'),
                ],
                default='',
                help_text='Shown on member ID card when set',
                max_length=8,
                verbose_name='Blood group',
            ),
        ),
    ]
