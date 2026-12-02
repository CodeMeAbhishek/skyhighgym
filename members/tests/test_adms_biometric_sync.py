"""ADMS face-template relay (table=BIODATA) and device command results (devicecmd.aspx)."""

from django.test import TestCase, override_settings

from members.models import (
    Device,
    DeviceBioTemplate,
    DeviceCommandLog,
    DeviceCommandQueue,
    Member,
)
from members.utils.device_access import queue_device_command

PIN = '9586212310'
FACE_FIELDS = (
    f'Pin={PIN}\tNo=0\tIndex=0\tValid=1\tDuress=0\tType=9'
    '\tMajorVer=39\tMinorVer=1\tFormat=0\tTmp=QUJDREVGR0hJSktMTU5PUA=='
)
FACE_LINE = f'BIODATA {FACE_FIELDS}'


@override_settings(ADMS_PROXY_SECRET_SHA256='')
class BiodataRelayTests(TestCase):
    def setUp(self):
        self.primary = Device.objects.create(serial_number='NCD8250200429', name='Main Entrance', is_active=True)
        self.secondary = Device.objects.create(serial_number='NCD8250200425', name='Second Entrance', is_active=True)

    def _upload(self, body, sn='NCD8250200429'):
        return self.client.post(
            f'/iclock/cdata.aspx?SN={sn}&table=BIODATA&OpStamp=9999',
            data=body,
            content_type='text/plain',
        )

    def _queued(self, device):
        return list(
            DeviceCommandQueue.objects.filter(device=device).order_by('cmd_id').values_list('cmd_body', flat=True)
        )

    def test_uppercase_table_upload_is_stored(self):
        resp = self._upload(FACE_LINE + '\n')
        self.assertEqual(resp.status_code, 200)
        tpl = DeviceBioTemplate.objects.get(device=self.primary, pin=PIN, bio_type=9)
        self.assertEqual(tpl.raw_line, FACE_FIELDS)

    def test_face_relayed_verbatim_to_other_devices_only(self):
        self._upload(FACE_LINE)
        self.assertIn(f'DATA UPDATE BIODATA {FACE_FIELDS}', self._queued(self.secondary))
        self.assertEqual(self._queued(self.primary), [])

    def test_same_template_uploaded_twice_is_relayed_once(self):
        self._upload(FACE_LINE)
        self._upload(FACE_LINE)
        relays = [c for c in self._queued(self.secondary) if c.startswith('DATA UPDATE BIODATA')]
        self.assertEqual(len(relays), 1)

    def test_known_member_user_record_queued_before_template(self):
        Member.objects.create(reg_no='BIO1', name='Nayan Gupta', phone=f'+91{PIN}')
        self._upload(FACE_LINE)
        queued = self._queued(self.secondary)
        self.assertEqual(len(queued), 2)
        self.assertTrue(queued[0].startswith(f'DATA UPDATE USERINFO PIN={PIN}\tName=Nayan Gupta'))
        self.assertTrue(queued[1].startswith(f'DATA UPDATE BIODATA Pin={PIN}'))

    def test_blocked_member_face_not_relayed(self):
        Member.objects.create(reg_no='BIO2', name='Blocked Person', phone=f'+91{PIN}', is_device_blocked=True)
        self._upload(FACE_LINE)
        self.assertEqual(self._queued(self.secondary), [])

    def test_upload_during_a_reader_query_is_stored_but_not_relayed(self):
        # 'DATA QUERY USERINFO' makes the reader upload every stored face; relaying them would swap
        # both readers' faces and queue thousands of commands (seen live 2026-12-02).
        DeviceCommandQueue.objects.create(
            device=self.primary, cmd_id=1, cmd_body='DATA QUERY USERINFO', status=DeviceCommandQueue.STATUS_SENT,
        )
        self._upload(FACE_LINE)
        self.assertTrue(DeviceBioTemplate.objects.filter(device=self.primary, pin=PIN).exists())
        self.assertEqual(self._queued(self.secondary), [])

    def test_bulk_upload_is_stored_but_not_relayed(self):
        lines = [FACE_LINE.replace(PIN, f'98000000{i:02d}') for i in range(6)]
        self._upload('\n'.join(lines))
        self.assertEqual(DeviceBioTemplate.objects.filter(device=self.primary).count(), 6)
        self.assertEqual(self._queued(self.secondary), [])

    def test_upload_from_unregistered_serial_is_ignored(self):
        # /iclock/ has no auth: an unknown serial must never be able to push faces onto the door readers.
        self._upload(FACE_LINE, sn='FAKE0000001')
        self.assertFalse(DeviceBioTemplate.objects.exists())
        self.assertFalse(DeviceCommandQueue.objects.exists())
        self.assertFalse(Device.objects.filter(serial_number='FAKE0000001').exists())

    def test_unparseable_line_is_ignored(self):
        resp = self._upload('garbage-without-fields')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(DeviceBioTemplate.objects.exists())

    @override_settings(DEVICE_COMMANDS_LIVE=True)
    def test_block_keeps_stored_templates_and_queues_delete(self):
        from members.models import DevicePinUser
        member = Member.objects.create(reg_no='BIO3', name='Nayan Gupta', phone=f'+91{PIN}')
        self._upload(FACE_LINE)
        DevicePinUser.objects.create(device_sn=self.primary.serial_number, pin=PIN, name='Nayan Gupta', device=self.primary)
        queue_device_command(member, action=DeviceCommandLog.ACTION_BLOCK)
        self.assertTrue(DeviceBioTemplate.objects.filter(pin=PIN).exists())
        self.assertFalse(DevicePinUser.objects.filter(pin=PIN).exists())
        deletes = [
            c for c in DeviceCommandQueue.objects.filter(cmd_body__startswith='DATA DELETE USERINFO').values_list('cmd_body', flat=True)
        ]
        self.assertEqual(len(deletes), 2)
        self.assertTrue(all(f'PIN={PIN}' in c for c in deletes))
        member.refresh_from_db()
        self.assertTrue(member.is_device_blocked)

    @override_settings(DEVICE_COMMANDS_LIVE=True)
    def test_unblock_queues_userinfo_and_saved_faces_to_all_devices(self):
        member = Member.objects.create(reg_no='BIO4', name='Nayan Gupta', phone=f'+91{PIN}', is_device_blocked=True)
        self._upload(FACE_LINE)
        DeviceCommandQueue.objects.all().delete()
        queue_device_command(member, action=DeviceCommandLog.ACTION_UNBLOCK)
        for device in (self.primary, self.secondary):
            bodies = self._queued(device)
            self.assertTrue(bodies[0].startswith(f'DATA UPDATE USERINFO PIN={PIN}\tName=Nayan Gupta'))
            bio = [c for c in bodies if c.startswith('DATA UPDATE BIODATA')]
            self.assertEqual(len(bio), 1)
            self.assertIn(f'Pin={PIN}', bio[0])
        member.refresh_from_db()
        self.assertFalse(member.is_device_blocked)

    @override_settings(DEVICE_COMMANDS_LIVE=True)
    def test_unblock_without_templates_queues_userinfo_only(self):
        member = Member.objects.create(reg_no='BIO5', name='No Face', phone='+919800000099', is_device_blocked=True)
        queue_device_command(member, action=DeviceCommandLog.ACTION_UNBLOCK)
        for device in (self.primary, self.secondary):
            bodies = self._queued(device)
            self.assertEqual(len(bodies), 1)
            self.assertTrue(bodies[0].startswith('DATA UPDATE USERINFO PIN=9800000099'))

    @override_settings(DEVICE_COMMANDS_LIVE=True)
    def test_delete_still_forgets_stored_templates(self):
        member = Member.objects.create(reg_no='BIO6', name='Nayan Gupta', phone=f'+91{PIN}')
        self._upload(FACE_LINE)
        queue_device_command(member, action=DeviceCommandLog.ACTION_DELETE)
        self.assertFalse(DeviceBioTemplate.objects.filter(pin=PIN).exists())


