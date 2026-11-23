# MembershipPackage + subscription fields on MemberMembership + payment tax columns

from decimal import Decimal

import django.db.models.deletion
from django.db import migrations, models


def seed_default_packages(apps, schema_editor):
    MembershipPackage = apps.get_model('members', 'MembershipPackage')
    defaults = [
        {
            'name': '1 Day Pass',
            'category': 'GENERAL_TRAINING',
            'duration_value': 1,
            'duration_unit': 'DAYS',
            'rack_rate': Decimal('200.00'),
            'base_rate': Decimal('200.00'),
            'program_type': 'GP',
            'sort_order': 10,
        },
        {
            'name': 'Monthly General',
            'category': 'GENERAL_TRAINING',
            'duration_value': 1,
            'duration_unit': 'MONTHS',
            'rack_rate': Decimal('1500.00'),
            'base_rate': Decimal('1500.00'),
            'program_type': 'GP',
            'sort_order': 20,
        },
        {
            'name': 'Quarterly General',
            'category': 'GENERAL_TRAINING',
            'duration_value': 3,
            'duration_unit': 'MONTHS',
            'rack_rate': Decimal('4000.00'),
            'base_rate': Decimal('4000.00'),
            'program_type': 'GP',
            'sort_order': 30,
        },
        {
            'name': 'Annual General',
            'category': 'GENERAL_TRAINING',
            'duration_value': 12,
            'duration_unit': 'MONTHS',
            'rack_rate': Decimal('12000.00'),
            'base_rate': Decimal('12000.00'),
            'program_type': 'GP',
            'sort_order': 40,
        },
        {
            'name': 'Monthly Personal Training',
            'category': 'PT',
            'duration_value': 1,
            'duration_unit': 'MONTHS',
            'rack_rate': Decimal('5000.00'),
            'base_rate': Decimal('5000.00'),
            'program_type': 'PP',
            'sort_order': 50,
        },
        {
            'name': 'Quarterly Personal Training',
            'category': 'PT',
            'duration_value': 3,
            'duration_unit': 'MONTHS',
            'rack_rate': Decimal('14000.00'),
            'base_rate': Decimal('14000.00'),
            'program_type': 'PP',
            'sort_order': 60,
        },
    ]
    for row in defaults:
        if MembershipPackage.objects.filter(name=row['name']).exists():
            continue
        MembershipPackage.objects.create(
            tax_rate_percent=Decimal('18.00'),
            is_active=True,
            **row,
        )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0023_device_mapping_and_phone_e164'),
    ]

    operations = [
        migrations.CreateModel(
            name='MembershipPackage',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=100)),
                ('category', models.CharField(choices=[('GENERAL_TRAINING', 'General Training'), ('PT', 'Personal Training'), ('COMPLETE_FITNESS', 'Complete Fitness'), ('GROUP_EX', 'Group Exercise')], default='GENERAL_TRAINING', max_length=32)),
                ('duration_value', models.PositiveIntegerField(default=1)),
                ('duration_unit', models.CharField(choices=[('DAYS', 'Days'), ('WEEKS', 'Weeks'), ('MONTHS', 'Months')], default='MONTHS', max_length=16)),
                ('session_limit', models.PositiveIntegerField(blank=True, help_text='Optional session cap (null = unlimited)', null=True)),
                ('rack_rate', models.DecimalField(decimal_places=2, help_text='List / MRP price before discounts', max_digits=10)),
                ('base_rate', models.DecimalField(decimal_places=2, help_text='Default sell price used when creating a sale', max_digits=10)),
                ('tax_rate_percent', models.DecimalField(decimal_places=2, default=18.0, help_text='GST % applied on taxable amount (split CGST/SGST later)', max_digits=5)),
                ('program_type', models.CharField(choices=[('GP', 'General Programme'), ('PP', 'Personal Programme')], default='GP', help_text='Which programme this package belongs to by default', max_length=2)),
                ('is_active', models.BooleanField(default=True)),
                ('sort_order', models.PositiveIntegerField(default=100)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Membership package',
                'verbose_name_plural': 'Membership packages',
                'ordering': ['sort_order', 'name'],
            },
        ),
        migrations.AddField(
            model_name='membermembership',
            name='add_on_days',
            field=models.PositiveIntegerField(default=0, help_text='Extra days added on top of the package duration'),
        ),
        migrations.AddField(
            model_name='membermembership',
            name='status',
            field=models.CharField(choices=[('ACTIVE', 'Active'), ('EXPIRED', 'Expired'), ('FROZEN', 'Frozen'), ('TRANSFERRED', 'Transferred')], db_index=True, default='ACTIVE', max_length=20),
        ),
        migrations.AddField(
            model_name='membermembership',
            name='package',
            field=models.ForeignKey(blank=True, help_text='Configurable package this period was sold from (null for legacy rows)', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='subscriptions', to='members.membershippackage'),
        ),
        migrations.AddField(
            model_name='paymenthistory',
            name='cgst_amount',
            field=models.DecimalField(blank=True, decimal_places=2, default=None, max_digits=10, null=True),
        ),
        migrations.AddField(
            model_name='paymenthistory',
            name='invoice_number',
            field=models.CharField(blank=True, db_index=True, default='', help_text='Sequential tax invoice / receipt number when issued', max_length=100),
        ),
        migrations.AddField(
            model_name='paymenthistory',
            name='sgst_amount',
            field=models.DecimalField(blank=True, decimal_places=2, default=None, max_digits=10, null=True),
        ),
        migrations.AddIndex(
            model_name='membermembership',
            index=models.Index(fields=['status', 'end_date'], name='mm_status_end_idx'),
        ),
        migrations.RunPython(seed_default_packages, noop_reverse),
    ]
