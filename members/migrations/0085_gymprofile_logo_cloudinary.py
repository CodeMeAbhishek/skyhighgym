from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0084_employee_default_inactive'),
    ]

    operations = [
        migrations.AddField(
            model_name='gymprofilesettings',
            name='logo_cloudinary_id',
            field=models.CharField(
                blank=True,
                default='',
                help_text='Cloudinary public_id for gym logo (survives Render deploys).',
                max_length=255,
            ),
        ),
        migrations.AlterField(
            model_name='gymprofilesettings',
            name='logo',
            field=models.ImageField(
                blank=True,
                help_text='Legacy local logo (desk/EXE). Prefer logo_cloudinary_id on web.',
                null=True,
                upload_to='gym/logo/',
            ),
        ),
    ]