@override_settings(ADMS_PROXY_SECRET_SHA256='', DEVICE_COMMANDS_LIVE=True)
class UserPicPushTests(TestCase):
    def setUp(self):
        from members.models import GymProfileSettings
        self.primary = Device.objects.create(serial_number='NCD8250200429', is_active=True)
        self.secondary = Device.objects.create(serial_number='NCD8250200425', is_active=True)
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.save()

    def test_userpic_cmd_body_shape(self):
        from members.utils.device_access import _userpic_cmd_body
        jpeg = b'\xff\xd8\xff\xd9'  # minimal JPEG markers
        body = _userpic_cmd_body('9586212310', jpeg)
        self.assertTrue(body.startswith('DATA UPDATE USERPIC PIN=9586212310\tFileName=9586212310.jpg\t'))
        self.assertIn('Content=', body)

    def test_enroll_queues_userpic_when_photo_present(self):
        from unittest.mock import patch
        from members.utils.device_access import queue_device_command

        member = Member.objects.create(
            reg_no='PIC1', name='Photo Person', phone='+919811155566',
            photo_cloudinary_id='sky-high-gym/members/photos/PIC1_1',
        )
        fake_jpeg = b'\xff\xd8' + (b'\x00' * 800) + b'\xff\xd9'
        with patch('members.utils.device_access.member_userpic_jpeg_bytes', return_value=fake_jpeg):
            queue_device_command(member, action=DeviceCommandLog.ACTION_ENROLL)
        bodies = list(DeviceCommandQueue.objects.order_by('id').values_list('cmd_body', flat=True))
        self.assertTrue(any(b.startswith('DATA UPDATE USERINFO PIN=9811155566') for b in bodies))
        self.assertTrue(any(b.startswith('DATA UPDATE USERPIC PIN=9811155566') for b in bodies))
        self.assertEqual(
            sum(1 for b in bodies if b.startswith('DATA UPDATE USERPIC PIN=9811155566')),
            2,  # both devices
        )


