"""Edit membership must keep a manually entered end date."""

from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase

from members.forms import EditMembershipForm
from members.models import Member, MemberMembership


class EditMembershipEndDateTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            username='edit_mem_owner',
            email='edit_mem_owner@example.com',
            password='x',
            is_superuser=True,
        )
        self.member = Member.objects.create(
            name='Ram Edit Test',
            phone='+919988776655',
            client_id='9988776655',
            gender='M',
        )
        self.membership = MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Custom',
            start_date=date(2026, 9, 28),
            end_date=date(2027, 8, 28),
            status=MemberMembership.STATUS_ACTIVE,
        )

    def test_manual_end_date_is_not_overwritten_by_plan_math(self):
        """Desk asked for 27/3/27 — Custom plan months must not force another end."""
        form = EditMembershipForm(
            data={
                'plan': 'Custom',
                'months_duration': '11',
                'start_date': '2026-09-28',
                'end_date': '2027-03-27',
                'notes': '',
                'assigned_trainer': '',
                'amount': '',
                'rem_amount': '',
                'payment_method': '',
                'transaction_id': '',
            },
            instance=self.membership,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['end_date'], date(2027, 3, 27))

    def test_blank_end_date_still_auto_calculates(self):
        form = EditMembershipForm(
            data={
                'plan': 'Monthly',
                'months_duration': '',
                'start_date': '2026-09-28',
                'end_date': '',
                'notes': '',
                'assigned_trainer': '',
                'amount': '',
                'rem_amount': '',
                'payment_method': '',
                'transaction_id': '',
            },
            instance=self.membership,
        )
        self.assertTrue(form.is_valid(), form.errors)
        # Blank end still follows plan math (Monthly = start + 1 month).
        self.assertEqual(form.cleaned_data['end_date'], date(2026, 10, 28))
