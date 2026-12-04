"""Dashboard live member search JSON endpoint."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.models import Member, MemberMembership, MembershipPackage


@override_settings(SECURE_SSL_REDIRECT=False)
class MemberLiveSearchTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            'livesearch', 'livesearch@test.com', 'pass'
        )
        self.client.force_login(self.user)
        self.url = reverse('members:member_live_search')
        today = timezone.now().date()
        self.pkg = MembershipPackage.objects.create(
            name='Gym Monthly',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=1000,
            rack_rate=1000,
            is_active=True,
        )
        self.member = Member.objects.create(
            reg_no='LS1179',
            name='Krishna Pathak',
            phone='+919876543210',
            email='krishna@example.com',
        )
        MemberMembership.objects.create(
            member=self.member,
            package=self.pkg,
            plan='Monthly',
            start_date=today - timedelta(days=5),
            end_date=today + timedelta(days=25),
            status=MemberMembership.STATUS_ACTIVE,
        )
        Member.objects.create(
            reg_no='LS999',
            name='Riya Sharma',
            phone='+919999988877',
        )

    def test_requires_login(self):
        self.client.logout()
        resp = self.client.get(self.url, {'q': 'krishna'})
        self.assertEqual(resp.status_code, 302)

    def test_short_query_returns_empty(self):
        resp = self.client.get(self.url, {'q': 'k'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['results'], [])

    def test_live_results_include_profile_fields(self):
        resp = self.client.get(self.url, {'q': 'krishna'})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data['results']), 1)
        row = data['results'][0]
        self.assertEqual(row['id'], self.member.pk)
        self.assertEqual(row['name'], 'Krishna Pathak')
        self.assertEqual(row['reg_no'], 'LS1179')
        self.assertIn('9876543210', row['phone'])
        self.assertTrue(row['url'].endswith(f'/members/{self.member.pk}/'))
        self.assertEqual(row['status'], 'Active')
        self.assertTrue(row['package'])

    def test_phone_search(self):
        resp = self.client.get(self.url, {'q': '9876543210'})
        self.assertEqual(resp.status_code, 200)
        ids = [r['id'] for r in resp.json()['results']]
        self.assertEqual(ids, [self.member.pk])

    def test_dashboard_wires_live_search(self):
        html = self.client.get(reverse('dashboard')).content.decode()
        self.assertIn('dashMemberSearchInput', html)
        self.assertIn('data-member-live-search', html)
        self.assertIn('/members/search/live/', html)
        self.assertIn('shg_member_live_search.js', html)
        self.assertIn('data-member-live-create-sale', html)
        self.assertIn('/members/add/', html)

    def test_new_sale_prefills_phone_from_query(self):
        resp = self.client.get(reverse('members:member_add'), {'phone': '9876501234'})
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('9876501234', html)
        # Canonical E.164 preferred when valid 10-digit India mobile
        self.assertIn('+919876501234', html)

    def test_member_list_wires_live_search(self):
        html = self.client.get(reverse('members:member_list')).content.decode()
        self.assertIn('data-member-live-search', html)
        self.assertIn('data-member-live-enter="submit"', html)

    def test_workout_dest_url(self):
        resp = self.client.get(self.url, {'q': 'krishna', 'dest': 'workout'})
        self.assertEqual(resp.status_code, 200)
        row = resp.json()['results'][0]
        self.assertIn('/plans/generate/', row['url'])

    def test_diet_dest_url(self):
        resp = self.client.get(self.url, {'q': 'krishna', 'dest': 'diet'})
        self.assertEqual(resp.status_code, 200)
        row = resp.json()['results'][0]
        self.assertIn('/diet/generate/', row['url'])