@override_settings(ADMS_PROXY_SECRET_SHA256='', DEVICE_COMMANDS_LIVE=True)
class MemberDeleteViewDeviceCleanupTests(TestCase):
    """Django 5 DeleteView must clean doors in form_valid — view.delete() is never called."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        from members.models import GymProfileSettings

        self.primary = Device.objects.create(serial_number='NCD8250200429', is_active=True)
        self.secondary = Device.objects.create(serial_number='NCD8250200425', is_active=True)
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.auto_remove_on_member_delete = True
        gym.save()
        User = get_user_model()
        self.user = User.objects.create_superuser('deladmin', 'del@example.com', 'pass')
        self.client.force_login(self.user)

    def test_software_delete_queues_reader_delete_and_clears_face(self):
        member = Member.objects.create(reg_no='DEL1', name='Delete Me', phone='+919811122233')
        DeviceBioTemplate.objects.create(
            device=self.primary,
            pin='9811122233',
            bio_type=9,
            bio_index=0,
            raw_line='Pin=9811122233\tNo=0\tIndex=0\tValid=1\tDuress=0\tType=9\tTmp=QQ==',
        )
        resp = self.client.post(f'/members/{member.pk}/delete/')
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(Member.objects.filter(pk=member.pk).exists())
        self.assertFalse(DeviceBioTemplate.objects.filter(pin='9811122233').exists())
        bodies = list(
            DeviceCommandQueue.objects.filter(
                cmd_body='DATA DELETE USERINFO PIN=9811122233',
            ).values_list('device__serial_number', flat=True)
        )
        self.assertCountEqual(bodies, ['NCD8250200429', 'NCD8250200425'])

    def test_model_delete_also_purges_readers(self):
        """Admin/shell Member.delete() must hit the same pre_delete purge."""
        member = Member.objects.create(reg_no='DEL2', name='Shell Delete', phone='+919811122244')
        DeviceBioTemplate.objects.create(
            device=self.primary,
            pin='9811122244',
            bio_type=9,
            bio_index=0,
            raw_line='Pin=9811122244\tNo=0\tIndex=0\tValid=1\tDuress=0\tType=9\tTmp=QQ==',
        )
        member.delete()
        self.assertFalse(DeviceBioTemplate.objects.filter(pin='9811122244').exists())
        self.assertTrue(
            DeviceCommandQueue.objects.filter(
                cmd_body='DATA DELETE USERINFO PIN=9811122244',
            ).exists()
        )


@override_settings(ADMS_PROXY_SECRET_SHA256='')
class DeviceCmdResultTests(TestCase):
    def setUp(self):
        self.device = Device.objects.create(serial_number='NCD8250200429', is_active=True)
        self.entry = DeviceCommandQueue.objects.create(
            device=self.device, cmd_id=751, cmd_body='DATA UPDATE USERINFO PIN=1',
            status=DeviceCommandQueue.STATUS_SENT,
        )

    def _post(self, body):
        # Real devices send results as application/octet-stream (seen in Cloudflare logs).
        return self.client.post(
            '/iclock/devicecmd.aspx?SN=NCD8250200429',
            data=body,
            content_type='application/octet-stream',
        )

    def test_octet_stream_success_marks_ack_with_code(self):
        self._post('ID=751&Return=0&CMD=DATA\n')
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.status, DeviceCommandQueue.STATUS_ACK)
        self.assertEqual(self.entry.return_code, 0)

    def test_negative_return_marks_failed_with_code(self):
        self._post('ID=751&Return=-1004&CMD=DATA')
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.status, DeviceCommandQueue.STATUS_FAILED)
        self.assertEqual(self.entry.return_code, -1004)

    def test_result_after_assumed_upgrades_to_ack(self):
        DeviceCommandQueue.objects.filter(pk=self.entry.pk).update(status=DeviceCommandQueue.STATUS_ASSUMED)
        self._post('ID=751&Return=0&CMD=DATA')
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.status, DeviceCommandQueue.STATUS_ACK)

    def test_multiple_result_lines(self):
        second = DeviceCommandQueue.objects.create(
            device=self.device, cmd_id=752, cmd_body='DATA UPDATE BIODATA Pin=1',
            status=DeviceCommandQueue.STATUS_SENT,
        )
        self._post('ID=751&Return=0&CMD=DATA\nID=752&Return=-1&CMD=DATA\n')
        self.entry.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(self.entry.status, DeviceCommandQueue.STATUS_ACK)
        self.assertEqual(second.status, DeviceCommandQueue.STATUS_FAILED)
        self.assertEqual(second.return_code, -1)
