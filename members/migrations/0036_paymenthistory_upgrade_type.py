from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0035_freeze_p0_p2_device_block'),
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
                ],
                default='GYM',
                max_length=10,
            ),
        ),
    ]
