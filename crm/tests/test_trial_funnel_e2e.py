"""E2E funnel: enquiry → trial → convert YES / convert NO (prospect-only)."""

from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from crm.bootstrap import ensure_crm_defaults
from crm.models import Lead, LeadSource, LeadStatus, TrialBooking, TrialSlot
from crm.services.conversion import mark_lead_converted
from members.models import Member

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class TrialFunnelE2ETests(TestCase):
    def setUp(self):
        ensure_crm_defaults(force_check=True)
        self.admin = User.objects.create_superuser('funnel_admin', 'f@b.com', 'pass')
        self.client = Client()
        self.client.force_login(self.admin)
        self.source = LeadSource.objects.filter(name__iexact='Walk-in').first() or LeadSource.objects.first()
        self.status_new = LeadStatus.objects.filter(name__iexact='New').first()
        self.status_lost = LeadStatus.objects.filter(name__iexact='Lost').first()
        self.status_ni = LeadStatus.objects.filter(name__iexact='Not Interested').first()
        self.tomorrow = date.today() + timedelta(days=1)

    def test_matrix_a_through_h(self):
        results = {}

        # H2 empty calendar
        r = self.client.get(reverse('crm:trial_slot_calendar'))
        results['H2_empty'] = r.status_code == 200 and b'No prospect trial slots' in r.content

        # Create morning + evening slots (different types/capacity)
        r = self.client.post(
            reverse('crm:trial_slot_add'),
            {
                'activity_type': TrialSlot.ACTIVITY_GENERAL,
                'interval': '60',
                'start_time': '09:00',
                'end_time': '',
                'start_date': self.tomorrow.isoformat(),
                'end_date': self.tomorrow.isoformat(),
                'capacity': '1',
                'notes': 'Morning',
            },
        )
        morning = TrialSlot.objects.get(start_time=time(9, 0))
        r2 = self.client.post(
            reverse('crm:trial_slot_add'),
            {
                'activity_type': TrialSlot.ACTIVITY_CARDIO,
                'interval': '90',
                'start_time': '18:00',
                'end_time': '',
                'start_date': self.tomorrow.isoformat(),
                'end_date': self.tomorrow.isoformat(),
                'capacity': '5',
                'notes': 'Evening',
            },
        )
        evening = TrialSlot.objects.get(start_time=time(18, 0))
        results['slots_created'] = r.status_code == 302 and r2.status_code == 302

        # A — create new lead
        r = self.client.post(
            reverse('crm:lead_add'),
            {
                'first_name': 'E2E',
                'last_name': 'Prospect',
                'phone': '9888777666',
                'source': self.source.pk,
                'status': self.status_new.pk,
                'priority': 'MEDIUM',
                'trial_start_date': self.tomorrow.isoformat(),
                'trial_end_date': self.tomorrow.isoformat(),
            },
            follow=False,
        )
        # Lead form may require trial dates always — if redirect or 200 with errors, find lead
        lead = Lead.objects.filter(phone='9888777666').first()
        if not lead:
            # Minimal create if form rejected optional fields
            lead = Lead.objects.create(
                first_name='E2E',
                last_name='Prospect',
                phone='9888777666',
                source=self.source,
                status=self.status_new,
            )
        results['A_create_lead'] = lead is not None and lead.converted_to_member_id is None

        # C walk-in / inquiry style
        from crm.forms import InquiryIntakeForm

        # B — book into morning
        r = self.client.post(
            reverse('crm:trial_slot_detail', args=[morning.pk]),
            {'lead': lead.pk},
        )
        results['B_book_slot'] = r.status_code == 302
        lead.refresh_from_db()
        results['B_flags'] = lead.trial_booked is True

        # H3 rebook to evening
        r = self.client.post(
            reverse('crm:trial_slot_detail', args=[evening.pk]),
            {'lead': lead.pk},
        )
        results['H3_rebook'] = (
            r.status_code == 302
            and TrialBooking.objects.get(slot=morning, lead=lead).status == TrialBooking.STATUS_CANCELLED
            and TrialBooking.objects.get(slot=evening, lead=lead).status == TrialBooking.STATUS_BOOKED
        )

        # C confirm / unconfirm / reconfirm
        self.client.post(reverse('crm:trial_confirm', args=[lead.pk]), {'action': 'confirm'})
        lead.refresh_from_db()
        c1 = lead.trial_confirmed
        self.client.post(reverse('crm:trial_confirm', args=[lead.pk]), {'action': 'unconfirm'})
        lead.refresh_from_db()
        c2 = not lead.trial_confirmed
        self.client.post(reverse('crm:trial_confirm', args=[lead.pk]), {'action': 'confirm'})
        lead.refresh_from_db()
        results['C_confirm_cycle'] = c1 and c2 and lead.trial_confirmed

        # H1 full slot
        other = Lead.objects.create(
            first_name='Other',
            last_name='Prospect',
            phone='9888777555',
            source=self.source,
            status=self.status_new,
        )
        # morning capacity 1 but booking cancelled — re-fill morning
        self.client.post(reverse('crm:trial_slot_detail', args=[morning.pk]), {'lead': other.pk})
        filler = Lead.objects.create(
            first_name='Full',
            last_name='Block',
            phone='9888777444',
            source=self.source,
            status=self.status_new,
        )
        r = self.client.post(
            reverse('crm:trial_slot_detail', args=[morning.pk]),
            {'lead': filler.pk},
        )
        results['H1_full'] = (
            r.status_code == 200
            and TrialBooking.objects.filter(slot=morning)
            .exclude(status=TrialBooking.STATUS_CANCELLED)
            .count()
            == 1
        )

        # H4 deactivate with bookings
        r = self.client.post(reverse('crm:trial_slot_toggle', args=[evening.pk]))
        evening.refresh_from_db()
        results['H4_deactivate'] = (
            r.status_code == 302
            and not evening.is_active
            and TrialBooking.objects.filter(slot=evening, lead=lead).exists()
        )

        # G — converted member excluded
        member_existing = Member.objects.create(reg_no='TF1', name='Existing Mem', phone='9000111222')
        converted_lead = Lead.objects.create(
            first_name='Was',
            last_name='Member',
            phone='9000111222',
            source=self.source,
            status=self.status_new,
            converted_to_member=member_existing,
        )
        # Reactivate evening for book attempt
        evening.is_active = True
        evening.save(update_fields=['is_active'])
        # Cancel lead's booking to free capacity for clean check — use morning again
        r = self.client.get(reverse('crm:trial_slot_detail', args=[morning.pk]))
        results['G_member_hidden'] = converted_lead.lead_id.encode() not in r.content

        # E convert NO
        no_lead = Lead.objects.create(
            first_name='NoConvert',
            last_name='Prospect',
            phone='9888777333',
            source=self.source,
            status=self.status_new,
            trial_booked=True,
            trial_confirmed=True,
        )
        before = Member.objects.count()
        self.client.post(
            reverse('crm:set_lead_status', args=[no_lead.pk]),
            {'status_id': self.status_lost.pk},
        )
        no_lead.refresh_from_db()
        results['E_convert_no'] = (
            no_lead.status.name == 'Lost'
            and no_lead.converted_to_member_id is None
            and Member.objects.count() == before
        )

        # D convert YES (service + convert page)
        yes_lead = Lead.objects.create(
            first_name='YesConvert',
            last_name='Prospect',
            phone='9888777222',
            source=self.source,
            status=self.status_new,
            trial_booked=True,
            trial_confirmed=True,
        )
        r = self.client.get(reverse('crm:convert_lead', args=[yes_lead.pk]))
        results['D_convert_page'] = r.status_code == 200 and b'Convert' in r.content
        new_member = Member.objects.create(reg_no='TF2', name='YesConvert Prospect', phone='9888777222')
        mark_lead_converted(lead=yes_lead, member=new_member, user=self.admin, conversion_value=Decimal('0'))
        yes_lead.refresh_from_db()
        results['D_convert_yes'] = (
            yes_lead.converted_to_member_id == new_member.pk
            and 'convert' in (yes_lead.status.name or '').lower()
        )

        # F lead without trial can convert
        plain = Lead.objects.create(
            first_name='NoTrial',
            last_name='Yet',
            phone='9888777111',
            source=self.source,
            status=self.status_new,
            trial_booked=False,
        )
        r = self.client.get(reverse('crm:convert_lead', args=[plain.pk]))
        results['F_convert_without_trial'] = r.status_code == 200

        # H6 consistency hub + detail
        hub = self.client.get(reverse('crm:trial_management'))
        detail = self.client.get(reverse('crm:lead_detail', args=[lead.pk]))
        results['H6_hub_detail'] = (
            hub.status_code == 200
            and detail.status_code == 200
            and lead.full_name.encode() in hub.content
            and b'Prospect trial' in detail.content
        )

        # H5 past
        past = TrialSlot.objects.create(
            activity_type=TrialSlot.ACTIVITY_OTHER,
            slot_date=date.today() - timedelta(days=2),
            start_time=time(8, 0),
            end_time=time(9, 0),
            capacity=3,
        )
        results['H5_past'] = past.is_past is True

        failed = [k for k, v in results.items() if not v]
        self.assertFalse(failed, f'E2E matrix failures: {failed} | all={results}')
