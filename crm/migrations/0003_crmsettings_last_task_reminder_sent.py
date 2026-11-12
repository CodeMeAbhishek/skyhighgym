# Generated manually — only add last_task_reminder_sent; sync stale state for fields
# already removed from the DB by 0002 RunPython.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('crm', '0002_alter_leadconversion_options_and_more'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.RemoveField(
                    model_name='crmnote',
                    name='is_important',
                ),
                migrations.RemoveField(
                    model_name='crmnote',
                    name='member',
                ),
                migrations.RemoveField(
                    model_name='crmnote',
                    name='note_type',
                ),
                migrations.RemoveField(
                    model_name='leadconversion',
                    name='member',
                ),
            ],
            database_operations=[],
        ),
        migrations.AddField(
            model_name='crmsettings',
            name='last_task_reminder_sent',
            field=models.DateTimeField(
                blank=True,
                help_text='Last time daily CRM task/follow-up reminder digests were sent from the app',
                null=True,
            ),
        ),
    ]
