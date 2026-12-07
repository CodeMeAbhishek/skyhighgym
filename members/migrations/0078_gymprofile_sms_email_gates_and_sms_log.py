from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0077_sales_consultant_job_role'),
    ]

    operations = [
        migrations.AddField(
            model_name='gymprofilesettings',
            name='allow_sms',
            field=models.BooleanField(
                default=False,
                help_text='Master: auto TextBee SMS to members (payment / thank-you / due / birthday).',
            ),
        ),
        migrations.AddField(
            model_name='gymprofilesettings',
            name='allow_email',
            field=models.BooleanField(
                default=True,
                help_text='Master: auto email to members (gated further by notify_* flags).',
            ),
        ),
        migrations.AddField(
            model_name='gymprofilesettings',
            name='allow_owner_sms',
            field=models.BooleanField(
                default=True,
                help_text='Master: TextBee SMS to gym owner phones on new member / payment events.',
            ),
        ),
        migrations.AddField(
            model_name='gymprofilesettings',
            name='allow_owner_email',
            field=models.BooleanField(
                default=True,
                help_text='Master: email gym owners on new member / payment / expiry digest events.',
            ),
        ),
        migrations.CreateModel(
            name='MemberSmsLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(
                    choices=[
                        ('new', 'New membership payment'),
                        ('renew', 'Renew / resale payment'),
                        ('upgrade', 'Upgrade payment'),
                        ('thank_you', 'Thank you for visiting'),
                        ('due', 'Membership due reminder'),
                        ('birthday', 'Birthday wish'),
                    ],
                    max_length=16,
                )),
                ('ref_key', models.CharField(
                    help_text='Dedupe key: payment id, membership:due, or birthday year.',
                    max_length=64,
                )),
                ('phone', models.CharField(blank=True, default='', max_length=20)),
                ('batch_id', models.CharField(blank=True, default='', max_length=128)),
                ('sent_at', models.DateTimeField(auto_now_add=True)),
                ('member', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='sms_logs',
                    to='members.member',
                )),
            ],
            options={
                'ordering': ['-sent_at'],
            },
        ),
        migrations.AddConstraint(
            model_name='membersmslog',
            constraint=models.UniqueConstraint(
                fields=('member', 'kind', 'ref_key'),
                name='uniq_member_sms_kind_ref',
            ),
        ),
        migrations.AddIndex(
            model_name='membersmslog',
            index=models.Index(fields=['kind', 'sent_at'], name='members_mem_kind_sent_idx'),
        ),
    ]
