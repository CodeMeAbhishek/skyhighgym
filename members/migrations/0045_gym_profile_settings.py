# GymOWl Setting → Gym Details parity — DB-backed facility profile singleton.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0044_fy_invoice_prefix'),
    ]

    operations = [
        migrations.CreateModel(
            name='GymProfileSettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(blank=True, default='', max_length=120)),
                ('short_name', models.CharField(blank=True, default='', max_length=32)),
                ('branch', models.CharField(blank=True, default='', max_length=64)),
                ('address', models.TextField(blank=True, default='')),
                ('contact', models.CharField(blank=True, default='', max_length=120)),
                ('tagline', models.CharField(blank=True, default='', max_length=120)),
                ('accent_color', models.CharField(blank=True, default='', max_length=16)),
                (
                    'logo',
                    models.ImageField(
                        blank=True,
                        help_text='Optional uploaded logo. When empty, static GYM_LOGO_STATIC is used.',
                        null=True,
                        upload_to='gym/logo/',
                    ),
                ),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Gym Details',
                'verbose_name_plural': 'Gym Details',
            },
        ),
    ]
