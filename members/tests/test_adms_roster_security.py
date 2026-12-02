"""ADMS proxy secret, reader roster uploads (table=OPERLOG) and staff-only reader actions."""

import hashlib

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from members.models import Device, DeviceCommandQueue, DevicePinUser, GymProfileSettings, Member

User = get_user_model()

SN = 'NCD8250200429'
SECRET_HASH = hashlib.sha256(b's3cret').hexdigest()
USER_LINE = (
    'USER PIN=9586212310\tName=Nayan Gupta\tPri=0\tPasswd=\tCard=\tGrp=1'
    '\tTZ=0000000100000000\tVerify=0\tViceCard='
)


class ProxySecretTests(TestCase):
    def setUp(self):
        Device.objects.create(serial_number=SN, is_active=True)

    @override_settings(ADMS_PROXY_SECRET_SHA256=SECRET_HASH)
    def test_poll_without_secret_is_rejected(self):
        self.assertEqual(self.client.get(f'/iclock/getrequest.aspx?SN={SN}').status_code, 403)

    @override_settings(ADMS_PROXY_SECRET_SHA256=SECRET_HASH)
    def test_poll_with_secret_is_served(self):
        resp = self.client.get(f'/iclock/getrequest.aspx?SN={SN}', HTTP_X_ADMS_PROXY_SECRET='s3cret')
        self.assertEqual(resp.status_code, 200)

    @override_settings(ADMS_PROXY_SECRET_SHA256=SECRET_HASH)
    def test_upload_without_secret_is_rejected_so_device_keeps_its_data(self):
        resp = self.client.post(
            f'/iclock/cdata.aspx?SN={SN}&table=ATTLOG',
            data='9586212310\t2026-12-02 10:00:00\t0\t15\t0\t0',
            content_type='text/plain',
        )
        self.assertEqual(resp.status_code, 403)

    @override_settings(ADMS_PROXY_SECRET_SHA256=SECRET_HASH)
    def test_result_with_wrong_secret_is_rejected(self):
        resp = self.client.post(
            f'/iclock/devicecmd.aspx?SN={SN}', data='ID=1&Return=0&CMD=DATA',
            content_type='application/octet-stream', HTTP_X_ADMS_PROXY_SECRET='wrong',
        )
        self.assertEqual(resp.status_code, 403)

    @override_settings(ADMS_PROXY_SECRET_SHA256='')
    def test_no_secret_configured_keeps_working(self):
        self.assertEqual(self.client.get(f'/iclock/getrequest.aspx?SN={SN}').status_code, 200)

    def test_unauthenticated_trigger_endpoints_are_gone(self):
        self.assertEqual(self.client.post('/iclock/trigger-userinfo/').status_code, 404)
        self.assertEqual(self.client.post('/iclock/trigger-upload/').status_code, 404)


@override_settings(ADMS_PROXY_SECRET_SHA256='')
class OperlogRosterTests(TestCase):
    def setUp(self):
        self.device = Device.objects.create(serial_number=SN, name='Main Entrance', is_active=True)

    def _post(self, body, sn=SN):
        return self.client.post(
            f'/iclock/cdata.aspx?SN={sn}&table=OPERLOG&OpStamp=9999', data=body, content_type='text/plain',
        )

    def test_user_line_upserts_roster_and_matches_member_by_phone(self):
        member = Member.objects.create(reg_no='R1', name='Nayan Gupta', phone='+919586212310')
        resp = self._post(USER_LINE + '\nOPLOG 4\t0\t2026-12-02 10:00:00\t0\t0\t0\t0\n')
        self.assertEqual(resp.status_code, 200)
        row = DevicePinUser.objects.get(device_sn=SN, pin='9586212310')
        self.assertEqual(row.name, 'Nayan Gupta')
        self.assertEqual(row.privilege, 0)
        self.assertEqual(row.device, self.device)
        self.assertEqual(row.matched_member, member)

    def test_reader_access_fields_are_kept_without_password_or_card(self):
        self._post(
            'USER PIN=7\tName=Expired Guy\tPri=0\tPasswd=1234\tCard=99887766\tGrp=1\tTZ=0000000100000000'
            '\tVerify=-1\tViceCard=\tExpires=1\tStartDatetime=2025-01-01 00:00:00\tEndDatetime=2025-06-30 23:59:59'
        )
        row = DevicePinUser.objects.get(device_sn=SN, pin='7')
        self.assertEqual(row.device_fields['expires'], '1')
        self.assertEqual(row.device_fields['enddatetime'], '2025-06-30 23:59:59')
        self.assertEqual(row.device_fields['grp'], '1')
        self.assertNotIn('passwd', row.device_fields)
        self.assertNotIn('card', row.device_fields)

    def test_admin_privilege_is_recorded(self):
        self._post('USER PIN=1\tName=Owner\tPri=14\tPasswd=\tCard=\tGrp=1')
        self.assertEqual(DevicePinUser.objects.get(device_sn=SN, pin='1').privilege, 14)

    def test_upload_from_unregistered_serial_is_ignored(self):
        self._post(USER_LINE, sn='FAKE0000001')
        self.assertFalse(DevicePinUser.objects.exists())


class StaffReaderActionTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('owner', password='pw', is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.device = Device.objects.create(serial_number=SN, name='Main Entrance', is_active=True)
        Device.objects.create(serial_number='NCD8250200425', name='Second Entrance', is_active=True)
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.save()

    def _bodies(self, device=None):
        return list(
            DeviceCommandQueue.objects.filter(device=device or self.device).order_by('cmd_id')
            .values_list('cmd_body', flat=True)
        )

    def test_roster_refresh_queues_user_query_and_clears_old_roster(self):
        DevicePinUser.objects.create(device=self.device, device_sn=SN, pin='999', name='Stale')
        resp = self.client.post(reverse('members:device_roster_refresh', args=[self.device.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self._bodies(), ['DATA QUERY USERINFO'])
        self.assertFalse(DevicePinUser.objects.filter(device_sn=SN).exists())

    def test_resend_punches_queues_windowed_attlog_query(self):
        resp = self.client.post(reverse('members:device_resend_punches', args=[self.device.pk]))
        self.assertEqual(resp.status_code, 302)
        [body] = self._bodies()
        self.assertRegex(
            body,
            r'^DATA QUERY ATTLOG StartTime=\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\tEndTime=\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$',
        )

    def test_sync_device_names_queues_user_query_on_every_reader(self):
        resp = self.client.post(reverse('members:sync_device_names'))
        self.assertEqual(resp.status_code, 302)
        for device in Device.objects.all():
            self.assertEqual(self._bodies(device), ['DATA QUERY USERINFO'])
            self.assertEqual(device.pending_command, '')

    def test_reader_pages_render_new_actions_and_labels(self):
        DevicePinUser.objects.create(device=self.device, device_sn=SN, pin='1', name='Owner', privilege=14)
        roster = self.client.get(reverse('members:device_roster', args=[self.device.pk]))
        self.assertContains(roster, 'Refresh from reader')
        self.assertContains(roster, 'Push missing members')
        self.assertContains(roster, 'Admin')
        self.assertContains(self.client.get(reverse('members:device_list')), 'Re-send punches')
        member = Member.objects.create(reg_no='R9', name='Not Synced', phone='+919800000009')
        page = self.client.get(reverse('members:member_biometric', args=[member.pk]))
        self.assertContains(page, "is not in any reader's last user list")

    def test_non_staff_cannot_refresh_roster(self):
        self.client.force_login(User.objects.create_user('frontdesk', password='pw'))
        resp = self.client.post(reverse('members:device_roster_refresh', args=[self.device.pk]))
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(DeviceCommandQueue.objects.exists())

    @override_settings(DEVICE_COMMANDS_LIVE=True)
    def test_push_all_refuses_without_a_roster(self):
        Member.objects.create(reg_no='R2', name='Anyone', phone='+919800000001')
        resp = self.client.post(reverse('members:device_push_all', args=[self.device.pk]))
        self.assertEqual(resp.status_code, 409)
        self.assertFalse(DeviceCommandQueue.objects.exists())

    @override_settings(DEVICE_COMMANDS_LIVE=True)
    def test_push_all_only_pushes_members_missing_from_reader(self):
        Member.objects.create(reg_no='R3', name='On Reader', phone='+919800000002')
        Member.objects.create(reg_no='R4', name='Missing', phone='+919800000003')
        Member.objects.create(reg_no='R5', name='Blocked', phone='+919800000004', is_device_blocked=True)
        DevicePinUser.objects.create(device=self.device, device_sn=SN, pin='9800000002', name='On Reader')
        resp = self.client.post(reverse('members:device_push_all', args=[self.device.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['queued'], 1)
        [body] = self._bodies()
        self.assertTrue(body.startswith('DATA UPDATE USERINFO PIN=9800000003\tName=Missing'))

    @override_settings(DEVICE_COMMANDS_LIVE=True)
    def test_push_all_is_capped_per_click(self):
        DevicePinUser.objects.create(device=self.device, device_sn=SN, pin='1', name='Owner')
        for i in range(60):
            Member.objects.create(reg_no=f'C{i}', name=f'M{i}', phone=f'+9198000001{i:02d}')
        resp = self.client.post(reverse('members:device_push_all', args=[self.device.pk]))
        self.assertEqual(resp.json()['queued'], 50)
        self.assertEqual(resp.json()['remaining'], 10)
