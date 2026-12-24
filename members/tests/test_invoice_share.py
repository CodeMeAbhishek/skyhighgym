"""Public invoice share tokens for payment SMS."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.models import (
    GymProfileSettings,
    InvoiceShareToken,
    Member,
    MemberMembership,
    MemberSmsLog,
    MembershipPackage,
    PaymentHistory,
)
from members.utils.invoice_share import (
    issue_invoice_share_url,
    resolve_invoice_share,
)
from members.utils.member_sms import (
    KIND_BIRTHDAY,
    KIND_DUE,
    KIND_FOLLOWUP,
    KIND_NEW,
    KIND_THANK_YOU,
    render_member_sms,
    send_member_sms,
)
from members.utils.textbee import TextBeeResult


@override_settings(
    SECURE_SSL_REDIRECT=False,
    PUBLIC_SITE_URL='https://app.skyhighgym.fitness',
    INVOICE_SHARE_BASE_URL='https://invoice.skyhighgym.fitness',
    INVOICE_SHARE_DAYS=7,
    TEXTBEE_API_KEY='test-key',
    TEXTBEE_DEVICE_ID='dev-1',
    SMS_LIVE=False,
    SMS_TEST_PHONES='9900001111',
)
class InvoiceShareTokenTests(TestCase):
    def setUp(self):
        self.profile = GymProfileSettings.load()
        self.profile.allow_sms = True
        self.profile.notify_new_member = True
        self.profile.notify_payment_received = True
        self.profile.save()

        self.member = Member.objects.create(
            name='Share Invoice Member',
            phone='+919900001111',
            reg_no='INV-SHARE-1',
            email='share.invoice@example.com',
        )
        self.package = MembershipPackage.objects.create(
            name='Gold Monthly',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=Decimal('1000'),
            rack_rate=Decimal('1000'),
            category=MembershipPackage.CATEGORY_GENERAL,
            program_type='GP',
            is_active=True,
        )
        today = timezone.localdate()
        self.membership = MemberMembership.objects.create(
            member=self.member,
            package=self.package,
            membership_type='Gym',
            plan='Monthly',
            program_type='GP',
            start_date=today,
            end_date=today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.payment = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=today,
            amount=Decimal('1000'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/2026-27/TEST1',
        )
        self.client = Client()

    def test_issue_url_creates_token_and_absolute_https_path(self):
        url = issue_invoice_share_url(self.payment)
        self.assertTrue(url.startswith('https://invoice.skyhighgym.fitness/i/'))
        self.assertTrue(url.endswith('/'))
        token = url.rstrip('/').split('/')[-1]
        self.assertGreaterEqual(len(token), 20)
        row = InvoiceShareToken.objects.get(token=token)
        self.assertEqual(row.payment_id, self.payment.pk)
        self.assertTrue(row.is_active)
        remaining = row.expires_at - timezone.now()
        self.assertGreater(remaining, timedelta(days=6, hours=23))
        self.assertLessEqual(remaining, timedelta(days=7, minutes=1))

    def test_invoice_host_root_is_bland_404_not_login(self):
        resp = self.client.get('/', HTTP_HOST='invoice.skyhighgym.fitness')
        self.assertEqual(resp.status_code, 404)
        self.assertIn(b'Invoice links only', resp.content)
        self.assertNotIn(b'password', resp.content.lower())
        self.assertNotIn(b'Email', resp.content)  # login form label

    def test_invoice_host_share_path_ok(self):
        url = issue_invoice_share_url(self.payment)
        token = url.rstrip('/').split('/')[-1]
        resp = self.client.get(
            reverse('invoice_share_view', kwargs={'token': token}),
            HTTP_HOST='invoice.skyhighgym.fitness',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Invoice')

    def test_invoice_host_healthz_ok(self):
        resp = self.client.get('/healthz', HTTP_HOST='invoice.skyhighgym.fitness')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.content, b'ok')

    def test_invoice_host_allows_static_not_bland_gate(self):
        """CSS must not be blocked as HTML 404 (breaks phone layout)."""
        resp = self.client.get(
            '/static/shg_invoice.css',
            HTTP_HOST='invoice.skyhighgym.fitness',
        )
        self.assertNotIn(b'Invoice links only', resp.content)
        # Real file → 200 css; missing → 404 from WhiteNoise, still not login HTML
        self.assertNotIn(b'password', resp.content.lower())

    def test_issue_refresh_reuses_active_token(self):
        url1 = issue_invoice_share_url(self.payment)
        url2 = issue_invoice_share_url(self.payment)
        self.assertEqual(url1, url2)
        self.assertEqual(InvoiceShareToken.objects.filter(payment=self.payment).count(), 1)

    def test_hidden_member_share_link_is_unavailable(self):
        url = issue_invoice_share_url(self.payment)
        token = url.rstrip('/').split('/')[-1]
        Member.all_objects.filter(pk=self.member.pk).update(is_hidden=True)
        resp = self.client.get(reverse('invoice_share_view', kwargs={'token': token}))
        self.assertEqual(resp.status_code, 404)
        self.assertContains(resp, 'Link expired or invalid', status_code=404)
        pdf = self.client.get(reverse('invoice_share_pdf', kwargs={'token': token}))
        self.assertEqual(pdf.status_code, 404)

    def test_public_html_200_and_bumps_access(self):
        url = issue_invoice_share_url(self.payment)
        token = url.rstrip('/').split('/')[-1]
        resp = self.client.get(reverse('invoice_share_view', kwargs={'token': token}))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Invoice')
        self.assertContains(resp, 'Download PDF')
        row = InvoiceShareToken.objects.get(token=token)
        self.assertEqual(row.access_count, 1)
        self.assertIsNotNone(row.last_accessed_at)

    @patch(
        'members.utils.invoice_pdf.invoice_html_to_pdf',
        return_value=b'%PDF-1.4 mock invoice',
    )
    def test_public_pdf_content_type(self, _mock_pdf):
        url = issue_invoice_share_url(self.payment)
        token = url.rstrip('/').split('/')[-1]
        resp = self.client.get(reverse('invoice_share_pdf', kwargs={'token': token}))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'application/pdf')
        self.assertTrue(resp.content.startswith(b'%PDF'))

    def test_bad_token_404(self):
        resp = self.client.get(reverse('invoice_share_view', kwargs={'token': 'no-such-token'}))
        self.assertEqual(resp.status_code, 404)
        self.assertIn(b'expired or invalid', resp.content)

    def test_expired_token_404(self):
        url = issue_invoice_share_url(self.payment)
        token = url.rstrip('/').split('/')[-1]
        InvoiceShareToken.objects.filter(token=token).update(
            expires_at=timezone.now() - timedelta(days=1)
        )
        self.assertIsNone(resolve_invoice_share(token))
        resp = self.client.get(reverse('invoice_share_view', kwargs={'token': token}))
        self.assertEqual(resp.status_code, 404)

    def test_revoked_token_404(self):
        url = issue_invoice_share_url(self.payment)
        token = url.rstrip('/').split('/')[-1]
        InvoiceShareToken.objects.filter(token=token).update(revoked_at=timezone.now())
        resp = self.client.get(reverse('invoice_share_pdf', kwargs={'token': token}))
        self.assertEqual(resp.status_code, 404)

    @patch('members.utils.member_sms.send_sms')
    def test_payment_sms_body_includes_invoice_url(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='b1', message='ok')
        res = send_member_sms(
            self.member,
            KIND_NEW,
            membership=self.membership,
            payment=self.payment,
            ref_key=str(self.payment.pk),
        )
        self.assertTrue(res.ok)
        body = mock_send.call_args[0][1]
        self.assertIn('https://invoice.skyhighgym.fitness/i/', body)
        self.assertIn('Invoice:', body)
        log = MemberSmsLog.objects.get(member=self.member, kind=KIND_NEW)
        self.assertIn('/i/', log.message)

    @patch('members.utils.member_sms.send_sms')
    def test_non_payment_kinds_have_no_invoice_url(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='b2', message='ok')
        for kind in (KIND_THANK_YOU, KIND_DUE, KIND_BIRTHDAY, KIND_FOLLOWUP):
            MemberSmsLog.objects.all().delete()
            send_member_sms(
                self.member,
                kind,
                membership=self.membership,
                payment=self.payment if kind == KIND_THANK_YOU else None,
                ref_key=f'{kind}-ref',
            )
            body = mock_send.call_args[0][1]
            self.assertNotIn('/i/', body)
            self.assertNotIn('Invoice:', body)

    @patch('members.utils.invoice_share.issue_invoice_share_url', side_effect=RuntimeError('boom'))
    @patch('members.utils.member_sms.send_sms')
    def test_soft_fail_sends_sms_without_url(self, mock_send, _mock_issue):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='b3', message='ok')
        res = send_member_sms(
            self.member,
            KIND_NEW,
            membership=self.membership,
            payment=self.payment,
            ref_key=f'{self.payment.pk}-soft',
        )
        self.assertTrue(res.ok)
        body = mock_send.call_args[0][1]
        self.assertNotIn('Invoice:', body)
        self.assertNotIn('/i/', body)

    def test_render_strips_empty_invoice_line(self):
        body = render_member_sms(
            KIND_NEW,
            {
                'NAME': 'Akshit',
                'AMOUNT': '1500',
                'PLAN': 'Gold',
                'DURATION': '1 Month',
                'START': '01-01-2026',
                'END': '31-01-2026',
                'INVOICE_URL': '',
            },
        )
        self.assertNotIn('Invoice:', body)
