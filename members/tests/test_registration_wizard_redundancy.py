"""Add-member wizard: redundant fields are derived, not re-asked."""

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from members.forms import (
    MemberRegistrationPersonalForm,
    MemberRegistrationPlanForm,
    UpgradeMembershipForm,
)
from members.models import Member, MemberMembership, MembershipPackage
from members.utils.member_create import create_member_from_cleaned_data


class PersonalFormRedundancyTests(TestCase):
    def _valid_personal(self, **overrides):
        data = {
            'first_name': 'Nayan',
            'last_name': 'Test',
            'phone': '9876501234',
            'email': '',
            'gender': 'male',
            'dob': '1995-01-15',
            'address': '',
            'emergency_contact_name': '',
            'emergency_contact_number': '',
            'marital_status': '',
            'anniversary_date': '',
            'aadhaar_number': '',
            'gstin': '',
            'firm_name': '',
            'firm_employee_name': '',
            'firm_address': '',
            'reg_no_series': 'A',
            'referred_by': '',
        }
        data.update(overrides)
        return data

    def test_client_id_auto_derived_from_phone(self):
        form = MemberRegistrationPersonalForm(data=self._valid_personal())
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['client_id'], '9876501234')
        self.assertNotIn('client_id', form.fields)  # not shown on wizard

    def test_has_aadhaar_card_derived_from_number(self):
        form = MemberRegistrationPersonalForm(
            data=self._valid_personal(aadhaar_number='123456789012')
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.cleaned_data['has_aadhaar_card'])

    def test_has_aadhaar_card_false_when_blank(self):
        form = MemberRegistrationPersonalForm(data=self._valid_personal())
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.cleaned_data['has_aadhaar_card'])

    def test_vaccination_and_aadhaar_not_required(self):
        form = MemberRegistrationPersonalForm(data=self._valid_personal())
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data['is_vaccinated'])
        self.assertFalse(form.cleaned_data['has_aadhaar_card'])
        self.assertFalse(form.fields['aadhaar_number'].required)
        self.assertFalse(form.fields['aadhaar_document'].required)
        self.assertFalse(form.fields['is_vaccinated'].required)
        self.assertFalse(form.fields['vaccination_document'].required)

    def test_vaccination_document_implies_vaccinated(self):
        upload = SimpleUploadedFile('vax.pdf', b'%PDF-1.4', content_type='application/pdf')
        form = MemberRegistrationPersonalForm(
            data=self._valid_personal(),
            files={'vaccination_document': upload},
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.cleaned_data['is_vaccinated'])

    def test_has_aadhaar_yes_no_field_removed(self):
        form = MemberRegistrationPersonalForm()
        self.assertNotIn('has_aadhaar_card', form.fields)
        self.assertNotIn('client_id', form.fields)


