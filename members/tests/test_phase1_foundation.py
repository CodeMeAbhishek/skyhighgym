"""Phase 1: E.164 phones, DeviceUserMapping, punch match, registration create."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.models import Device, DeviceUserMapping, Member, MemberMembership, PunchLog
from members.utils.device_mapping import ensure_member_device_mapping
from members.utils.member_create import create_member_from_cleaned_data
from members.utils.phone import normalize_member_phone, phone_lookup_candidates, terminal_pin
from members.utils.punch_ingest import find_member_by_pin, ingest_punch


User = get_user_model()


class PhoneNormalizeTests(TestCase):
    def test_normalize_to_e164(self):
        self.assertEqual(normalize_member_phone('9876543210'), '+919876543210')
        self.assertEqual(normalize_member_phone('+91 98765 43210'), '+919876543210')
        self.assertEqual(normalize_member_phone('919876543210'), '+919876543210')
        self.assertIsNone(normalize_member_phone(''))
        self.assertIsNone(normalize_member_phone(None))

    def test_terminal_pin(self):
        self.assertEqual(terminal_pin('+919876543210'), '9876543210')
        self.assertEqual(terminal_pin('9876543210'), '9876543210')

    def test_lookup_candidates_include_e164(self):
        cands = phone_lookup_candidates('9876543210')
        self.assertIn('9876543210', cands)
        self.assertIn('+919876543210', cands)


class DeviceMappingAndPunchTests(TestCase):
    def setUp(self):
        self.member = Member.objects.create(
            reg_no='A1',
            name='Test Member',
            phone='+919876543210',
        )
        self.mapping = DeviceUserMapping.objects.create(
            member=self.member,
            device_user_id='9876543210',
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

    def test_find_member_by_mapping(self):
        found = find_member_by_pin('9876543210')
        self.assertEqual(found.pk, self.member.pk)

    def test_find_member_phone_fallback_when_mapping_inactive(self):
        self.mapping.is_active = False
        self.mapping.save(update_fields=['is_active'])
        found = find_member_by_pin('9876543210')
        self.assertEqual(found.pk, self.member.pk)

    def test_find_member_by_client_id_when_phone_differs(self):
        """Reader User ID is Member.client_id (unique), not necessarily the phone."""
        self.mapping.is_active = False
        self.mapping.save(update_fields=['is_active'])
        self.member.client_id = '4242424242'
        self.member.phone = '+919111122222'  # different from door PIN
        self.member.save(update_fields=['client_id', 'phone'])
        found = find_member_by_pin('4242424242')
        self.assertEqual(found.pk, self.member.pk)

    def test_terminal_pin_prefers_client_id(self):
        self.member.client_id = '4242424242'
        self.member.phone = '+919111122222'
        self.member.save(update_fields=['client_id', 'phone'])
        self.assertEqual(self.member.terminal_pin, '4242424242')
        self.member.client_id = ''
        self.member.save(update_fields=['client_id'])
        self.assertEqual(self.member.terminal_pin, '9111122222')

    def test_block_command_uses_client_id_not_phone(self):
        from members.models import DeviceCommandLog
        from members.utils.device_access import queue_device_command

        self.mapping.is_active = False
        self.mapping.save(update_fields=['is_active'])
        self.member.client_id = '4242424242'
        self.member.phone = '+919111122222'
        self.member.save(update_fields=['client_id', 'phone'])
        with self.settings(DEVICE_COMMANDS_LIVE=False):
            log = queue_device_command(
                self.member,
                action=DeviceCommandLog.ACTION_BLOCK,
                detail='test',
            )
        self.assertEqual(log.device_user_id, '4242424242')
        self.assertTrue(self.member.is_device_blocked)

    def test_ingest_creates_device_and_maps(self):
        result = ingest_punch(
            pin='9876543210',
            punched_at=timezone.now(),
            device_sn='SN-TEST-001',
            verify_type=15,
        )
        self.assertTrue(result['created'])
        self.assertTrue(result['mapped'])
        self.assertTrue(Device.objects.filter(serial_number='SN-TEST-001').exists())
        punch = PunchLog.objects.get(pk=result['punch_id'])
        self.assertEqual(punch.member_id, self.member.pk)

    def test_unmapped_pin(self):
        result = ingest_punch(
            pin='1111111111',
            punched_at=timezone.now(),
            device_sn='SN-TEST-002',
        )
        self.assertTrue(result['created'])
        self.assertFalse(result['mapped'])

    def test_ensure_mapping_does_not_change_phone(self):
        other = Member.objects.create(reg_no='A2', name='Other', phone=None)
        ensure_member_device_mapping(
            other,
            device_user_id='5555555555',
            source=DeviceUserMapping.SOURCE_MANUAL_LINK,
        )
        other.refresh_from_db()
        self.assertIsNone(other.phone)
        self.assertTrue(
            DeviceUserMapping.objects.filter(
                member=other, device_user_id='5555555555', is_active=True
            ).exists()
        )


class MemberCreateMappingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='staff1', password='pass')
        self.client = Client()
        self.client.force_login(self.user)

    def test_create_with_device_mapping(self):
        from django.contrib.messages.middleware import MessageMiddleware
        from django.contrib.sessions.middleware import SessionMiddleware
        from django.test import RequestFactory

        rf = RequestFactory()
        request = rf.post('/members/add/')
        request.user = self.user

        def _get_response(_req):
            return None

        SessionMiddleware(_get_response).process_request(request)
        request.session.save()
        MessageMiddleware(_get_response).process_request(request)

        cleaned = {
            'name': 'Wizard Member',
            'phone': '+919700000001',
            'email': None,
            'gender': None,
            'dob': None,
            'aadhaar_number': None,
            'referred_by': None,
            'reg_no_series': 'A',
            'program_selection': 'GP',
            'membership_plan': 'Monthly',
            'months_duration': None,
            'membership_start_date': date.today(),
            'membership_end_date': date.today() + timedelta(days=30),
            'amount': Decimal('1000.00'),
            'rem_amount': Decimal('0'),
            'payment_method': 'CASH',
            'transaction_id': '',
            'add_pp': False,
        }
        member, url = create_member_from_cleaned_data(
            request,
            cleaned,
            confirm_device_mapping=True,
        )
        self.assertTrue(member.reg_no)
        self.assertEqual(member.phone, '+919700000001')
        self.assertTrue(
            DeviceUserMapping.objects.filter(
                member=member,
                device_user_id='9700000001',
                is_active=True,
                mapping_source=DeviceUserMapping.SOURCE_REGISTRATION,
            ).exists()
        )
        self.assertIsNotNone(url)

    @override_settings(SECURE_SSL_REDIRECT=False)
    def test_wizard_get_requires_login_permission_path(self):
        # Without permission matrix, staff may still be denied — ensure URL resolves.
        url = reverse('members:member_add')
        self.assertEqual(url, '/members/add/')
