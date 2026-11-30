import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('members', '0030_memberplan_kind'),
    ]

    operations = [
        migrations.CreateModel(
            name='MemberReportCard',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('recorded_on', models.DateField(db_index=True)),
                ('age', models.PositiveSmallIntegerField()),
                ('height_cm', models.DecimalField(decimal_places=1, max_digits=5)),
                ('weight_kg', models.DecimalField(decimal_places=1, max_digits=5)),
                ('skeletal_muscles', models.DecimalField(decimal_places=2, max_digits=6)),
                ('body_fat_percent', models.DecimalField(decimal_places=2, max_digits=5)),
                ('visceral_fat', models.DecimalField(decimal_places=2, max_digits=5)),
                ('bmi', models.DecimalField(decimal_places=2, max_digits=5)),
                ('left_thigh_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('right_thigh_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('shoulder_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('left_bicep_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('right_bicep_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('left_calf_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('right_calf_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('left_forearm_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('right_forearm_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('chest_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('hips_cm', models.DecimalField(decimal_places=2, help_text='Glutes', max_digits=6)),
                ('waist_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('neck_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('back_cm', models.DecimalField(decimal_places=2, max_digits=6)),
                ('notes', models.TextField(blank=True, default='')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('created_by', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='created_report_cards',
                    to=settings.AUTH_USER_MODEL,
                )),
                ('member', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='report_cards',
                    to='members.member',
                )),
            ],
            options={
                'verbose_name': 'Member report card',
                'verbose_name_plural': 'Member report cards',
                'ordering': ['-recorded_on', '-pk'],
            },
        ),
        migrations.AddIndex(
            model_name='memberreportcard',
            index=models.Index(fields=['member', '-recorded_on'], name='mrc_member_date_idx'),
        ),
    ]
