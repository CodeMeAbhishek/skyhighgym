from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0068_scheduled_block_payment_due'),
    ]

    operations = [
        migrations.AddField(
            model_name='employee',
            name='is_device_blocked',
            field=models.BooleanField(
                default=False,
                help_text='Software flag for Essl/device deny (Block from Essl). Owners are never blocked via UI.',
            ),
        ),
    ]
