from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0014_member_photo_cloudinary'),
    ]

    operations = [
        migrations.AddField(
            model_name='member',
            name='email_verified',
            field=models.BooleanField(
                default=False,
                help_text='True when the member email was confirmed via OTP (when that feature is enabled).',
            ),
        ),
        migrations.AddField(
            model_name='member',
            name='email_verified_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name='SecuritySettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('member_email_otp_enabled', models.BooleanField(
                    default=False,
                    help_text=(
                        'When enabled, staff must verify a member email with a one-time code '
                        'sent to that address before it can be saved. Soft format/MX checks '
                        'always run regardless of this setting.'
                    ),
                )),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
        ),
    ]
