# Generated manually for receipt-lag outbox (PendingSaleDeviceSync).

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0092_vault_pin_per_user'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='PendingSaleDeviceSync',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('membership_id', models.PositiveIntegerField(blank=True, null=True)),
                ('payment_id', models.PositiveIntegerField(blank=True, null=True)),
                ('enroll_mode', models.CharField(
                    choices=[
                        ('new', 'New member'),
                        ('renewal', 'Renewal / upgrade'),
                        ('transfer', 'Transfer'),
                    ],
                    default='renewal',
                    max_length=16,
                )),
                ('detail', models.CharField(blank=True, default='', max_length=255)),
                ('status', models.CharField(
                    choices=[
                        ('pending', 'Pending'),
                        ('done', 'Done'),
                        ('skipped', 'Skipped'),
                        ('failed', 'Failed'),
                    ],
                    db_index=True,
                    default='pending',
                    max_length=16,
                )),
                ('attempts', models.PositiveSmallIntegerField(default=0)),
                ('last_error', models.TextField(blank=True, default='')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('processed_at', models.DateTimeField(blank=True, null=True)),
                ('member', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='pending_sale_device_syncs',
                    to='members.member',
                )),
                ('requested_by', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='pending_sale_device_syncs',
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={
                'ordering': ['created_at', 'pk'],
            },
        ),
        migrations.AddIndex(
            model_name='pendingsaledevicesync',
            index=models.Index(fields=['status', 'created_at'], name='members_psds_st_cr_idx'),
        ),
    ]