class PlanFormRedundancyTests(TestCase):
    def setUp(self):
        self.gp = MembershipPackage.objects.create(
            name='GP Monthly',
            category=MembershipPackage.CATEGORY_GENERAL,
            program_type='GP',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            rack_rate=Decimal('5000'),
            base_rate=Decimal('4500'),
            is_active=True,
            sort_order=1,
        )
        self.pp = MembershipPackage.objects.create(
            name='PT Monthly',
            category=MembershipPackage.CATEGORY_PT,
            program_type='PP',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            rack_rate=Decimal('8000'),
            base_rate=Decimal('7500'),
            is_active=True,
            sort_order=2,
        )

    def test_program_synced_from_gp_package(self):
        form = MemberRegistrationPlanForm(
            data={
                'program_selection': 'PP',  # mismatch on purpose
                'package': str(self.gp.pk),
                'membership_start_date': date.today().isoformat(),
                'add_on_days': '0',
                'add_pp': '',
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['program_selection'], 'GP')
        self.assertEqual(form.cleaned_data['membership_plan'], self.gp.legacy_plan_label())

    def test_pp_selected_via_pp_package_field(self):
        form = MemberRegistrationPlanForm(
            data={
                'program_selection': 'GP',
                'package': str(self.gp.pk),
                'membership_start_date': date.today().isoformat(),
                'add_on_days': '0',
                'add_pp': 'on',
                'pp_package': str(self.pp.pk),
                'pp_start_date': date.today().isoformat(),
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['pp_package_id'], self.pp.pk)

    def test_custom_months_fields_are_hidden(self):
        form = MemberRegistrationPlanForm()
        self.assertEqual(form.fields['months_duration'].widget.input_type, 'hidden')
        self.assertEqual(form.fields['pp_months_duration'].widget.input_type, 'hidden')
        self.assertEqual(form.fields['membership_plan'].widget.input_type, 'hidden')

    def test_start_date_calendar_allows_past_when_flag_on(self):
        from members.models import GymProfileSettings

        settings = GymProfileSettings.load()
        settings.allow_change_package_start_date = True
        settings.save(update_fields=['allow_change_package_start_date'])

        form = MemberRegistrationPlanForm()
        widget = form.fields['membership_start_date'].widget
        attrs = widget.attrs
        self.assertEqual(getattr(widget, 'input_type', None) or attrs.get('type'), 'date')
        self.assertNotIn('readonly', attrs)
        self.assertNotIn('min', attrs)
        self.assertNotIn('max', attrs)

    def test_gp_package_picker_excludes_personal_training(self):
        form = MemberRegistrationPlanForm()
        package_ids = set(form.fields['package'].queryset.values_list('pk', flat=True))
        self.assertIn(self.gp.pk, package_ids)
        self.assertNotIn(self.pp.pk, package_ids)


class UpgradePackagePickerTests(TestCase):
    def setUp(self):
        self.gp = MembershipPackage.objects.create(
            name='GP Monthly',
            category=MembershipPackage.CATEGORY_GENERAL,
            program_type='GP',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            rack_rate=Decimal('5000'),
            base_rate=Decimal('4500'),
            is_active=True,
            sort_order=1,
        )
        self.pp = MembershipPackage.objects.create(
            name='Personal Training',
            category=MembershipPackage.CATEGORY_PT,
            program_type='PP',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            rack_rate=Decimal('9000'),
            base_rate=Decimal('8000'),
            is_active=True,
            sort_order=2,
        )
        self.member = Member.objects.create(
            name='Upgrader',
            phone='9123456780',
            reg_no='A8001',
        )
        self.membership = MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            package=self.gp,
            start_date=date.today(),
            end_date=date.today() + timedelta(days=30),
        )

    def test_upgrade_picker_excludes_personal_training(self):
        form = UpgradeMembershipForm(membership=self.membership, member=self.member)
        package_ids = set(form.fields['package'].queryset.values_list('pk', flat=True))
        self.assertNotIn(self.gp.pk, package_ids)  # current package excluded
        self.assertNotIn(self.pp.pk, package_ids)


class CreateMemberClientIdFallbackTests(TestCase):
    def test_create_sets_client_id_from_phone_when_missing(self):
        request = MagicMock()
        request.user = MagicMock()
        request.user.is_authenticated = True
        request.user.pk = 1
        request.FILES = {}
        cleaned = {
            'first_name': 'Auto',
            'last_name': 'Pin',
            'name': 'Auto Pin',
            'phone': '+919700000099',
            'email': None,
            'gender': 'male',
            'dob': date(1990, 1, 1),
            'aadhaar_number': None,
            'referred_by': None,
            'client_id': '',
            'address': '',
            'emergency_contact_name': '',
            'emergency_contact_number': '',
            'marital_status': '',
            'anniversary_date': None,
            'is_vaccinated': False,
            'has_aadhaar_card': False,
            'gstin': '',
            'firm_name': '',
            'firm_employee_name': '',
            'firm_address': '',
            'reg_no_series': 'A',
            'program_selection': 'GP',
            'membership_plan': 'Monthly',
            'months_duration': None,
            'membership_start_date': date.today(),
            'membership_end_date': date.today() + timedelta(days=30),
            'amount': Decimal('1000.00'),
            'rem_amount': Decimal('0'),
            'payment_method': 'CASH',
            'transaction_id': '',
            'add_pp': False,
        }
        member, _url = create_member_from_cleaned_data(
            request, cleaned, confirm_device_mapping=False
        )
        self.assertEqual(member.client_id, '9700000099')
