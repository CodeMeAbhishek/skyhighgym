"""Client-friendly flash / form error helpers."""

from django import forms
from django.test import SimpleTestCase

from members.utils.client_messages import (
    client_safe_error,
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
