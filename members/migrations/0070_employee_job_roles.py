from django.db import migrations, models


def copy_job_role_into_job_roles(apps, schema_editor):
    Employee = apps.get_model('members', 'Employee')
    for emp in Employee.objects.all().iterator():
        role = (emp.job_role or 'general_trainer').strip() or 'general_trainer'
        emp.job_roles = [role]
        emp.save(update_fields=['job_roles'])


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0069_employee_is_device_blocked'),
    ]

    operations = [
        migrations.AddField(
            model_name='employee',
            name='job_roles',
            field=models.JSONField(
                blank=True,
                default=list,
                help_text='List of job role slugs (e.g. front_desk + personal_trainer).',
            ),
        ),
        migrations.RunPython(copy_job_role_into_job_roles, noop_reverse),
    ]
