"""SSOT notify_gates — Config masters × Gym Details notify_*."""

from django.test import TestCase

from members.models import GymProfileSettings
from members.utils.notify_gates import (
    member_email_allowed,
    member_sms_allowed,
    member_sms_allowed_for_kind,
    owner_email_allowed,
    owner_login_email_allowed,
)


class NotifyGatesSsotTests(TestCase):
    def setUp(self):
        self.profile = GymProfileSettings.load()
        self.profile.allow_sms = True
        self.profile.allow_email = True
        self.profile.allow_owner_email = True
        self.profile.allow_owner_login_email = True
        self.profile.notify_new_member = True
        self.profile.notify_payment_received = True
        self.profile.notify_membership_expiry = True
        self.profile.save()

    def test_member_sms_requires_allow_sms(self):
        self.assertTrue(member_sms_allowed('new_member'))
        self.profile.allow_sms = False
        self.profile.save(update_fields=['allow_sms'])
        self.assertFalse(member_sms_allowed('new_member'))
        self.assertFalse(member_sms_allowed_for_kind('new'))

    def test_member_sms_respects_notify_new_member(self):
        self.profile.notify_new_member = False
        self.profile.save(update_fields=['notify_new_member'])
        self.assertFalse(member_sms_allowed('new_member'))
        self.assertFalse(member_sms_allowed('thank_you'))
        self.assertTrue(member_sms_allowed('payment'))

    def test_balance_kind_uses_payment_event(self):
        from members.utils.notify_gates import SMS_KIND_TO_EVENT, member_sms_allowed_for_kind

        self.assertEqual(SMS_KIND_TO_EVENT.get('balance'), 'payment')
        self.profile.allow_sms = True
        self.profile.notify_payment_received = True
        self.profile.save()
        self.assertTrue(member_sms_allowed_for_kind('balance'))
        self.profile.notify_payment_received = False
        self.profile.save()
        self.assertFalse(member_sms_allowed_for_kind('balance'))

    def test_member_email_and_owner_share_event_gates(self):
        self.profile.notify_payment_received = False
        self.profile.save(update_fields=['notify_payment_received'])
        self.assertFalse(member_email_allowed('payment'))
        self.assertFalse(owner_email_allowed('payment'))
        self.assertTrue(member_email_allowed('new_member'))
        self.assertTrue(owner_email_allowed('new_member'))

    def test_owner_login_is_separate_master(self):
        self.profile.allow_owner_email = False
        self.profile.allow_owner_login_email = True
        self.profile.save(update_fields=['allow_owner_email', 'allow_owner_login_email'])
        self.assertFalse(owner_email_allowed('new_member'))
        self.assertTrue(owner_login_email_allowed())
        self.profile.allow_owner_login_email = False
        self.profile.save(update_fields=['allow_owner_login_email'])
        self.assertFalse(owner_login_email_allowed())

    def test_expiry_gates_sms_and_email(self):
        self.profile.notify_membership_expiry = False
        self.profile.save(update_fields=['notify_membership_expiry'])
        # Due SMS and due member email are always on; owner digest still uses the flag.
        self.assertTrue(member_sms_allowed('expiry'))
        self.assertTrue(member_sms_allowed_for_kind('due'))
        self.assertTrue(member_email_allowed('expiry'))
        self.assertFalse(owner_email_allowed('expiry'))

    def test_birthday_and_due_sms_ignore_allow_sms(self):
        self.profile.allow_sms = False
        self.profile.notify_membership_expiry = False
        self.profile.save(update_fields=['allow_sms', 'notify_membership_expiry'])
        self.assertTrue(member_sms_allowed('birthday'))
        self.assertTrue(member_sms_allowed('expiry'))
        self.assertTrue(member_sms_allowed_for_kind('birthday'))
        self.assertTrue(member_sms_allowed_for_kind('due'))
        self.assertFalse(member_sms_allowed('payment'))
        self.assertFalse(member_sms_allowed('new_member'))
        self.assertFalse(member_sms_allowed('thank_you'))
        self.assertFalse(member_sms_allowed_for_kind('renew'))
        self.assertFalse(member_sms_allowed_for_kind('new'))

    def test_birthday_and_due_email_ignore_allow_email(self):
        self.profile.allow_email = False
        self.profile.notify_membership_expiry = False
        self.profile.save(update_fields=['allow_email', 'notify_membership_expiry'])
        self.assertTrue(member_email_allowed('birthday'))
        self.assertTrue(member_email_allowed('expiry'))
        self.assertFalse(member_email_allowed('payment'))
        self.assertFalse(member_email_allowed('new_member'))
        self.assertFalse(member_email_allowed('thank_you'))
