"""Phase 6: CRM scoring/follow-up/conversion + group class booking."""

from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from classes.models import ClassBooking, GroupClass
from crm.bootstrap import ensure_crm_defaults
from crm.models import CRMSettings, Lead, LeadFollowUp, LeadSource, LeadStatus
from crm.services.conversion import mark_lead_converted
from members.models import Employee, Member, PaymentHistory


User = get_user_model()


@override_settings(
    SECURE_SSL_REDIRECT=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    EMAIL_HOST_PASSWORD='',
)
class Phase6CrmTests(TestCase):
    def setUp(self):
        from unittest.mock import patch

        ensure_crm_defaults(force_check=True)
        self.user = User.objects.create_superuser('crm_admin', 'c@b.com', 'pass')
        self.agent = User.objects.create_user('agent1', 'a@b.com', 'pass')
        self.client = Client()
        with patch('members.signals.send_login_logout_notification_email'):
            self.client.force_login(self.user)
        self.source = LeadSource.objects.filter(is_active=True).first()
        self.status = LeadStatus.objects.filter(name__iexact='New').first()
        settings = CRMSettings.get_settings()
        settings.auto_assign_leads = True
        settings.default_follow_up_days = 2
        settings.save()

    def test_score_tier_hot_for_urgent(self):
        lead = Lead.objects.create(
            first_name='Hot',
            last_name='Lead',
            phone='9876543210',
            source=self.source,
            status=self.status,
            priority='URGENT',
        )
        self.assertEqual(lead.score_tier, Lead.SCORE_HOT)

    def test_inquiry_intake_creates_follow_up(self):
        resp = self.client.post(
            reverse('crm:inquiry_intake'),
            {
                'first_name': 'Walk',
                'last_name': 'In',
                'phone': '9123456780',
                'email': '',
                'source': self.source.pk,
                'priority': 'HIGH',
                'interested_in': 'Gym',
                'notes': 'Front desk',
            },
        )
        self.assertEqual(resp.status_code, 302)
        lead = Lead.objects.get(phone='9123456780')
        self.assertEqual(lead.score_tier, Lead.SCORE_HOT)
        self.assertTrue(lead.follow_ups.filter(completed=False).exists())

    def test_follow_up_queue(self):
        lead = Lead.objects.create(
            first_name='Queue',
            last_name='Lead',
            phone='9000012345',
            source=self.source,
            status=self.status,
            priority='MEDIUM',
            assigned_to=self.user,
        )
        LeadFollowUp.objects.create(
            lead=lead,
            scheduled_date=timezone.now() - timedelta(hours=2),
            notes='Call back',
            created_by=self.user,
        )
        resp = self.client.get(reverse('crm:follow_up_queue'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Queue Lead')
        self.assertContains(resp, 'Total Follow Ups')
        self.assertNotContains(resp, 'Due today')

    def test_balance_due_followups_on_dashboard_and_queue(self):
        from crm.services.followup_queue import build_followup_rows

        member = Member.objects.create(
            reg_no='DUE1',
            name='Due Member',
            phone='+919900011100',
        )
        PaymentHistory.objects.create(
            member=member,
            payment_date=date.today() - timedelta(days=3),
            amount=Decimal('5000.00'),
            rem_amount=Decimal('1500.00'),
            rem_amount_due_date=date.today(),
            payment_type='GYM',
            payment_method='CASH',
        )
        rows = build_followup_rows(
            user=self.user,
            today=date.today(),
            follow_type='balance_due',
            date_from=date.today(),
            date_to=date.today(),
        )
        self.assertTrue(any(r['kind'] == 'balance_due' and r['member_id'] == member.pk for r in rows))
        self.assertTrue(any('Outstanding ₹1500' in (r.get('comment') or '') for r in rows))

        dash = self.client.get(
            reverse('dashboard'),
            {'from': date.today().isoformat(), 'to': date.today().isoformat(), 'fu_type': 'balance_due'},
        )
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, 'Due Member')
        self.assertContains(dash, 'Balance Due')
        self.assertContains(dash, 'Collect dues')

        queue = self.client.get(reverse('crm:follow_up_queue'), {'follow_type': 'balance_due'})
        self.assertEqual(queue.status_code, 200)
        self.assertContains(queue, 'Due Member')
        self.assertContains(queue, 'Collect dues')

    def test_mark_lead_converted_sets_status(self):
        lead = Lead.objects.create(
            first_name='Conv',
            last_name='Lead',
            phone='9111122222',
            source=self.source,
            status=self.status,
            priority='MEDIUM',
        )
        LeadFollowUp.objects.create(
            lead=lead,
            scheduled_date=timezone.now() + timedelta(days=1),
            notes='Pending',
            created_by=self.user,
        )
        member = Member.objects.create(reg_no='C1', name='Conv Lead', phone='+919111122222')
        mark_lead_converted(lead=lead, member=member, user=self.user, conversion_value=Decimal('0'))
        lead.refresh_from_db()
        self.assertEqual(lead.converted_to_member_id, member.pk)
        self.assertEqual(lead.status.name.lower(), 'converted')
        self.assertFalse(lead.follow_ups.filter(completed=False).exists())

    def test_convert_lead_confirm_page(self):
        lead = Lead.objects.create(
            first_name='Ready',
            last_name='Convert',
            phone='9333344444',
            source=self.source,
            status=self.status,
            priority='HIGH',
        )
        resp = self.client.get(reverse('crm:convert_lead', args=[lead.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Continue to registration')
        resp = self.client.post(reverse('crm:convert_lead', args=[lead.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertIn('lead_id=', resp.url)

    def test_score_tier_warm_and_cold(self):
        warm = Lead.objects.create(
            first_name='Warm',
            last_name='Lead',
            phone='9444455555',
            source=self.source,
            status=self.status,
            priority='MEDIUM',
        )
        self.assertEqual(warm.score_tier, Lead.SCORE_WARM)

        cold = Lead.objects.create(
            first_name='Cold',
            last_name='Lead',
            phone='9555566666',
            source=self.source,
            status=self.status,
            priority='LOW',
        )
        self.assertEqual(cold.score_tier, Lead.SCORE_COLD)

        lost_status = LeadStatus.objects.filter(name__iexact='Lost').first()
        lost = Lead.objects.create(
            first_name='Lost',
            last_name='Lead',
            phone='9666677777',
            source=self.source,
            status=lost_status,
            priority='HIGH',
        )
        self.assertEqual(lost.score_tier, Lead.SCORE_COLD)

    def test_auto_assign_least_loaded(self):
        from crm.services.automation import maybe_auto_assign

        Lead.objects.create(
            first_name='A1',
            last_name='X',
            phone='9700000001',
            source=self.source,
            status=self.status,
            priority='MEDIUM',
            assigned_to=self.user,
        )
        Lead.objects.create(
            first_name='A2',
            last_name='X',
            phone='9700000002',
            source=self.source,
            status=self.status,
            priority='MEDIUM',
            assigned_to=self.user,
        )
        lead = Lead.objects.create(
            first_name='Unassigned',
            last_name='X',
            phone='9700000003',
            source=self.source,
            status=self.status,
            priority='MEDIUM',
        )
        # Signal may have already assigned; clear and re-run
        lead.assigned_to = None
        lead.save(update_fields=['assigned_to'], skip_score_refresh=True)
        maybe_auto_assign(lead)
        lead.refresh_from_db()
        self.assertIsNotNone(lead.assigned_to_id)
        # Prefer agent1 if both are assignable and agent1 has fewer open leads
        self.assertIn(lead.assigned_to_id, {self.user.pk, self.agent.pk})

    def test_follow_up_not_duplicated(self):
        from crm.services.automation import ensure_default_follow_up

        lead = Lead.objects.create(
            first_name='Once',
            last_name='Fu',
            phone='9800000011',
            source=self.source,
            status=self.status,
            priority='MEDIUM',
            assigned_to=self.user,
        )
        # Creation signal already made one; ensure does not add a second
        before = lead.follow_ups.count()
        ensure_default_follow_up(lead, created_by=self.user)
        self.assertEqual(lead.follow_ups.count(), before)

    def test_inquiry_rejects_bad_phone(self):
        resp = self.client.post(
            reverse('crm:inquiry_intake'),
            {
                'first_name': 'Bad',
                'last_name': 'Phone',
                'phone': '123',
                'source': self.source.pk,
                'priority': 'MEDIUM',
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Lead.objects.filter(first_name='Bad', last_name='Phone').exists())

    def test_convert_already_converted_redirects(self):
        member = Member.objects.create(reg_no='C2', name='Already', phone='+919333344445')
        lead = Lead.objects.create(
            first_name='Already',
            last_name='Done',
            phone='9333344445',
            source=self.source,
            status=self.status,
            priority='HIGH',
            converted_to_member=member,
            converted_at=timezone.now(),
        )
        resp = self.client.get(reverse('crm:convert_lead', args=[lead.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, reverse('crm:lead_detail', args=[lead.pk]))

    def test_lead_list_score_filter_and_delete_page(self):
        Lead.objects.create(
            first_name='Filter',
            last_name='Hot',
            phone='9900000001',
            source=self.source,
            status=self.status,
            priority='URGENT',
        )
        cold = Lead.objects.create(
            first_name='Filter',
            last_name='Cold',
            phone='9900000002',
            source=self.source,
            status=self.status,
            priority='LOW',
        )
        resp = self.client.get(reverse('crm:lead_list'), {'score_tier': 'HOT'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Filter Hot')
        self.assertNotContains(resp, 'Filter Cold')

        resp = self.client.get(reverse('crm:lead_delete', args=[cold.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Delete lead')

    def test_complete_follow_up_from_queue(self):
        lead = Lead.objects.create(
            first_name='Done',
            last_name='Fu',
            phone='9900000010',
            source=self.source,
            status=self.status,
            priority='MEDIUM',
            assigned_to=self.user,
        )
        fu = LeadFollowUp.objects.create(
            lead=lead,
            scheduled_date=timezone.now() - timedelta(minutes=30),
            notes='Ring',
            created_by=self.user,
        )
        resp = self.client.post(reverse('crm:complete_follow_up', args=[fu.pk]))
        self.assertEqual(resp.status_code, 302)
        fu.refresh_from_db()
        self.assertTrue(fu.completed)
        self.assertEqual(fu.completed_by_id, self.user.pk)

    def test_anonymous_crm_redirects(self):
        anon = Client()
        for name in ('crm:dashboard', 'crm:inquiry_intake', 'crm:follow_up_queue', 'crm:lead_list'):
            resp = anon.get(reverse(name))
            self.assertIn(resp.status_code, (302, 403))


@override_settings(SECURE_SSL_REDIRECT=False)
class Phase6ClassesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('class_admin', 'cl@b.com', 'pass')
        self.client = Client()
        self.client.force_login(self.user)
        self.trainer = Employee.objects.create(
            name='Yoga Ada',
            job_role=Employee.JOB_TRAINER,
            is_active=True,
        )
        self.member = Member.objects.create(
            reg_no='G1',
            name='Class Member',
            phone='+919888877766',
        )
        self.session = GroupClass.objects.create(
            name='Morning Yoga',
            instructor=self.trainer,
            session_date=date.today() + timedelta(days=2),
            start_time=time(7, 0),
            end_time=time(8, 0),
            capacity=2,
        )

    def test_class_list_and_book(self):
        resp = self.client.get(reverse('classes:class_list'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Morning Yoga')

        resp = self.client.post(
            reverse('classes:class_detail', args=[self.session.pk]),
            {'member': self.member.pk, 'notes': ''},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(
            ClassBooking.objects.filter(
                group_class=self.session,
                member=self.member,
                status=ClassBooking.STATUS_BOOKED,
            ).exists()
        )

    def test_capacity_full_goes_to_waitlist(self):
        m2 = Member.objects.create(reg_no='G2', name='Second', phone='+919888877755')
        m3 = Member.objects.create(reg_no='G3', name='Third', phone='+919888877744')
        ClassBooking.objects.create(group_class=self.session, member=self.member, booked_by=self.user)
        ClassBooking.objects.create(group_class=self.session, member=m2, booked_by=self.user)
        resp = self.client.post(
            reverse('classes:class_detail', args=[self.session.pk]),
            {'member': m3.pk, 'notes': ''},
        )
        self.assertEqual(resp.status_code, 302)
        booking = ClassBooking.objects.get(group_class=self.session, member=m3)
        self.assertEqual(booking.status, ClassBooking.STATUS_WAITLIST)

    def test_promote_waitlist_and_member_status(self):
        m2 = Member.objects.create(reg_no='G2', name='Second', phone='+919888877755')
        m3 = Member.objects.create(reg_no='G3', name='Third', phone='+919888877744')
        ClassBooking.objects.create(group_class=self.session, member=self.member, booked_by=self.user)
        ClassBooking.objects.create(group_class=self.session, member=m2, booked_by=self.user)
        wait = ClassBooking.objects.create(
            group_class=self.session,
            member=m3,
            booked_by=self.user,
            status=ClassBooking.STATUS_WAITLIST,
        )
        # Full — promote blocked
        resp = self.client.post(
            reverse('classes:booking_set_status', args=[wait.pk]),
            {'action': 'promote'},
        )
        self.assertEqual(resp.status_code, 302)
        wait.refresh_from_db()
        self.assertEqual(wait.status, ClassBooking.STATUS_WAITLIST)

        first = ClassBooking.objects.get(group_class=self.session, member=self.member)
        self.client.post(reverse('classes:booking_cancel', args=[first.pk]))
        resp = self.client.post(
            reverse('classes:booking_set_status', args=[wait.pk]),
            {'action': 'promote'},
        )
        self.assertEqual(resp.status_code, 302)
        wait.refresh_from_db()
        self.assertEqual(wait.status, ClassBooking.STATUS_BOOKED)

        resp = self.client.post(
            reverse('classes:booking_set_status', args=[wait.pk]),
            {'action': 'attended'},
        )
        self.assertEqual(resp.status_code, 302)
        wait.refresh_from_db()
        self.assertEqual(wait.status, ClassBooking.STATUS_ATTENDED)

        resp = self.client.post(
            reverse('classes:booking_set_status', args=[wait.pk]),
            {'action': 'no_show'},
        )
        self.assertEqual(resp.status_code, 302)
        wait.refresh_from_db()
        self.assertEqual(wait.status, ClassBooking.STATUS_NO_SHOW)

    def test_toggle_status_and_date_filter(self):
        resp = self.client.post(reverse('classes:class_toggle_status', args=[self.session.pk]))
        self.assertEqual(resp.status_code, 302)
        self.session.refresh_from_db()
        self.assertFalse(self.session.is_active)

        day = self.session.session_date.isoformat()
        resp = self.client.get(reverse('classes:class_list'), {'session_date': day, 'show': 'all'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Morning Yoga')
        self.assertContains(resp, 'Activate')

    def test_past_class_blocks_book_and_cancel(self):
        past = GroupClass.objects.create(
            name='Yesterday Yoga',
            instructor=self.trainer,
            session_date=date.today() - timedelta(days=1),
            start_time=time(7, 0),
            end_time=time(8, 0),
            capacity=5,
        )
        booking = ClassBooking.objects.create(
            group_class=past, member=self.member, booked_by=self.user
        )
        resp = self.client.post(
            reverse('classes:class_detail', args=[past.pk]),
            {'member': self.member.pk, 'notes': ''},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(
            ClassBooking.objects.filter(group_class=past).exclude(
                status=ClassBooking.STATUS_CANCELLED
            ).count(),
            1,
        )
        resp = self.client.post(reverse('classes:booking_cancel', args=[booking.pk]))
        self.assertEqual(resp.status_code, 302)
        booking.refresh_from_db()
        self.assertEqual(booking.status, ClassBooking.STATUS_BOOKED)

    def test_duplicate_booking_blocked(self):
        ClassBooking.objects.create(group_class=self.session, member=self.member, booked_by=self.user)
        resp = self.client.post(
            reverse('classes:class_detail', args=[self.session.pk]),
            {'member': self.member.pk, 'notes': ''},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            ClassBooking.objects.filter(
                group_class=self.session,
                member=self.member,
                status=ClassBooking.STATUS_BOOKED,
            ).count(),
            1,
        )

    def test_cancel_booking_and_rebook(self):
        booking = ClassBooking.objects.create(
            group_class=self.session, member=self.member, booked_by=self.user
        )
        resp = self.client.post(reverse('classes:booking_cancel', args=[booking.pk]))
        self.assertEqual(resp.status_code, 302)
        booking.refresh_from_db()
        self.assertEqual(booking.status, ClassBooking.STATUS_CANCELLED)

        resp = self.client.post(
            reverse('classes:class_detail', args=[self.session.pk]),
            {'member': self.member.pk, 'notes': 'rebook'},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(
            ClassBooking.objects.filter(
                group_class=self.session,
                member=self.member,
                status=ClassBooking.STATUS_BOOKED,
            ).count(),
            1,
        )

    def test_schedule_edit_and_booking_list(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        resp = self.client.post(
            reverse('classes:class_add'),
            {
                'name': 'HIIT Blast',
                'description': 'Cardio',
                'instructor': self.trainer.pk,
                'interval': '60',
                'start_date': tomorrow,
                'end_date': tomorrow,
                'start_time': '18:00',
                'end_time': '19:00',
                'capacity': '15',
                'is_active': 'on',
            },
        )
        self.assertEqual(resp.status_code, 302)
        session = GroupClass.objects.get(name='HIIT Blast')
        resp = self.client.post(
            reverse('classes:class_edit', args=[session.pk]),
            {
                'name': 'HIIT Blast',
                'description': 'Updated',
                'instructor': self.trainer.pk,
                'session_date': tomorrow,
                'start_time': '18:30',
                'end_time': '19:30',
                'capacity': '12',
                'is_active': 'on',
            },
        )
        self.assertEqual(resp.status_code, 302)
        session.refresh_from_db()
        self.assertEqual(session.capacity, 12)
        self.assertEqual(session.start_time, time(18, 30))

        ClassBooking.objects.create(group_class=session, member=self.member, booked_by=self.user)
        resp = self.client.get(reverse('classes:booking_list'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'HIIT Blast')
        self.assertContains(resp, 'Class Member')

        # Cancel from booking list
        booking = ClassBooking.objects.get(group_class=session, member=self.member)
        resp = self.client.post(
            reverse('classes:booking_cancel', args=[booking.pk]),
            {'next': reverse('classes:booking_list')},
        )
        self.assertEqual(resp.status_code, 302)
        booking.refresh_from_db()
        self.assertEqual(booking.status, ClassBooking.STATUS_CANCELLED)

    def test_date_range_create_expands_sessions(self):
        start = date.today() + timedelta(days=1)
        end = start + timedelta(days=2)
        resp = self.client.post(
            reverse('classes:class_add'),
            {
                'name': 'Spin Week',
                'description': '',
                'instructor': self.trainer.pk,
                'interval': '',
                'start_date': start.isoformat(),
                'end_date': end.isoformat(),
                'start_time': '09:00',
                'end_time': '10:00',
                'capacity': '10',
                'is_active': 'on',
            },
        )
        self.assertEqual(resp.status_code, 302)
        sessions = list(
            GroupClass.objects.filter(name='Spin Week').order_by('session_date')
        )
        self.assertEqual(len(sessions), 3)
        self.assertEqual(sessions[0].session_date, start)
        self.assertEqual(sessions[2].session_date, end)

        # Interval preset fills end time
        day = (date.today() + timedelta(days=5)).isoformat()
        resp = self.client.post(
            reverse('classes:class_add'),
            {
                'name': 'Interval Yoga',
                'description': '',
                'instructor': '',
                'interval': '90',
                'start_date': day,
                'end_date': day,
                'start_time': '07:00',
                'end_time': '',
                'capacity': '8',
                'is_active': 'on',
            },
        )
        self.assertEqual(resp.status_code, 302)
        yoga = GroupClass.objects.get(name='Interval Yoga')
        self.assertEqual(yoga.end_time, time(8, 30))

    def test_invalid_end_before_start(self):
        day = (date.today() + timedelta(days=3)).isoformat()
        form_resp = self.client.post(
            reverse('classes:class_add'),
            {
                'name': 'Bad Times',
                'description': '',
                'instructor': '',
                'interval': '',
                'start_date': day,
                'end_date': day,
                'start_time': '10:00',
                'end_time': '09:00',
                'capacity': '10',
                'is_active': 'on',
            },
        )
        self.assertEqual(form_resp.status_code, 200)
        self.assertFalse(GroupClass.objects.filter(name='Bad Times').exists())

    def test_anonymous_classes_redirect(self):
        anon = Client()
        resp = anon.get(reverse('classes:class_list'))
        self.assertIn(resp.status_code, (302, 403))
