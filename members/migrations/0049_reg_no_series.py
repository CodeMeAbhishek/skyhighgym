from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0048_payment_invoice_line'),
    ]

    operations = [
        migrations.CreateModel(
            name='RegNoSeries',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.CharField(max_length=16, unique=True)),
                ('next_number', models.PositiveIntegerField(default=1)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Registration number series',
                'verbose_name_plural': 'Registration number series',
            },
        ),
    ]
