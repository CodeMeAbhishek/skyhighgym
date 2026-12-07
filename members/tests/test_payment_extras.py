"""Payment method extras visibility and form clean behaviour."""

from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from members.forms import (
    MemberRegistrationPaymentForm,
    PAYMENT_METHOD_CHOICES,
    RenewalForm,
    payment_extra_fields,
    visible_payment_extra_fields,
    PAYMENT_METHOD_EXTRA_FIELD_NAMES,
)


class SalePaymentModeChoicesTests(SimpleTestCase):
    def test_online_omitted_as_redundant_with_upi(self):
        values = [value for value, _label in PAYMENT_METHOD_CHOICES]
        self.assertIn('UPI', values)
        self.assertNotIn('ONLINE', values)


class VisiblePaymentExtraFieldsTests(SimpleTestCase):
    def test_cash_hides_all_extras(self):
        self.assertEqual(visible_payment_extra_fields('CASH'), frozenset())
        self.assertEqual(visible_payment_extra_fields(''), frozenset())
        self.assertEqual(visible_payment_extra_fields('OTHER'), frozenset())

    def test_card_shows_card_fields_and_optional_txn(self):
        self.assertEqual(
            visible_payment_extra_fields('CARD'),
            frozenset({'card_type', 'approve_code', 'transaction_id'}),
        )

    def test_upi_online_wallet_show_upi_ref(self):
        for method in ('UPI', 'ONLINE', 'WALLET'):
            self.assertEqual(
                visible_payment_extra_fields(method),
                frozenset({'upi_or_ref', 'transaction_id'}),
            )

    def test_bank_transfer_and_cheque(self):
        self.assertEqual(
            visible_payment_extra_fields('BANK_TRANSFER'),
            frozenset({'bank_name', 'transaction_id'}),
        )
        self.assertEqual(
            visible_payment_extra_fields('CHEQUE'),
            frozenset({'cheque_number', 'bank_name'}),
        )


def _gym_settings_patch():
    return patch(
        'members.models.GymProfileSettings.load',
        return_value=MagicMock(allow_back_date_invoice=True),
    )


class PaymentExtraFieldsMetadataTests(SimpleTestCase):
    def test_upi_or_ref_label_is_payment_reference_only(self):
        with _gym_settings_patch():
            field = payment_extra_fields()['upi_or_ref']
        self.assertIn('UPI', field.label)
        self.assertNotIn('Aadhaar', field.label)

    def test_extra_field_names_in_payment_extras(self):
        with _gym_settings_patch():
            extra_keys = set(payment_extra_fields().keys())
        for name in PAYMENT_METHOD_EXTRA_FIELD_NAMES:
            if name == 'transaction_id':
                continue
            self.assertIn(name, extra_keys)


class StripPaymentExtrasOnCleanTests(SimpleTestCase):
    def _wizard_payment_data(self, **overrides):
        data = {
            'discount_amount': '0',
            'coupon_code': '',
            'amount': '1000',
            'rem_amount': '0',
            'payment_method': 'CASH',
            'transaction_id': 'TXN1',
            'bank_name': 'HDFC',
            'cheque_number': 'CHQ',
            'approve_code': 'APPROVE',
            'card_type': 'DEBIT',
            'upi_or_ref': 'user@upi',
            'comments': '',
            'apply_taxes': True,
            'generate_invoice': True,
        }
        data.update(overrides)
        return data

    def test_cash_payment_clears_extras_on_clean(self):
        with _gym_settings_patch():
            form = MemberRegistrationPaymentForm(
                data=self._wizard_payment_data(payment_method='CASH'),
                sale_list_total=Decimal('1000'),
            )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['transaction_id'], '')
        self.assertEqual(form.cleaned_data['bank_name'], '')
        self.assertEqual(form.cleaned_data['upi_or_ref'], '')

    def test_card_keeps_card_fields(self):
        with _gym_settings_patch():
            form = MemberRegistrationPaymentForm(
                data=self._wizard_payment_data(
                    payment_method='CARD',
                    card_type='DEBIT',
                    approve_code='OK',
                    transaction_id='TXN99',
                ),
                sale_list_total=Decimal('1000'),
            )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['card_type'], 'DEBIT')
        self.assertEqual(form.cleaned_data['approve_code'], 'OK')
        self.assertEqual(form.cleaned_data['bank_name'], '')