"""Remaining scorecard items: edit shell, client ID, wizard Back, dead create view."""

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.forms import MemberForm, MemberRegistrationPersonalForm
from members.models import Member
from members.registration_views import SESSION_KEY, _preserve_posted_fields


@override_settings(DEVICE_COMMANDS_LIVE=False, MEMBER_PHOTOS_ENABLED=True)
class EditProfileParityTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('edit_parity', 'ep@example.com', 'pass')
        self.client.force_login(self.admin)
        self.member = Member.objects.create(
            reg_no='EP2',
            name='Edit Parity',
            first_name='Edit',
            last_name='Parity',
            phone='+919811122233',
            client_id='9811122233',
            gender='male',
            dob='1990-01-01',
        )

    def test_edit_page_uses_wizard_shell_not_legacy_add(self):
        url = reverse('members:member_edit', args=[self.member.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn('wizard-section', body)
        self.assertIn('Update Profile', body)
        self.assertNotIn('Add New Member', body)
        self.assertNotIn('Select Program Type', body)
        self.assertNotIn('id_membership_plan', body)
        self.assertNotIn('bg-primary text-white', body)

    def test_client_id_readonly_and_follows_phone(self):
        form = MemberForm(instance=self.member)
        self.assertIn('readonly', form.fields['client_id'].widget.attrs)
        data = {
            'first_name': 'Edit',
            'last_name': 'Parity',
            'phone': '9811122299',
            'client_id': '0000000000',  # ignored — derived from phone
            'gender': 'male',
            'dob': '1990-01-01',
            'email': '',
            'aadhaar_number': '',
            'address': '',
            'emergency_contact_name': '',
            'emergency_contact_number': '',
            'marital_status': '',
            'anniversary_date': '',
            'is_vaccinated': 'unknown',
            'has_aadhaar_card': 'unknown',
            'gstin': '',
            'firm_name': '',
            'firm_employee_name': '',
            'firm_address': '',
            'blood_group': '',
        }
        form = MemberForm(instance=self.member, data=data)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['client_id'], '9811122299')


@override_settings(MEMBER_PHOTOS_ENABLED=True)
class WizardPersonalExtrasTests(TestCase):
    def test_personal_form_includes_blood_group_and_optional_photo(self):
        form = MemberRegistrationPersonalForm()
        self.assertIn('blood_group', form.fields)
        self.assertFalse(form.fields['blood_group'].required)
        self.assertIn('photo', form.fields)
        self.assertFalse(form.fields['photo'].required)


class WizardBackPreserveTests(TestCase):
    def test_preserve_posted_fields_keeps_typed_values(self):
        values = {'package': '1', 'amount': '100'}
        class FakePost(dict):
            def get(self, key, default=None):
                return super().get(key, default)
        post = FakePost({'amount': '250', 'discount_amount': '10'})
        out = _preserve_posted_fields(values, post, ('amount', 'discount_amount', 'notes'))
        self.assertEqual(out['amount'], '250')
        self.assertEqual(out['discount_amount'], '10')
        self.assertEqual(out['package'], '1')

    def test_wizard_back_from_plan_keeps_package_choice(self):
        admin = User.objects.create_superuser('wiz_back', 'wb@example.com', 'pass')
        client = Client()
        client.force_login(admin)
        session = client.session
        session[SESSION_KEY] = {
            'step': 'plan',
            'values': {
                'first_name': 'A',
                'last_name': 'B',
                'phone': '+919811100001',
                'name': 'A B',
                'client_id': '9811100001',
                'gender': 'male',
                'dob': '1991-02-03',
                'reg_no_series': 'A',
            },
        }
        session.save()
        resp = client.post(reverse('members:member_add'), {
            'wizard_back': '1',
            'program_selection': 'PP',
            'membership_start_date': '2026-12-02',
        })
        self.assertEqual(resp.status_code, 302)
        data = client.session[SESSION_KEY]
        self.assertEqual(data['step'], 'personal')
        self.assertEqual(data['values'].get('program_selection'), 'PP')


class DeadCreateViewTests(TestCase):
    def test_member_create_view_removed(self):
        from members import views
        self.assertFalse(hasattr(views, 'MemberCreateView'))
