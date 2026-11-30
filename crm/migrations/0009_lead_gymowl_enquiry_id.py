from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('crm', '0008_trial_slot_calendar'),
    ]

    operations = [
        migrations.AddField(
            model_name='lead',
            name='gymowl_enquiry_id',
            field=models.PositiveBigIntegerField(
                blank=True,
                db_index=True,
                help_text='GymOWl enquiry ID when imported',
                null=True,
                unique=True,
            ),
        ),
    ]
