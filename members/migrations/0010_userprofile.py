# Generated manually for SHG rebrand account setup

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('members', '0009_add_transfer_fields'),
    ]

    operations = [
        migrations.CreateModel(
            name='UserProfile',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('account_type', models.CharField(choices=[('admin', 'Admin'), ('staff', 'Staff'), ('developer', 'Developer')], max_length=20)),
                ('credentials_configured', models.BooleanField(default=False, help_text='False until the user completes first-time username/password setup')),
                ('skip_login_notifications', models.BooleanField(default=False, help_text='If True, login/logout alert emails are not sent for this user')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='profile', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['account_type', 'user__username'],
            },
        ),
    ]
