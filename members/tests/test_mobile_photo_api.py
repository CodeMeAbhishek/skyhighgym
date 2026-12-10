"""Staff mobile API — login token, search, Cloudinary photo + USERPIC."""

from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from members.enhanced_permissions import (
    _JOB_ROLE_PERMISSIONS,
    assign_role_for_employee,
    force_sync_job_role_permissions,
    seed_job_role_roles,
)
from members.models import (
    Employee,
    GymProfileSettings,
    Member,
    MemberMembership,
    MembershipPackage,
    MobileStaffToken,
    Role,
    UserRole,
)

User = get_user_model()


def _jpeg_upload(name='face.jpg'):
    buf = BytesIO()
    Image.new('RGB', (120, 120), color=(200, 80, 40)).save(buf, format='JPEG')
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
class MobilePhotoApiTests(TestCase):
    def setUp(self):
        seed_job_role_roles()
        force_sync_job_role_permissions(tuple(_JOB_ROLE_PERMISSIONS.keys()))

        self.owner = User.objects.create_superuser(
            'mob_owner', 'mob_owner@example.com', 'ownerpass'
        )
        gym_owner = Role.objects.get(name='Gym Owner')
        UserRole.objects.get_or_create(
            user=self.owner, role=gym_owner, defaults={'is_active': True}
        )

        self.staff = User.objects.create_user(
            username='mob_staff',
            email='mob_staff@example.com',
            password='9876543210',
            is_staff=True,
        )
        self.emp = Employee.objects.create(
            name='Mob Staff',
            phone='+919876543210',
            email='mob_staff@example.com',
            job_roles=[Employee.JOB_FRONT_DESK],
            is_active=True,
            user=self.staff,
        )
        assign_role_for_employee(self.emp)
        if hasattr(self.staff, '_vfg_perm_cache'):
            del self.staff._vfg_perm_cache

        self.denied = User.objects.create_user(
            username='mob_denied',
            email='mob_denied@example.com',
            password='1111111111',
            is_staff=True,
        )
        self.denied_emp = Employee.objects.create(
            name='No Photo Rights',
            phone='+919111111111',
            email='mob_denied@example.com',
            job_roles=[Employee.JOB_HOUSEKEEPING],
            is_active=True,
            user=self.denied,
        )
        assign_role_for_employee(self.denied_emp)
        if hasattr(self.denied, '_vfg_perm_cache'):
            del self.denied._vfg_perm_cache

        self.profile = GymProfileSettings.load()
        self.profile.allow_edit_member_profile = True
        self.profile.allow_push_fingerprint = True
        self.profile.accent_color = '#E53935'
        self.profile.save()

        today = timezone.localdate()
        self.pkg = MembershipPackage.objects.create(
            name='Mob Gold',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=Decimal('1000'),
            rack_rate=Decimal('1000'),
            is_active=True,
        )
        self.member = Member.objects.create(
            name='Nayan Mobile',
            phone='+919900001234',
            client_id='9900001234',
            reg_no='MOB001',
            email='nayan.mobile@example.com',
        )
        MemberMembership.objects.create(
            member=self.member,
            package=self.pkg,
            plan='Monthly',
            start_date=today - timedelta(days=5),
            end_date=today + timedelta(days=25),
            status=MemberMembership.STATUS_ACTIVE,
        )

        self.client = Client()

    def _login(self, email='mob_staff@example.com', password='9876543210'):
        resp = self.client.post(
            reverse('mobile_api:login'),
            data='{"email":"%s","password":"%s"}' % (email, password),
            content_type='application/json',
        )
        return resp

    def _auth_headers(self, token: str):
        return {'HTTP_AUTHORIZATION': f'Bearer {token}'}

    def test_login_success_returns_token(self):
        resp = self._login()
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data['ok'])
        self.assertTrue(data['token'])
        self.assertTrue(data['user']['can_view_members'])
        self.assertTrue(data['user']['can_edit_member_photo'])
        self.assertEqual(MobileStaffToken.objects.filter(user=self.staff, revoked_at__isnull=True).count(), 1)

    def test_login_invalid_password(self):
        resp = self._login(password='wrong')
        self.assertEqual(resp.status_code, 401)
        self.assertFalse(resp.json()['ok'])

    def test_login_inactive_employee_rejected(self):
        self.emp.is_active = False
        self.emp.save(update_fields=['is_active'])
        resp = self._login()
        self.assertEqual(resp.status_code, 401)

    def test_me_requires_auth(self):
        resp = self.client.get(reverse('mobile_api:me'))
        self.assertEqual(resp.status_code, 401)

    def test_me_and_logout(self):
        token = self._login().json()['token']
        resp = self.client.get(reverse('mobile_api:me'), **self._auth_headers(token))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['photos_enabled'])
        self.assertEqual(resp.json()['brand']['accent_color'], '#E53935')

        out = self.client.post(reverse('mobile_api:logout'), **self._auth_headers(token))
        self.assertEqual(out.status_code, 200)
        again = self.client.get(reverse('mobile_api:me'), **self._auth_headers(token))
        self.assertEqual(again.status_code, 401)

    def test_search_min_length_and_hit(self):
        token = self._login().json()['token']
        # Short q still browses the directory (paginated home list).
        browse = self.client.get(
            reverse('mobile_api:member_search'),
            {'q': 'N', 'page_size': 10},
            **self._auth_headers(token),
        )
        self.assertEqual(browse.status_code, 200)
        self.assertGreaterEqual(browse.json()['total'], 1)
        self.assertTrue(any(r['reg_no'] == 'MOB001' for r in browse.json()['results']))

        hit = self.client.get(
            reverse('mobile_api:member_search'),
            {'q': 'Nayan'},
            **self._auth_headers(token),
        )
        self.assertEqual(hit.status_code, 200)
        results = hit.json()['results']
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['reg_no'], 'MOB001')
        self.assertIn('photo_url', results[0])
        self.assertIn('photo_version', results[0])

    @patch('members.utils.member_photos._configure_cloudinary')
    @patch('members.utils.member_photos.cloudinary_configured', return_value=True)
    @patch('members.utils.member_photos.member_photos_enabled', return_value=True)
    def test_photo_url_cache_bust_when_photo_present(self, *_mocks):
        import cloudinary

        cloudinary.config(cloud_name='demo', api_key='1', api_secret='test-secret')
        self.member.photo_cloudinary_id = 'sky-high-gym/members/photos/MOB001_test'
        self.member.photo_version = 4
        self.member.save(update_fields=['photo_cloudinary_id', 'photo_version'])

        token = self._login().json()['token']
        detail = self.client.get(
            reverse('mobile_api:member_detail', kwargs={'pk': self.member.pk}),
            **self._auth_headers(token),
        )
        self.assertEqual(detail.status_code, 200)
        member = detail.json()['member']
        self.assertEqual(member['photo_version'], 4)
        self.assertIn('/v4/', member['photo_url'])
        self.assertNotIn('?v=', member['photo_url'])

    def test_member_list_pagination(self):
        token = self._login().json()['token']
        Member.objects.create(
            name='Second Mobile',
            phone='+919900001235',
            client_id='9900001235',
            reg_no='MOB002',
        )
        page1 = self.client.get(
            reverse('mobile_api:member_search'),
            {'page': 1, 'page_size': 1},
            **self._auth_headers(token),
        )
        self.assertEqual(page1.status_code, 200)
        data = page1.json()
        self.assertEqual(len(data['results']), 1)
        self.assertTrue(data['has_more'])
        self.assertGreaterEqual(data['total'], 2)

    def test_search_forbidden_without_view(self):
        token = self._login('mob_denied@example.com', '1111111111').json()['token']
        # Housekeeping typically has no Member.view — if seed grants view, skip assert
        from members.enhanced_permissions import has_model_permission

        if has_model_permission(self.denied, 'Member', 'view'):
            self.skipTest('Housekeeping has Member.view in this seed')
        resp = self.client.get(
            reverse('mobile_api:member_search'),
            {'q': 'Nayan'},
            **self._auth_headers(token),
        )
        self.assertEqual(resp.status_code, 403)

    def test_member_detail(self):
        token = self._login().json()['token']
        resp = self.client.get(
            reverse('mobile_api:member_detail', kwargs={'pk': self.member.pk}),
            **self._auth_headers(token),
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['member']['name'], 'Nayan Mobile')

    @patch('members.utils.device_access.push_member_userpic', return_value=2)
    @patch('members.utils.member_photos.save_member_photo_from_upload')
    @patch('members.utils.member_photos.cloudinary_configured', return_value=True)
    @patch('members.utils.member_photos.member_photos_enabled', return_value=True)
    @patch('members.utils.member_photos.member_photo_display_url', return_value='https://res.example/p.jpg')
    def test_photo_upload_queues_userpic(
        self, _url, _en, _cfg, mock_save, mock_userpic
    ):
        def _fake_save(member, uploaded):
            member.photo_cloudinary_id = 'sky-high-gym/members/photos/MOB001_1'
            member.save(update_fields=['photo_cloudinary_id'])
            return True, None

        mock_save.side_effect = _fake_save

        token = self._login().json()['token']
        resp = self.client.post(
            reverse('mobile_api:member_photo', kwargs={'pk': self.member.pk}),
            {'photo': _jpeg_upload()},
            **self._auth_headers(token),
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['userpic_queued'], 2)
        self.assertIn('face_unlock_note', data)
        mock_userpic.assert_called_once()

    @patch('members.utils.member_photos.cloudinary_configured', return_value=True)
    @patch('members.utils.member_photos.member_photos_enabled', return_value=True)
    def test_photo_upload_rbac_denied(self, *_mocks):
        # Turn off edit profile for staff via config
        self.profile.allow_edit_member_profile = False
        self.profile.save(update_fields=['allow_edit_member_profile'])

        token = self._login().json()['token']
        resp = self.client.post(
            reverse('mobile_api:member_photo', kwargs={'pk': self.member.pk}),
            {'photo': _jpeg_upload()},
            **self._auth_headers(token),
        )
        self.assertEqual(resp.status_code, 403)

    def test_photo_missing_file(self):
        token = self._login().json()['token']
        with patch('members.utils.member_photos.member_photos_enabled', return_value=True), patch(
            'members.utils.member_photos.cloudinary_configured', return_value=True
        ):
            resp = self.client.post(
                reverse('mobile_api:member_photo', kwargs={'pk': self.member.pk}),
                {},
                **self._auth_headers(token),
            )
        self.assertEqual(resp.status_code, 400)
