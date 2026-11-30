from django.db import migrations, models


def mark_known_secondary(apps, schema_editor):
    Device = apps.get_model('members', 'Device')
    # Current gym desk reader is the secondary unit (GymOWl device_type S intent).
    Device.objects.filter(serial_number='NCD8250200425').update(device_type='S')


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0038_member_blood_group'),
    ]

    operations = [
        migrations.AddField(
            model_name='device',
            name='device_type',
            field=models.CharField(
                blank=True,
                choices=[
                    ('P', 'Primary (P)'),
                    ('S', 'Secondary (S)'),
                    ('T', 'Tertiary (T)'),
                    ('Q', 'Quaternary (Q)'),
                ],
                default='',
                help_text='Header label (P/S/…). Secondary door readers should be S.',
                max_length=1,
            ),
        ),
        migrations.RunPython(mark_known_secondary, noop_reverse),
    ]
