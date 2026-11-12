# Phase 1: indexes for hot membership/payment list lookups (remote Postgres).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0018_attendancerecord'),
    ]

    operations = [
        migrations.AddIndex(
            model_name='membermembership',
            index=models.Index(fields=['member', 'end_date'], name='mm_member_end_idx'),
        ),
        migrations.AddIndex(
            model_name='membermembership',
            index=models.Index(
                fields=['membership_type', 'program_type', 'end_date'],
                name='mm_type_prog_end_idx',
            ),
        ),
        migrations.AddIndex(
            model_name='membermembership',
            index=models.Index(fields=['end_date'], name='mm_end_date_idx'),
        ),
        migrations.AddIndex(
            model_name='paymenthistory',
            index=models.Index(fields=['member', 'payment_date'], name='ph_member_date_idx'),
        ),
        migrations.AddIndex(
            model_name='paymenthistory',
            index=models.Index(
                fields=['member', 'payment_type', 'payment_date'],
                name='ph_member_type_date_idx',
            ),
        ),
    ]
