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
    def test_block_forgets_stored_templates_for_pin(self):
        member = Member.objects.create(reg_no='BIO3', name='Nayan Gupta', phone=f'+91{PIN}')
        self._upload(FACE_LINE)
        self.assertTrue(DeviceBioTemplate.objects.filter(pin=PIN).exists())
        queue_device_command(member, action=DeviceCommandLog.ACTION_BLOCK)
        self.assertFalse(DeviceBioTemplate.objects.filter(pin=PIN).exists())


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
