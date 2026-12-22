from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.coupon_views import COUPON_EXPORT_OTP_SESSION
from members.enhanced_permissions import ensure_default_roles
from members.models import AuditLog, Coupon, Member, PaymentHistory
from members.utils.coupons import apply_coupon_to_amounts, get_usable_coupon


User = get_user_model()


class CouponHubTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_default_roles()
        cls.admin = User.objects.create_superuser('coupon_admin', 'c@example.com', 'pass')
        cls.member = Member.objects.create(
            name='Coupon Member',
            reg_no='C1',
            phone='9000000001',
        )

    def setUp(self):
        self.client.force_login(self.admin)
        self.today = timezone.now().date()

    def test_coupon_list_and_add(self):
        resp = self.client.get(reverse('members:coupon_list'))
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(
            reverse('members:coupon_add'),
            {
                'code': 'summer25',
                'description': 'Summer offer',
                'discount_type': Coupon.DISCOUNT_FLAT,
                'value': '250',
                'max_redemptions': '5',
                'valid_until': (self.today + timedelta(days=30)).isoformat(),
                'status': Coupon.STATUS_ACTIVE,
            },
        )
        self.assertEqual(resp.status_code, 302)
        coupon = Coupon.objects.get(code='SUMMER25')
        self.assertEqual(coupon.value, Decimal('250'))

    def test_apply_flat_on_add_payment(self):
        coupon = Coupon.objects.create(
            code='FLAT100',
            description='Flat',
            discount_type=Coupon.DISCOUNT_FLAT,
            value=Decimal('100'),
            max_redemptions=2,
            valid_until=self.today + timedelta(days=10),
            status=Coupon.STATUS_ACTIVE,
            created_by=self.admin,
        )
        resp = self.client.post(
            reverse('members:add_payment', args=[self.member.pk]),
            {
                'payment_date': self.today.isoformat(),
                'amount': '1000',
                'rem_amount': '0',
                'payment_type': 'GYM',
                'payment_method': 'CASH',
                'transaction_id': '',
                'notes': '',
                'coupon_code': 'FLAT100',
            },
        )
        self.assertEqual(resp.status_code, 302)
        payment = PaymentHistory.objects.get(member=self.member)
        self.assertEqual(payment.amount, Decimal('900.00'))
        self.assertEqual(payment.discount_amount, Decimal('100.00'))
        self.assertEqual(payment.coupon_id, coupon.pk)
        self.assertEqual(payment.coupon_code, 'FLAT100')
        self.assertEqual(coupon.redemption_count(), 1)

    def test_add_payment_coupon_stripped_without_discount_permission(self):
        """Staff without PaymentHistory.discount keep full amount; coupon not stamped."""
        from members.models import Role, UserRole

        coupon = Coupon.objects.create(
            code='NOPRIV',
            discount_type=Coupon.DISCOUNT_FLAT,
            value=Decimal('100'),
            max_redemptions=5,
            valid_until=self.today + timedelta(days=10),
            status=Coupon.STATUS_ACTIVE,
        )
        staff = User.objects.create_user('coupon_staff', 's@example.com', 'pass', is_staff=True)
        role, _ = Role.objects.get_or_create(name='Staff')
        UserRole.objects.get_or_create(user=staff, role=role)
        # Ensure Staff cannot apply discount (view payments only).
        perms = dict(role.permissions or {})
        perms['PaymentHistory'] = {
            **(perms.get('PaymentHistory') or {}),
            'view': True,
            'add': True,
            'change': True,
            'discount': False,
        }
        role.permissions = perms
        role.save(update_fields=['permissions'])

        self.client.force_login(staff)
        resp = self.client.post(
            reverse('members:add_payment', args=[self.member.pk]),
            {
                'payment_date': self.today.isoformat(),
                'amount': '1000',
                'rem_amount': '0',
                'payment_type': 'GYM',
                'payment_method': 'CASH',
                'transaction_id': '',
                'notes': '',
                'coupon_code': 'NOPRIV',
            },
        )
        self.assertEqual(resp.status_code, 302)
        payment = PaymentHistory.objects.get(member=self.member)
        self.assertEqual(payment.amount, Decimal('1000.00'))
        self.assertFalse(payment.discount_amount)
        self.assertIsNone(payment.coupon_id)
        self.assertEqual(coupon.redemption_count(), 0)

    def test_percentage_helper_and_report(self):
        coupon = Coupon.objects.create(
            code='PCT10',
            discount_type=Coupon.DISCOUNT_PERCENTAGE,
            value=Decimal('10'),
            max_redemptions=1,
            valid_until=self.today + timedelta(days=5),
            status=Coupon.STATUS_ACTIVE,
        )
        usable = get_usable_coupon('pct10')
        amount, rem, discount = apply_coupon_to_amounts(usable, Decimal('500'), Decimal('0'))
        self.assertEqual(discount, Decimal('50.00'))
        self.assertEqual(amount, Decimal('450.00'))

        PaymentHistory.objects.create(
            member=self.member,
            payment_date=self.today,
            amount=amount,
            rem_amount=0,
            payment_type='GYM',
            payment_method='CASH',
            coupon=coupon,
            coupon_code=coupon.code,
            discount_amount=discount,
            invoice_number='INV-TEST-1',
        )
        resp = self.client.get(reverse('members:report_coupons'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'PCT10')
        self.assertContains(resp, 'Coupon Member')

    @override_settings(DEBUG=True, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_catalog_export_otp_gate(self):
        from django.core import mail

        from members.models import OwnerEventLog

        Coupon.objects.create(
            code='EXPORT1',
            description='Export me',
            discount_type=Coupon.DISCOUNT_FLAT,
            value=Decimal('50'),
            max_redemptions=3,
            valid_until=self.today + timedelta(days=7),
            status=Coupon.STATUS_ACTIVE,
        )
        list_resp = self.client.get(reverse('members:coupon_list'))
        self.assertContains(list_resp, 'Export Catalog CSV')

        mail.outbox.clear()
        req = self.client.get(reverse('members:coupon_export_request_otp'))
        self.assertEqual(req.status_code, 200)
        self.assertContains(req, 'Verification code')
        self.assertContains(req, 'notification bell')
        otp = self.client.session[COUPON_EXPORT_OTP_SESSION]
        self.assertEqual(len(otp), 6)
        self.assertEqual(len(mail.outbox), 0)
        self.assertTrue(
            OwnerEventLog.objects.filter(otp_purpose='coupon', event='otp_issued', otp_code=otp).exists()
        )

        bad = self.client.post(reverse('members:coupon_export_verify'), {'otp': '000000'})
        self.assertEqual(bad.status_code, 200)
        self.assertContains(bad, 'incorrect')
        self.assertIn(COUPON_EXPORT_OTP_SESSION, self.client.session)

        good = self.client.post(reverse('members:coupon_export_verify'), {'otp': otp})
        self.assertEqual(good.status_code, 200)
        self.assertEqual(good['Content-Type'], 'text/csv')
        body = good.content.decode('utf-8')
        self.assertIn('EXPORT1', body)
        self.assertIn('Coupon Code', body)
        self.assertNotIn(COUPON_EXPORT_OTP_SESSION, self.client.session)
        self.assertTrue(
            AuditLog.objects.filter(model_name='Coupon', action='EXPORT').exists()
        )
