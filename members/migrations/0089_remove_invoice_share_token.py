# Generated manually — drop public SMS invoice share tokens.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0088_member_photo_version'),
    ]

    operations = [
        migrations.DeleteModel(
            name='InvoiceShareToken',
        ),
    ]
