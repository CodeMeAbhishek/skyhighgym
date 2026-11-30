from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0029_remove_workout_card'),
    ]

    operations = [
        migrations.AddField(
            model_name='memberplan',
            name='kind',
            field=models.CharField(
                choices=[
                    ('workout', 'Workout'),
                    ('diet', 'Diet'),
                    ('combined', 'Combined (legacy)'),
                ],
                db_index=True,
                default='combined',
                help_text='workout / diet for new generates; combined = legacy',
                max_length=16,
            ),
        ),
    ]
