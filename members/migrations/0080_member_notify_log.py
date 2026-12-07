from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0079_gymprofile_allow_owner_login_email'),
    ]

    operations = [
        migrations.CreateModel(
            name='MemberNotifyLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('channel', models.CharField(
                    choices=[('sms', 'SMS'), ('email', 'Email'), ('owner_email', 'Owner email')],
                    max_length=16,
                )),
                ('kind', models.CharField(
                    choices=[
                        ('new', 'New membership payment'),
                        ('renew', 'Renew / resale payment'),
                        ('upgrade', 'Upgrade payment'),
                        ('thank_you', 'Thank you for visiting'),
                        ('due', 'Membership due reminder'),
                        ('birthday', 'Birthday wish'),
                        ('sale_job', 'Sale notify job'),
                    ],
                    max_length=16,
                )),
                ('ref_key', models.CharField(blank=True, default='', max_length=64)),
                ('status', models.CharField(
                    choices=[
                        ('queued', 'Queued'),
                        ('sent', 'Sent'),
                        ('skipped', 'Skipped'),
                        ('failed', 'Failed'),
                    ],
                    max_length=16,
                )),
                ('recipient', models.CharField(blank=True, default='', max_length=254)),
                ('detail', models.TextField(blank=True, default='')),
                ('payment_id', models.PositiveIntegerField(blank=True, null=True)),
                ('membership_id', models.PositiveIntegerField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('member', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='notify_logs',
                    to='members.member',
                )),
            ],
            options={
                'ordering': ['-created_at'],
            },
        ),
        migrations.AddIndex(
            model_name='membernotifylog',
            index=models.Index(fields=['channel', 'status', 'created_at'], name='members_mem_channel_75dd1d_idx'),
        ),
        migrations.AddIndex(
            model_name='membernotifylog',
            index=models.Index(fields=['member', 'created_at'], name='members_mem_member__5e1801_idx'),
        ),
        migrations.AddIndex(
            model_name='membernotifylog',
            index=models.Index(fields=['ref_key', 'created_at'], name='members_mem_ref_key_194557_idx'),
        ),
    ]
