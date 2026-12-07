"""Client-friendly flash / form error helpers."""

from datetime import date

from django import forms
from django.test import SimpleTestCase, TestCase

from members.utils.client_messages import (
    client_safe_error,
    format_display_date,
    friendly_form_errors,
    looks_technical,
)


class _SampleForm(forms.Form):
    program_selection = forms.ChoiceField(choices=[('GP', 'GP'), ('PP', 'PP')])
    amount = forms.DecimalField(required=False)


class FriendlyFormErrorsTests(SimpleTestCase):
    def test_required_program_selection(self):
        form = _SampleForm(data={})
        self.assertFalse(form.is_valid())
        msg = friendly_form_errors(form)
        self.assertIn('Please select which program to renew', msg)
        self.assertNotIn('{', msg)
        self.assertNotIn('program_selection', msg)

    def test_no_json_dump(self):
        form = _SampleForm(data={})
        form.is_valid()
        msg = friendly_form_errors(form)
        self.assertNotIn('["This field is required."]', msg)


class ClientSafeErrorTests(SimpleTestCase):
    def test_keeps_value_error(self):
        self.assertEqual(
            client_safe_error(ValueError('Dates overlap with an existing membership.')),
            'Dates overlap with an existing membership.',
        )

    def test_hides_integrity_error(self):
        class IntegrityError(Exception):
            pass

        msg = client_safe_error(IntegrityError('UNIQUE constraint failed'), action='save this record')
        self.assertEqual(msg, 'Could not save this record. Please check the details and try again.')
        self.assertTrue(looks_technical('{"program_selection": ["This field is required."]}'))


class FormatDisplayDateTests(SimpleTestCase):
    def test_date_object(self):
        self.assertEqual(format_display_date(date(2026, 12, 6)), '06-12-2026')

    def test_iso_string(self):
        self.assertEqual(format_display_date('2026-12-06'), '06-12-2026')

    def test_already_display_format(self):
        self.assertEqual(format_display_date('06-12-2026'), '06-12-2026')

    def test_empty(self):
        self.assertEqual(format_display_date(None, fallback='—'), '—')


class MembershipOverlapMessageTests(TestCase):
    def test_overlap_message_uses_dd_mm_yyyy_and_is_client_friendly(self):
        from members.models import Member, MemberMembership

        member = Member.objects.create(
            name='Overlap Test',
            phone='+919999001122',
            reg_no='OV-TEST-1',
        )
        MemberMembership.objects.create(
            member=member,
            membership_type='Gym',
            program_type='GP',
            plan='1 Month',
            start_date=date(2026, 12, 5),
            end_date=date(2027, 1, 5),
            status='Active',
        )
        ok, msg = MemberMembership.validate_membership_overlap(
            member=member,
            membership_type='Gym',
            program_type='GP',
            start_date=date(2026, 12, 6),
            end_date=date(2027, 1, 6),
        )
        self.assertFalse(ok)
        self.assertIn('06-12-2026', msg)
        self.assertIn('06-01-2027', msg)
        self.assertIn('05-12-2026', msg)
        self.assertIn('05-01-2027', msg)
        self.assertNotIn('2026-12-06', msg)
        self.assertNotIn('OVERLAP CONFLICT', msg)
        self.assertNotIn('❌', msg)
