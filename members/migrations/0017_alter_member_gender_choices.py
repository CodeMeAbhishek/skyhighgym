from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0016_member_gender'),
    ]

    operations = [
        migrations.AlterField(
            model_name='member',
            name='gender',
            field=models.CharField(
                blank=True,
                choices=[
                    ('male', 'Male'),
                    ('female', 'Female'),
                    ('other', 'Other'),
                    ('prefer_not', 'Prefer not to say'),
                ],
                help_text='Optional member gender',
                max_length=16,
                null=True,
                verbose_name='Gender',
            ),
        ),
    ]
