from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0081_notify_masters_default_off'),
    ]

    operations = [
        migrations.AddField(
            model_name='membersmslog',
            name='message',
            field=models.TextField(
                blank=True,
                default='',
                help_text='Rendered SMS body as sent (GymOWl SMS Report parity).',
            ),
        ),
    ]
