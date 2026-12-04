from django.db import migrations, models


def backfill_employee_type(apps, schema_editor):
    Employee = apps.get_model('members', 'Employee')
    for emp in Employee.objects.all().iterator():
        has_shift = bool(
            emp.shift1_in_time or emp.shift1_out_time
            or emp.shift2_in_time or emp.shift2_out_time
        )
        emp.employee_type = 'shift_time' if has_shift else 'full_time'
        emp.save(update_fields=['employee_type'])


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0070_employee_job_roles'),
    ]

    operations = [
        migrations.AddField(
            model_name='employee',
            name='employee_type',
            field=models.CharField(
                choices=[('full_time', 'Full Time'), ('shift_time', 'Shift Time')],
                db_index=True,
                default='full_time',
                help_text='Full Time = no fixed shift windows; Shift Time = Shift 1/2 templates.',
                max_length=16,
            ),
        ),
        migrations.RunPython(backfill_employee_type, noop_reverse),
    ]
