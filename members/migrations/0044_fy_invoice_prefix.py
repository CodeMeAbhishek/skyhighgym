# Generated manually for GymOWl-style FY invoice series (PREFIX/YYYY-YY/N).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0043_invoice_terms_template_size'),
    ]

    operations = [
        migrations.AddField(
            model_name='gymtaxsettings',
            name='invoice_prefix',
            field=models.CharField(
                blank=True,
                default='SHGF',
                help_text='Bill series prefix for new invoices (GymOWl-style PREFIX/FY/N). Default SHGF.',
                max_length=16,
                verbose_name='Invoice prefix',
            ),
        ),
        migrations.AlterField(
            model_name='invoiceseries',
            name='prefix',
            field=models.CharField(default='SHGF', max_length=16),
        ),
    ]
