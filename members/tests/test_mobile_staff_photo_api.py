"""Staff mobile API — staff directory and staff profile photos."""

from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from members.enhanced_permissions import (
    _JOB_ROLE_PERMISSIONS,
    assign_role_for_employee,
    force_sync_job_role_permissions,
    seed_job_role_roles,
)
from members.models import Employee, GymProfileSettings, Role, UserRole

User = get_user_model()


def _jpeg_upload(name='staff.jpg'):
    buf = BytesIO()
    Image.new('RGB', (120, 120), color=(40, 80, 200)).save(buf, format='JPEG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/jpeg')


@override_settings(
    SECURE_SSL_REDIRECT=False,
    MEMBER_PHOTOS_ENABLED=True,
    CLOUDINARY_CLOUD_NAME='test',
    CLOUDINARY_API_KEY='key',
    CLOUDINARY_API_SECRET='secret',
    DEVICE_COMMANDS_LIVE=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    SMS_LIVE=False,
)
class MobileStaffPhotoApiTests(TestCase):
    def setUp(self):
        seed_job_role_roles()
        force_sync_job_role_permissions(tuple(_JOB_ROLE_PERMISSIONS.keys()))

        self.owner = User.objects.create_superuser(
            'staff_owner', 'staff_owner@example.com', 'ownerpass'
        )
        gym_owner = Role.objects.get(name='Gym Owner')
        UserRole.objects.get_or_create(
            user=self.owner, role=gym_owner, defaults={'is_active': True}
        )

        self.staff = User.objects.create_user(
            username='staff_desk',
            email='staff_desk@example.com',
            password='9876543210',
            is_staff=True,
        )
        self.desk = Employee.objects.create(
            name='Desk Staff',
            phone='+919876543210',
            email='staff_desk@example.com',
            job_roles=[Employee.JOB_FRONT_DESK],
            is_active=True,
            user=self.staff,
        )
        assign_role_for_employee(self.desk)

        self.trainer = Employee.objects.create(
            name='Priya Trainer',
            phone='+919811122233',
            email='priya.trainer@example.com',
            job_roles=[Employee.JOB_PERSONAL_TRAINER],
            is_active=True,
        )

        self.denied = User.objects.create_user(
            username='staff_denied',
            email='staff_denied@example.com',
            password='1111111111',
            is_staff=True,
        )
        self.denied_emp = Employee.objects.create(
            name='No Staff Rights',
            phone='+919111111111',
            email='staff_denied@example.com',
            job_roles=[Employee.JOB_HOUSEKEEPING],
            is_active=True,
            user=self.denied,
        )
        assign_role_for_employee(self.denied_emp)

        profile = GymProfileSettings.load()
        profile.allow_edit_member_profile = True
        profile.allow_push_fingerprint = True
        profile.save()

        self.client = Client()

    def _login(self, email='staff_desk@example.com', password='9876543210'):
        return self.client.post(
            reverse('mobile_api:login'),
            data='{"email":"%s","password":"%s"}' % (email, password),
            content_type='application/json',
        )

    def _auth(self, token):
        return {'HTTP_AUTHORIZATION': f'Bearer {token}'}

    def test_login_reports_staff_access(self):
        data = self._login().json()
        self.assertTrue(data['user']['can_view_staff'])
        self.assertTrue(data['user']['can_edit_staff_photo'])

    def test_staff_directory_lists_employees(self):
        token = self._login().json()['token']
        resp = self.client.get(
            reverse('mobile_api:staff_search'),
            {'page_size': 25},
            **self._auth(token),
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertTrue(data['ok'])
        names = [row['name'] for row in data['results']]
        self.assertIn('Priya Trainer', names)
        self.assertIn('Desk Staff', names)
        priya = next(row for row in data['results'] if row['name'] == 'Priya Trainer')
        self.assertEqual(priya['kind'], 'staff')
        self.assertIn('Personal Trainer', priya['role'])
        self.assertIn('photo_url', priya)
        self.assertIn('photo_version', priya)

    def test_staff_search_by_name_and_phone(self):
        token = self._login().json()['token']
        by_name = self.client.get(
            reverse('mobile_api:staff_search'),
            {'q': 'Priya'},
            **self._auth(token),
        )
        self.assertEqual(by_name.status_code, 200)
        self.assertEqual([r['name'] for r in by_name.json()['results']], ['Priya Trainer'])

        by_phone = self.client.get(
            reverse('mobile_api:staff_search'),
            {'q': '9811122233'},
            **self._auth(token),
        )
        self.assertEqual(by_phone.status_code, 200)
        self.assertTrue(any(r['name'] == 'Priya Trainer' for r in by_phone.json()['results']))

    def test_staff_list_visible_without_employee_view(self):
        token = self._login('staff_denied@example.com', '1111111111').json()['token']
        resp = self.client.get(reverse('mobile_api:staff_search'), **self._auth(token))
        self.assertEqual(resp.status_code, 200, resp.content)
        names = [row['name'] for row in resp.json()['results']]
        self.assertIn('Priya Trainer', names)
        self.assertIn('Desk Staff', names)

    def test_staff_list_requires_login(self):
        resp = self.client.get(reverse('mobile_api:staff_search'))
        self.assertEqual(resp.status_code, 401)

    def test_staff_detail(self):
        token = self._login().json()['token']
        resp = self.client.get(
            reverse('mobile_api:staff_detail', kwargs={'pk': self.trainer.pk}),
            **self._auth(token),
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['staff']['name'], 'Priya Trainer')

    @patch('members.utils.device_access.push_employee_userpic', return_value=2)
    @patch('members.utils.employee_photos.save_employee_photo', return_value=(True, None))
    @patch('members.utils.member_photos.cloudinary_configured', return_value=True)
    @patch('members.utils.employee_photos.employee_photo_display_url', return_value='https://res.example/s.jpg')
    def test_staff_photo_upload_saves_and_queues_userpic(self, _url, _cfg, mock_save, mock_userpic):
        token = self._login().json()['token']
        resp = self.client.post(
            reverse('mobile_api:staff_photo', kwargs={'pk': self.trainer.pk}),
            {'photo': _jpeg_upload()},
            **self._auth(token),
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['userpic_queued'], 2)
        mock_save.assert_called_once()
        mock_userpic.assert_called_once()

    def test_staff_photo_missing_file(self):
        token = self._login().json()['token']
        with patch('members.utils.member_photos.cloudinary_configured', return_value=True):
            resp = self.client.post(
                reverse('mobile_api:staff_photo', kwargs={'pk': self.trainer.pk}),
                {},
                **self._auth(token),
            )
        self.assertEqual(resp.status_code, 400)
