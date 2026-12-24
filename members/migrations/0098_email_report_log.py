from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0097_restore_invoice_share_token'),
    ]

    operations = [
        migrations.AddField(
            model_name='membernotifylog',
            name='subject',
            field=models.CharField(blank=True, default='', max_length=200),
        ),
        migrations.AlterField(
            model_name='membernotifylog',
            name='kind',
            field=models.CharField(
                choices=[
                    ('new', 'New membership payment'),
                    ('renew', 'Renew / resale payment'),
                    ('upgrade', 'Upgrade payment'),
                    ('balance', 'Balance / collect dues'),
                    ('thank_you', 'Thank you for visiting'),
                    ('due', 'Membership due reminder'),
                    ('birthday', 'Birthday wish'),
                    ('followup', 'Attendance follow-up reminder'),
                    ('sale_job', 'Sale notify job'),
                    ('invoice', 'Invoice email'),
                    ('plan', 'Fitness plan email'),
                    ('bulk', 'Bulk member email'),
                    ('bounce', 'Bounce / failed delivery'),
                    ('digest', 'Owner expiry digest'),
                ],
                max_length=32,
            ),
        ),
    ]
