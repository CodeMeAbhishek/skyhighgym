"""Renew on enquiry only when phone matches a member (or already converted)."""

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from crm.bootstrap import ensure_crm_defaults
from crm.models import Lead, LeadSource, LeadStatus
from members.models import Member
from members.utils.phone import normalize_member_phone

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class LeadRenewButtonTests(TestCase):
    def setUp(self):
        ensure_crm_defaults(force_check=True)
        self.admin = User.objects.create_superuser('renew_admin', 'r@b.com', 'pass')
        self.client = Client()
        self.client.force_login(self.admin)
        self.source = LeadSource.objects.filter(is_active=True).first()
        self.status = LeadStatus.objects.filter(name__iexact='New').first()

    def _lead(self, phone, **extra):
        return Lead.objects.create(
            first_name='Bhavesh',
            last_name='Dave',
            phone=phone,
            source=self.source,
            status=self.status,
            **extra,
        )

    def test_detail_hides_renew_when_no_member_match(self):
        lead = self._lead('9765800000')
        resp = self.client.get(reverse('crm:lead_detail', args=[lead.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Register as member')
        self.assertNotContains(resp, 'Renew Membership')
        self.assertIsNone(resp.context['matched_member'])

    def test_detail_shows_renew_when_phone_matches_member(self):
        phone = normalize_member_phone('9765800001')
        member = Member.objects.create(name='Existing Member', phone=phone)
        lead = self._lead('9765800001')
        resp = self.client.get(reverse('crm:lead_detail', args=[lead.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Register as member')
        self.assertContains(resp, 'Renew Membership')
        self.assertEqual(resp.context['matched_member'].pk, member.pk)

    def test_list_omits_renew_icon_without_match(self):
        lead = self._lead('9765800002')
        resp = self.client.get(reverse('crm:lead_list') + '?pipeline=all&search=9765800002')
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn(lead.pk, resp.context['renewable_lead_pks'])
        # Unconverted row should not link to lead_resale
        self.assertNotContains(resp, reverse('crm:lead_resale', args=[lead.pk]))
