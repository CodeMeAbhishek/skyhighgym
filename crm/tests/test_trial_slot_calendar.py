"""Prospect trial slot calendar — enquiry funnel, not members."""

from datetime import date, time, timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from crm.bootstrap import ensure_crm_defaults
from crm.models import Lead, LeadSource, LeadStatus, TrialBooking, TrialSlot
from members.enhanced_permissions import has_model_permission
from members.models import Member

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class TrialSlotCalendarTests(TestCase):
    def setUp(self):
        ensure_crm_defaults(force_check=True)
        self.admin = User.objects.create_superuser('slot_admin', 's@b.com', 'pass')
        self.client = Client()
        self.client.force_login(self.admin)
        self.source = LeadSource.objects.filter(is_active=True).first()
        self.status_new = LeadStatus.objects.filter(name__iexact='New').first()
        self.status_lost = LeadStatus.objects.filter(name__iexact='Lost').first()
        self.tomorrow = date.today() + timedelta(days=1)
        self.yesterday = date.today() - timedelta(days=1)

    def _lead(self, first='Prospect', last='One', phone='9111000001', **kwargs):
        defaults = dict(
            first_name=first,
            last_name=last,
            phone=phone,
            source=self.source,
            status=self.status_new,
        )
        defaults.update(kwargs)
        return Lead.objects.create(**defaults)

    def _slot(self, **kwargs):
        defaults = dict(
            activity_type=TrialSlot.ACTIVITY_GENERAL,
            slot_date=self.tomorrow,
            start_time=time(10, 0),
            end_time=time(11, 0),
            capacity=2,
            is_active=True,
        )
        defaults.update(kwargs)
        return TrialSlot.objects.create(**defaults)

    def test_calendar_empty_state(self):
        resp = self.client.get(reverse('crm:trial_slot_calendar'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'No prospect trial slots')
        self.assertContains(resp, 'enquiries and walk-in prospects')

    def test_create_slots_range(self):
        end = self.tomorrow + timedelta(days=1)
        resp = self.client.post(
            reverse('crm:trial_slot_add'),
            {
                'activity_type': TrialSlot.ACTIVITY_PT,
                'interval': '60',
                'start_time': '09:00',
                'end_time': '',
                'start_date': self.tomorrow.isoformat(),
                'end_date': end.isoformat(),
                'capacity': '3',
                'notes': 'Morning PT intro',
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(TrialSlot.objects.count(), 2)
        self.assertTrue(TrialSlot.objects.filter(activity_type=TrialSlot.ACTIVITY_PT).exists())

    def test_book_new_enquiry(self):
        lead = self._lead()
        slot = self._slot()
        resp = self.client.post(
            reverse('crm:trial_slot_detail', args=[slot.pk]),
            {'lead': lead.pk, 'notes': 'first visit'},
        )
        self.assertEqual(resp.status_code, 302)
        lead.refresh_from_db()
        self.assertTrue(lead.trial_booked)
        self.assertEqual(lead.trial_start_date, slot.slot_date)
        self.assertEqual(TrialBooking.objects.filter(lead=lead, slot=slot).count(), 1)

    def test_rebook_cancels_other_slot(self):
        lead = self._lead()
        slot_a = self._slot(start_time=time(9, 0), end_time=time(10, 0))
        slot_b = self._slot(start_time=time(16, 0), end_time=time(17, 0), activity_type=TrialSlot.ACTIVITY_CARDIO)
        self.client.post(reverse('crm:trial_slot_detail', args=[slot_a.pk]), {'lead': lead.pk})
        self.client.post(reverse('crm:trial_slot_detail', args=[slot_b.pk]), {'lead': lead.pk})
        a = TrialBooking.objects.get(slot=slot_a, lead=lead)
        b = TrialBooking.objects.get(slot=slot_b, lead=lead)
        self.assertEqual(a.status, TrialBooking.STATUS_CANCELLED)
        self.assertEqual(b.status, TrialBooking.STATUS_BOOKED)

    def test_full_slot_rejects_overbook(self):
        slot = self._slot(capacity=1)
        lead1 = self._lead(first='A', phone='9111000011')
        lead2 = self._lead(first='B', phone='9111000012')
        self.client.post(reverse('crm:trial_slot_detail', args=[slot.pk]), {'lead': lead1.pk})
        resp = self.client.post(
            reverse('crm:trial_slot_detail', args=[slot.pk]),
            {'lead': lead2.pk},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'full', status_code=200)
        self.assertEqual(
            TrialBooking.objects.filter(slot=slot).exclude(status=TrialBooking.STATUS_CANCELLED).count(),
            1,
        )

    def test_confirm_unconfirm_on_lead(self):
        lead = self._lead(trial_booked=True, trial_confirmed=False)
        self.client.post(reverse('crm:trial_confirm', args=[lead.pk]), {'action': 'confirm'})
        lead.refresh_from_db()
        self.assertTrue(lead.trial_confirmed)
        self.client.post(reverse('crm:trial_confirm', args=[lead.pk]), {'action': 'unconfirm'})
        lead.refresh_from_db()
        self.assertFalse(lead.trial_confirmed)

    def test_deactivate_with_bookings_safe(self):
        slot = self._slot()
        lead = self._lead()
        TrialBooking.objects.create(slot=slot, lead=lead, status=TrialBooking.STATUS_BOOKED)
        resp = self.client.post(reverse('crm:trial_slot_toggle', args=[slot.pk]))
        self.assertEqual(resp.status_code, 302)
        slot.refresh_from_db()
        self.assertFalse(slot.is_active)
        self.assertEqual(TrialBooking.objects.filter(slot=slot).count(), 1)

    def test_converted_lead_not_in_book_queryset(self):
        member = Member.objects.create(reg_no='TMEM1', name='Already Member', phone='9111999999')
        lead = self._lead(first='Old', phone='9111999999', converted_to_member=member)
        slot = self._slot()
        form_resp = self.client.get(reverse('crm:trial_slot_detail', args=[slot.pk]))
        self.assertEqual(form_resp.status_code, 200)
        self.assertNotContains(form_resp, lead.lead_id)
        # Direct POST must also fail validation
        post = self.client.post(
            reverse('crm:trial_slot_detail', args=[slot.pk]),
            {'lead': lead.pk},
        )
        self.assertEqual(post.status_code, 200)
        self.assertEqual(TrialBooking.objects.filter(lead=lead).count(), 0)

    def test_convert_no_lost_no_member(self):
        lead = self._lead(trial_booked=True, trial_confirmed=True)
        before_members = Member.objects.count()
        resp = self.client.post(
            reverse('crm:set_lead_status', args=[lead.pk]),
            {'status_id': self.status_lost.pk, 'next': reverse('crm:trial_management')},
        )
        self.assertEqual(resp.status_code, 302)
        lead.refresh_from_db()
        self.assertEqual(lead.status.name, 'Lost')
        self.assertIsNone(lead.converted_to_member_id)
        self.assertEqual(Member.objects.count(), before_members)

    def test_past_slot_flagged(self):
        slot = self._slot(slot_date=self.yesterday, start_time=time(8, 0), end_time=time(9, 0))
        self.assertTrue(slot.is_past)
        resp = self.client.get(
            reverse('crm:trial_slot_calendar'),
            {
                'week': (self.yesterday - timedelta(days=self.yesterday.weekday())).isoformat(),
                'day': self.yesterday.isoformat(),
                'show': 'all',
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Past')

    def test_hub_lists_booked_prospect(self):
        lead = self._lead(trial_booked=True)
        resp = self.client.get(reverse('crm:trial_management'))
        self.assertContains(resp, lead.first_name)
        self.assertContains(resp, 'Prospect trial slots')
        self.assertTrue(has_model_permission(self.admin, 'Lead', 'view'))
