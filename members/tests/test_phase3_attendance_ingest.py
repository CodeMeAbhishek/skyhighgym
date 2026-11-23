"""Phase 3: AttendanceIngestEvent ledger, source-id / hash dedupe, webhook."""

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.models import (
    AttendanceIngestEvent,
    AttendanceRecord,
    DeviceUserMapping,
    Member,
    MemberMembership,
    PunchLog,
)
from members.utils.punch_ingest import compute_raw_event_hash, ingest_punch


User = get_user_model()


class AttendanceIngestDedupeTests(TestCase):
    def setUp(self):
        self.member = Member.objects.create(
            reg_no='P3A',
            name='Phase3 Member',
            phone='+919811122233',
        )
        DeviceUserMapping.objects.create(
            member=self.member,
            device_user_id='9811122233',
            mapping_source=DeviceUserMapping.SOURCE_MIGRATION,
            is_active=True,
            linked_at=timezone.now(),
        )
        MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=date.today() - timedelta(days=1),
            end_date=date.today() + timedelta(days=30),
        )
        self.when = timezone.now().replace(microsecond=0)

    def test_ingest_creates_event_and_punch(self):
        result = ingest_punch(
            pin='9811122233',
            punched_at=self.when,
            device_sn='SN-P3-1',
            verify_type=15,
            source_event_id='fly-evt-1',
        )
        self.assertTrue(result['created'])
        self.assertTrue(result['mapped'])
        self.assertIsNotNone(result['ingest_event_id'])

        event = AttendanceIngestEvent.objects.get(pk=result['ingest_event_id'])
        self.assertEqual(event.source_event_id, 'fly-evt-1')
        self.assertEqual(event.match_state, AttendanceIngestEvent.MATCH_MAPPED)
        self.assertEqual(event.member_id, self.member.pk)
        expected_hash = compute_raw_event_hash(
            device_sn='SN-P3-1',
            pin='9811122233',
            punched_at=self.when,
            status=0,
            verify_type=15,
        )
        self.assertEqual(event.raw_event_hash, expected_hash)

        punch = PunchLog.objects.get(pk=result['punch_id'])
        self.assertEqual(punch.ingest_event_id, event.pk)
        self.assertEqual(punch.source_event_id, 'fly-evt-1')

        day = timezone.localtime(self.when).date()
        record = AttendanceRecord.objects.get(member=self.member, date=day)
        self.assertEqual(record.status, AttendanceRecord.STATUS_PRESENT)
        self.assertEqual(record.ingest_event_id, event.pk)

    def test_source_event_id_dedupe(self):
        first = ingest_punch(
            pin='9811122233',
            punched_at=self.when,
            device_sn='SN-P3-2',
            source_event_id='fly-dup-1',
        )
        # Different time would normally create a new punch, but same Fly id must win.
        second = ingest_punch(
            pin='9811122233',
            punched_at=self.when + timedelta(seconds=5),
            device_sn='SN-P3-2',
            source_event_id='fly-dup-1',
        )
        self.assertTrue(first['created'])
        self.assertTrue(second['duplicate'])
        self.assertEqual(second['punch_id'], first['punch_id'])
        self.assertEqual(AttendanceIngestEvent.objects.count(), 1)
        self.assertEqual(PunchLog.objects.count(), 1)

    def test_hash_dedupe_without_source_id(self):
        first = ingest_punch(
            pin='9811122233',
            punched_at=self.when,
            device_sn='SN-P3-3',
            verify_type=15,
        )
        second = ingest_punch(
            pin='9811122233',
            punched_at=self.when,
            device_sn='SN-P3-3',
            verify_type=15,
        )
        self.assertTrue(first['created'])
        self.assertTrue(second['duplicate'])
        self.assertEqual(AttendanceIngestEvent.objects.count(), 1)

    def test_unmapped_ingest_event(self):
        result = ingest_punch(
            pin='1000000001',
            punched_at=self.when,
            device_sn='SN-P3-4',
            source_event_id='fly-unmap-1',
        )
        self.assertTrue(result['created'])
        self.assertFalse(result['mapped'])
        event = AttendanceIngestEvent.objects.get(pk=result['ingest_event_id'])
        self.assertEqual(event.match_state, AttendanceIngestEvent.MATCH_UNMAPPED)
        self.assertIsNone(event.member_id)


@override_settings(PUNCH_WEBHOOK_TOKEN='test-token-phase3', SECURE_SSL_REDIRECT=False)
class PunchWebhookPhase3Tests(TestCase):
    def setUp(self):
        self.client = Client()
        self.member = Member.objects.create(
            reg_no='P3W',
            name='Webhook Member',
            phone='+919822233344',
        )
        DeviceUserMapping.objects.create(
            member=self.member,
            device_user_id='9822233344',
            mapping_source=DeviceUserMapping.SOURCE_MIGRATION,
            is_active=True,
            linked_at=timezone.now(),
        )
        MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=date.today() - timedelta(days=1),
            end_date=date.today() + timedelta(days=30),
        )

    def test_webhook_accepts_id_and_is_idempotent(self):
        url = reverse('punch_webhook')
        payload = {
            'id': 'wh-evt-99',
            'pin': '9822233344',
            'punched_at': timezone.now().replace(microsecond=0).isoformat(),
            'device_sn': 'SN-WH-1',
            'verify_type': 15,
        }
        headers = {'HTTP_X_PUNCH_TOKEN': 'test-token-phase3'}
        r1 = self.client.post(
            url,
            data=payload,
            content_type='application/json',
            **headers,
        )
        r2 = self.client.post(
            url,
            data=payload,
            content_type='application/json',
            **headers,
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        body1 = r1.json()
        body2 = r2.json()
        self.assertTrue(body1['results'][0]['created'])
        self.assertTrue(body2['results'][0]['duplicate'])
        self.assertEqual(AttendanceIngestEvent.objects.filter(source_event_id='wh-evt-99').count(), 1)


class UnmappedPunchesNavTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('admin_p3', 'a@b.com', 'pass')
        self.client = Client()
        self.client.force_login(self.user)

    @override_settings(SECURE_SSL_REDIRECT=False)
    def test_unmapped_page_reachable(self):
        resp = self.client.get(reverse('members:unmapped_punches'))
        self.assertEqual(resp.status_code, 200)
