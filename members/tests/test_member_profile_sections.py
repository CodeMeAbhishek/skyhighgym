"""Member profile rail sections: one URL per GymOWl rail item (screen 45 parity)."""

import shutil
import tempfile
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.models import (
    AttendanceRecord,
    Member,
    MemberDocument,
    MemberFollowUp,
    MemberMembership,
    MemberNote,
    PaymentHistory,
)

User = get_user_model()

SECTIONS = {
    'follow-ups': 'Follow Ups',
    'payments': 'Payments History',
    'report-card': 'Report Card',
    'workout': 'Workout Plan',
    'diet': 'Diet Plan',
    'documents': 'Documents',
    'attendance': 'Attendance History',
    'biometric': 'Biometric',
    'notes': 'Notes',
}


def section_url(member, section):
    return reverse('members:member_profile_section', kwargs={'pk': member.pk, 'section': section})


@override_settings(SECURE_SSL_REDIRECT=False)
class ProfileSectionTestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('sec_owner', 'sec@test.com', 'pass')
        self.client = Client()
        self.client.force_login(self.user)
        self.member = Member.objects.create(reg_no='PS1', name='Section Member', phone='+919900022233')


class SectionRoutingTests(ProfileSectionTestBase):
    def test_each_section_renders_in_shell_with_title_and_active_rail(self):
        for slug, title in SECTIONS.items():
            with self.subTest(section=slug):
                resp = self.client.get(section_url(self.member, slug))
                self.assertEqual(resp.status_code, 200)
                html = resp.content.decode()
                self.assertIn(f'<h1 class="member-profile-title" id="profileSectionTitle">{title}</h1>', html)
                self.assertIn(f'data-rail-section="{slug}" aria-current="page"', html)
                self.assertIn('member-personal-cells', html)

    def test_unknown_section_404(self):
        self.assertEqual(self.client.get(section_url(self.member, 'nope')).status_code, 404)

    def test_memberships_is_default_and_rail_uses_real_urls(self):
        html = self.client.get(reverse('members:member_detail', kwargs={'pk': self.member.pk})).content.decode()
        self.assertIn('<h1 class="member-profile-title" id="profileSectionTitle">Memberships</h1>', html)
        self.assertIn('data-rail-section="memberships" aria-current="page"', html)
        for slug in SECTIONS:
            self.assertIn(f'href="{section_url(self.member, slug)}"', html)
        self.assertNotIn('Health Assessment', html)

    def test_profile_pages_hide_app_sidebar_as_drawer(self):
        html = self.client.get(section_url(self.member, 'notes')).content.decode()
        self.assertIn('sidebar-drawer-mode', html)


class PaymentsSectionTests(ProfileSectionTestBase):
    def test_gymowl_payment_columns_and_values(self):
        PaymentHistory.objects.create(
            member=self.member, payment_date=date(2026, 12, 1), amount=Decimal('3000'),
            rem_amount=Decimal('500'), discount_amount=Decimal('150'), payment_type='GYM',
            payment_method='CASH', invoice_number='SHGF/2026-27/9', rem_amount_due_date=date(2026, 12, 10),
        )
        html = self.client.get(section_url(self.member, 'payments')).content.decode()
        for col in ['Invoice No', 'Invoice Date', 'Total', 'Discount', 'Paid', 'Balance', 'Due Date', 'Plan Type', 'Status']:
            self.assertIn(f'>{col}</th>', html)
        self.assertIn('SHGF/2026-27/9', html)
        self.assertIn('₹3500.00', html)  # total = paid + balance
        self.assertIn('PARTIAL', html)
        self.assertIn('Collect dues ₹500', html)
        # Rail CTA on memberships view too
        memberships = self.client.get(
            reverse('members:member_detail', kwargs={'pk': self.member.pk})
        ).content.decode()
        self.assertIn('Collect dues ₹500', memberships)


class NotesSectionTests(ProfileSectionTestBase):
    def test_add_note_and_list(self):
        resp = self.client.post(
            reverse('members:member_note_add', kwargs={'pk': self.member.pk}),
            {'remark': 'Prefers morning slot'},
        )
        self.assertRedirects(resp, section_url(self.member, 'notes'), fetch_redirect_response=False)
        note = MemberNote.objects.get(member=self.member)
        self.assertEqual(note.created_by, self.user)
        html = self.client.get(section_url(self.member, 'notes')).content.decode()
        for col in ['ID', 'Remark', 'Created At']:
            self.assertIn(f'>{col}</th>', html)
        self.assertIn('Prefers morning slot', html)

    def test_blank_note_rejected(self):
        self.client.post(reverse('members:member_note_add', kwargs={'pk': self.member.pk}), {'remark': '  '})
        self.assertFalse(MemberNote.objects.exists())


