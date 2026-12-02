"""Member edit profile: emergency contact optional (same as add-member wizard)."""

from datetime import date

from django.test import TestCase

from members.forms import MemberForm
from members.models import Member


class MemberFormEmergencyOptionalTests(TestCase):
    def setUp(self):
        self.member = Member.objects.create(
            name='Jane Doe',
            first_name='Jane',
            last_name='Doe',
            phone='9876543210',
            gender='female',
            dob=date(1992, 6, 1),
            reg_no='A9001',
            client_id='9876543210',
        )

    def _edit_data(self, **overrides):
        data = {
            'first_name': 'Jane',
            'last_name': 'Doe',
            'name': 'Jane Doe',
            'phone': '9876543210',
            'email': '',
            'gender': 'female',
            'dob': '1992-06-01',
            'aadhaar_number': '',
            'client_id': '9876543210',
            'address': '',
            'emergency_contact_name': '',
            'emergency_contact_number': '',
            'marital_status': '',
            'anniversary_date': '',
            'gstin': '',
            'firm_name': '',
            'firm_employee_name': '',
            'firm_address': '',
            'blood_group': '',
        }
        data.update(overrides)
        return data

    def test_emergency_fields_not_required_on_edit(self):
        form = MemberForm(instance=self.member)
        self.assertFalse(form.fields['emergency_contact_name'].required)
        self.assertFalse(form.fields['emergency_contact_number'].required)

    def test_edit_valid_without_emergency_contacts(self):
        form = MemberForm(instance=self.member, data=self._edit_data())
        self.assertTrue(form.is_valid(), form.errors)