"""Backend wiring for Configuration flags and moved settings surfaces."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.models import (
    AttendanceRecord,
    GymProfileSettings,
    GymTaxSettings,
    Member,
    MemberMembership,
    MembershipPackage,
    MembershipSettings,
    PaymentHistory,
    PunchLog,
)
from members.views import _build_invoice_context

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class ConfigWiringTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser(
            'wire_owner', 'wire_owner@skyhigh.test', 'pass'
        )
        self.client = Client()
        self.client.force_login(self.owner)
        self.profile = GymProfileSettings.load()
        self.today = timezone.localdate()
        self.pkg = MembershipPackage.objects.create(
            name='Wire GT',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=Decimal('1000'),
            rack_rate=Decimal('1000'),
            is_active=True,
        )

    def _member_with_active(self, name='Wire Mem', phone='9111000001', reg='W0001'):
        member = Member.objects.create(
            name=name,
            phone=phone,
            reg_no=reg,
        )
        MemberMembership.objects.create(
            member=member,
            package=self.pkg,
            plan='Monthly',
            start_date=self.today - timedelta(days=30),
            end_date=self.today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )
        return member

    def test_attendance_search_ignored_when_flag_off_for_staff(self):
        """Owners bypass Config; desk staff still follow allow_member_search_in_attendance."""
        from members.enhanced_permissions import (
            _JOB_ROLE_PERMISSIONS,
            assign_role_for_employee,
            force_sync_job_role_permissions,
            seed_job_role_roles,
        )
        from members.models import Employee

        seed_job_role_roles()
        force_sync_job_role_permissions(tuple(_JOB_ROLE_PERMISSIONS.keys()))
        staff = User.objects.create_user(
            'wire_staff', 'wire_staff@skyhigh.test', 'pass', is_staff=True
        )
        emp = Employee.objects.create(
            name='Wire Staff',
            phone='+919911000099',
            email='wire_staff@skyhigh.test',
            job_roles=[Employee.JOB_RECEPTIONIST],
            user=staff,
        )
        assign_role_for_employee(emp)
        staff_client = Client()
        staff_client.force_login(staff)

        self.profile.allow_member_search_in_attendance = False
        self.profile.save(update_fields=['allow_member_search_in_attendance', 'updated_at'])
        member = self._member_with_active()
        PunchLog.objects.create(
            member=member,
            pin='1',
            punched_at=timezone.now(),
            device_sn='TESTSN',
        )
        resp = staff_client.get(
            reverse('members:attendance_live'),
            {'search': 'NOMATCHXYZ'},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, member.name)

    def test_attendance_hub_uses_followup_days(self):
        self.profile.attendance_followup_days = 5
        self.profile.save(update_fields=['attendance_followup_days', 'updated_at'])
        stale = self._member_with_active('Stale One', '9111000002', 'W0002')
        fresh = self._member_with_active('Fresh One', '9111000003', 'W0003')
        AttendanceRecord.objects.create(
            member=stale,
            date=self.today - timedelta(days=10),
            status=AttendanceRecord.STATUS_PRESENT,
        )
        AttendanceRecord.objects.create(
            member=fresh,
            date=self.today - timedelta(days=1),
            status=AttendanceRecord.STATUS_PRESENT,
        )
        resp = self.client.get(reverse('members:attendance'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['followup_days'], 5)
        self.assertEqual(resp.context['followup_needed_count'], 1)
        self.assertContains(resp, 'Need follow-up')
        self.assertContains(resp, reverse('members:attendance_followup'))

    def test_tax_terms_print_on_invoice_context(self):
        tax = GymTaxSettings.load()
        tax.terms_all = 'WIRED TERMS TEXT'
        tax.save()
        member = self._member_with_active('Inv Mem', '9111000004', 'W0004')
        pay = PaymentHistory.objects.create(
            member=member,
            payment_date=self.today,
            invoice_date=self.today,
            amount=Decimal('500'),
            rem_amount=Decimal('0'),
            payment_type='NEW',
            payment_method='CASH',
            generate_invoice=True,
            invoice_number='SHGF/TEST/1',
        )
        ctx = _build_invoice_context(pay)
        self.assertIn('WIRED TERMS TEXT', ctx.get('terms_text') or '')

    def test_freeze_settings_enforce_minimum_days(self):
        settings = MembershipSettings.load()
        settings.allow_freeze_membership = True
        settings.minimum_freeze_days = 7
        settings.maximum_freeze_days = 30
        settings.require_freeze_fee = False
        settings.save()
        member = self._member_with_active('Freeze Mem', '9111000005', 'W0005')
        membership = member.memberships.first()
        resp = self.client.post(
            reverse(
                'members:freeze_membership',
                kwargs={'pk': member.pk, 'membership_pk': membership.pk},
            ),
            {
                'reason': 'Travel',
                'suspension_start_date': self.today.isoformat(),
                'suspension_end_date': (self.today + timedelta(days=2)).isoformat(),
                'fee_amount': '0',
            },
        )
        self.assertNotEqual(resp.status_code, 302)
