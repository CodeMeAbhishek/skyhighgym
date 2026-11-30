from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0036_paymenthistory_upgrade_type'),
    ]

    operations = [
        migrations.AlterField(
            model_name='paymenthistory',
            name='payment_type',
            field=models.CharField(
                choices=[
                    ('GYM', 'Gym'),
                    ('PP', 'Personal Programme'),
                    ('FREEZE', 'Freeze charge'),
                    ('UPGRADE', 'Membership upgrade'),
                    ('RESALE', 'Membership resale'),
                ],
                default='GYM',
                max_length=10,
            ),
        ),
    ]