class FollowUpSectionTests(ProfileSectionTestBase):
    def test_add_follow_up_lists_gymowl_columns(self):
        resp = self.client.post(
            reverse('members:member_followup_add', kwargs={'pk': self.member.pk}),
            {'kind': 'renewal', 'scheduled_on': '2026-12-05T10:00', 'remarks': 'Call about renewal'},
        )
        self.assertRedirects(resp, section_url(self.member, 'follow-ups'), fetch_redirect_response=False)
        fu = MemberFollowUp.objects.get(member=self.member)
        self.assertEqual(fu.status, MemberFollowUp.STATUS_PENDING)
        html = self.client.get(section_url(self.member, 'follow-ups')).content.decode()
        for col in ['Follow Up ID', 'Schedule by', 'Membership Type', 'Schedule on', 'Assigned Trainer', 'Status']:
            self.assertIn(f'>{col}</th>', html)
        self.assertIn('Call about renewal', html)

    def test_mark_done(self):
        fu = MemberFollowUp.objects.create(
            member=self.member, kind='general', scheduled_on='2026-12-05T10:00Z', created_by=self.user,
        )
        self.client.post(reverse('members:member_followup_done', kwargs={'pk': self.member.pk, 'fu_pk': fu.pk}))
        fu.refresh_from_db()
        self.assertEqual(fu.status, MemberFollowUp.STATUS_DONE)
        self.assertIsNotNone(fu.completed_at)

    def test_crm_synthetic_response_is_persisted_per_member(self):
        resp = self.client.post(reverse('crm:synthetic_follow_up_response'), {
            'kind': 'renewal', 'member_id': self.member.pk,
            'customer_response': 'Will renew next week', 'customer_remarks': 'Asked for discount',
            'convertibility': 'HOT', 'mark_done': 'on',
        })
        self.assertEqual(resp.status_code, 302)
        fu = MemberFollowUp.objects.get(member=self.member)
        self.assertEqual(fu.kind, 'renewal')
        self.assertEqual(fu.status, MemberFollowUp.STATUS_DONE)
        self.assertIn('Will renew next week', fu.response)


class DocumentSectionTests(ProfileSectionTestBase):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)

    def test_slots_and_local_upload_when_no_cloudinary(self):
        html = self.client.get(section_url(self.member, 'documents')).content.decode()
        self.assertIn('Aadhar Card', html)
        self.assertIn('Covid Vaccination', html)
        with self.settings(MEDIA_ROOT=self.media, MEMBER_PHOTOS_ENABLED=False):
            resp = self.client.post(
                reverse('members:member_document_upload', kwargs={'pk': self.member.pk}),
                {'doc_type': 'aadhaar', 'file': SimpleUploadedFile('aadhar.pdf', b'%PDF-1.4 test', content_type='application/pdf')},
            )
        self.assertRedirects(resp, section_url(self.member, 'documents'), fetch_redirect_response=False)
        doc = MemberDocument.objects.get(member=self.member, doc_type='aadhaar')
        self.assertEqual(doc.filename, 'aadhar.pdf')

    def test_rejects_disallowed_extension(self):
        with self.settings(MEDIA_ROOT=self.media):
            self.client.post(
                reverse('members:member_document_upload', kwargs={'pk': self.member.pk}),
                {'doc_type': 'aadhaar', 'file': SimpleUploadedFile('x.exe', b'MZ', content_type='application/octet-stream')},
            )
        self.assertFalse(MemberDocument.objects.exists())


class AttendanceSectionTests(ProfileSectionTestBase):
    def test_month_calendar_present_absent_counts(self):
        today = date.today()
        start = today.replace(day=1)
        MemberMembership.objects.create(
            member=self.member, start_date=start, end_date=start + timedelta(days=60), plan='Monthly',
        )
        AttendanceRecord.objects.create(member=self.member, date=start, status=AttendanceRecord.STATUS_PRESENT)
        html = self.client.get(
            section_url(self.member, 'attendance') + f'?month={today.month}&year={today.year}'
        ).content.decode()
        days_so_far = (today - start).days + 1
        self.assertIn('Present Days (1)', html)
        self.assertIn(f'Absent Days ({days_so_far - 1})', html)
        self.assertIn('name="month"', html)
        self.assertIn('name="year"', html)
