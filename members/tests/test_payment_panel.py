"""Payment History actions stay on the member payments page."""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from members.models import Member, PaymentHistory


class PaymentPanelTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser('pay_panel', 'paypanel@test.com', 'pass')
        self.client.force_login(user)
        self.member = Member.objects.create(name='Panel Member', phone='+919900011199', reg_no='PNL1')
        self.payment = PaymentHistory.objects.create(
            member=self.member,
            payment_date=date.today(),
            amount=Decimal('7000.00'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/2026-27/55',
        )
        self.payments_url = reverse(
            'members:member_profile_section',
            kwargs={'pk': self.member.pk, 'section': 'payments'},
        )

    def test_payments_page_keeps_actions_in_a_dialog(self):
        html = self.client.get(self.payments_url).content.decode()
        self.assertIn('paymentActionModal', html)
        self.assertIn('js-payment-panel', html)
        self.assertIn('member-profile-rail', html)
        self.assertNotIn('target="_blank"', html)
        invoice_url = reverse(
            'members:generate_invoice',
            kwargs={'pk': self.member.pk, 'payment_pk': self.payment.pk},
        )
        self.assertIn(f'href="{invoice_url}"', html)
        self.assertNotIn(invoice_url + '?panel=1', html)

    def test_edit_panel_is_a_fragment_and_ignores_offsite_next(self):
        edit_url = reverse(
            'members:edit_payment',
            kwargs={'pk': self.member.pk, 'payment_pk': self.payment.pk},
        )
        fragment = self.client.get(edit_url, {'panel': '1'}).content.decode()
        self.assertIn('Edit payment', fragment)
        self.assertIn('name="panel" value="1"', fragment)
        self.assertNotIn('app-sidebar', fragment)
        # Seeds + external sale JS (panel inject must call shgInitPaymentSaleForm).
        self.assertIn('data-seed-paid="7000.00"', fragment)
        self.assertIn('data-seed-discount="0.00"', fragment)
        self.assertIn('id="saleBillAmount"', fragment)
        self.assertIn('value="7000.00"', fragment)
        self.assertIn('id="saleReverse"', fragment)
        self.assertIn('shg_payment_sale.js', fragment)
        self.assertIn('shgInitPaymentSaleForm', fragment)

    def test_edit_panel_reconciles_incomplete_splits_so_rem_stays_zero(self):
        """Fully paid invoice must not invent Remaining from drifted split rows."""
        from members.models import PaymentModeSplit

        self.payment.amount = Decimal('4000.00')
        self.payment.rem_amount = Decimal('0')
        self.payment.payment_method = 'CASH'
        self.payment.save(update_fields=['amount', 'rem_amount', 'payment_method'])
        PaymentModeSplit.objects.create(
            payment=self.payment, line_no=1, payment_method='CASH', amount=Decimal('2290.00')
        )
        PaymentModeSplit.objects.create(
            payment=self.payment, line_no=2, payment_method='ONLINE', amount=Decimal('600.00')
        )
        PaymentModeSplit.objects.create(
            payment=self.payment, line_no=3, payment_method='UPI', amount=Decimal('100.00')
        )
        PaymentModeSplit.objects.create(
            payment=self.payment, line_no=4, payment_method='OTHER', amount=Decimal('10.00')
        )
        edit_url = reverse(
            'members:edit_payment',
            kwargs={'pk': self.member.pk, 'payment_pk': self.payment.pk},
        )
        fragment = self.client.get(edit_url, {'panel': '1'}).content.decode()
        self.assertIn('data-seed-paid="4000.00"', fragment)
        self.assertIn('value="4000.00"', fragment)
        # Reconciled seed JSON must sum to paid (top-up on largest / first line).
        self.assertIn('"amount": "3290.00"', fragment)
        self.assertIn('"amount": "600.00"', fragment)
        self.assertIn('"amount": "100.00"', fragment)
        self.assertIn('"amount": "10.00"', fragment)
        self.assertNotIn('"amount": "2290.00"', fragment)

        response = self.client.post(edit_url, {
            'panel': '1',
            'next': 'https://evil.example/phish',
            'payment_date': self.payment.payment_date.isoformat(),
            'amount': '7000.00',
            'rem_amount': '0',
            'payment_type': 'GYM',
            'payment_method': 'CASH',
            'transaction_id': '',
            'notes': 'Kept on the member page',
        })
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['ok'])
        self.assertNotIn('evil.example', payload['redirect'])
        self.assertEqual(payload['redirect'], self.payments_url)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.notes, 'Kept on the member page')

    def test_full_page_save_returns_to_payment_history(self):
        edit_url = reverse(
            'members:edit_payment',
            kwargs={'pk': self.member.pk, 'payment_pk': self.payment.pk},
        )
        response = self.client.post(edit_url, {
            'next': '//evil.example/members/',
            'payment_date': self.payment.payment_date.isoformat(),
            'amount': '7000.00',
            'rem_amount': '0',
            'payment_type': 'GYM',
            'payment_method': 'UPI',
            'transaction_id': '',
            'notes': '',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, self.payments_url)

    def test_invoice_panel_has_no_app_chrome(self):
        url = reverse(
            'members:generate_invoice',
            kwargs={'pk': self.member.pk, 'payment_pk': self.payment.pk},
        )
        html = self.client.get(url, {'panel': '1'}).content.decode()
        self.assertIn('shg-inv', html)
        self.assertNotIn('app-sidebar', html)

    def test_delete_panel_does_not_delete_on_get(self):
        url = reverse(
            'members:delete_payment',
            kwargs={'pk': self.member.pk, 'payment_pk': self.payment.pk},
        )
        html = self.client.get(url, {'panel': '1'}).content.decode()
        self.assertIn('This cannot be undone', html)
        self.assertTrue(PaymentHistory.objects.filter(pk=self.payment.pk).exists())
