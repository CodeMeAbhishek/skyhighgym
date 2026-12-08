"""Gym logo: Cloudinary on web, local fallback for desk, invoice data URI."""
from __future__ import annotations

from io import BytesIO
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from members.models import GymProfileSettings


def _png_upload(name='logo.png', size=(64, 64)):
    buf = BytesIO()
    Image.new('RGB', size, color=(200, 30, 30)).save(buf, format='PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


class GymLogoCloudinaryTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_superuser(
            'logoowner', 'logoowner@example.com', 'pass'
        )
        self.client.force_login(self.owner)
        self.profile = GymProfileSettings.load()
        self.profile.logo_cloudinary_id = ''
        if self.profile.logo:
            self.profile.logo.delete(save=False)
            self.profile.logo = None
        self.profile.save()

    @override_settings(IS_ON_RENDER=True, CLOUDINARY_FOLDER='sky-high-gym')
    @patch('members.utils.gym_logo._configure_cloudinary')
    @patch('members.utils.gym_logo._cloudinary_configured', return_value=True)
    @patch('cloudinary.uploader.upload')
    def test_gym_details_upload_stores_cloudinary_id(self, mock_upload, _cc, _cfg):
        mock_upload.return_value = {'public_id': 'sky-high-gym/gym/logo'}
        resp = self.client.post(
            reverse('members:gym_details_settings'),
            {
                'name': 'Sky High Gym',
                'short_name': 'SHG',
                'branch': '',
                'address': '',
                'contact': '',
                'tagline': '',
                'accent_color': '',
                'logo': _png_upload(),
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.logo_cloudinary_id, 'sky-high-gym/gym/logo')
        self.assertFalse(bool(self.profile.logo))

    @override_settings(IS_ON_RENDER=True, MEMBER_PHOTOS_ENABLED=False)
    @patch('members.utils.gym_logo._cloudinary_configured', return_value=False)
    def test_render_rejects_local_logo_without_cloudinary(self, _cc):
        from members.utils.gym_logo import save_gym_logo

        ok, err = save_gym_logo(self.profile, _png_upload())
        self.assertFalse(ok)
        self.assertIn('Cloudinary', err or '')

    @override_settings(IS_ON_RENDER=False, MEMBER_PHOTOS_ENABLED=False)
    @patch('members.utils.gym_logo._cloudinary_configured', return_value=False)
    def test_desk_saves_local_logo(self, _cc):
        from members.utils.gym_logo import gym_has_custom_logo, save_gym_logo

        ok, err = save_gym_logo(self.profile, _png_upload())
        self.assertTrue(ok, err)
        self.profile.refresh_from_db()
        self.assertTrue(gym_has_custom_logo(self.profile))
        self.assertTrue(bool(self.profile.logo))

    @patch('members.utils.gym_logo.gym_logo_display_url', return_value='https://res.example/logo.png')
    def test_brand_logo_src_prefers_cloudinary(self, _url):
        from gym_manager.brand import gym_logo_src

        self.assertEqual(gym_logo_src(), 'https://res.example/logo.png')

    @patch('members.utils.gym_logo._cloudinary_configured', return_value=True)
    def test_clear_logo_removes_cloudinary_id(self, _cc):
        from members.utils.gym_logo import clear_gym_logo

        self.profile.logo_cloudinary_id = 'sky-high-gym/gym/logo'
        self.profile.save(update_fields=['logo_cloudinary_id'])
        with patch('members.utils.gym_logo._delete_cloudinary') as mock_del:
            clear_gym_logo(self.profile)
        mock_del.assert_called_once_with('sky-high-gym/gym/logo')
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.logo_cloudinary_id, '')

    @patch('members.utils.gym_logo.gym_logo_bytes', return_value=b'\x89PNG\r\n\x1a\nfake')
    def test_invoice_logo_data_uri_uses_custom_bytes(self, _bytes):
        from members.utils.invoice_pdf import logo_data_uri

        uri = logo_data_uri('img/skyhigh_logo.png', size=64)
        self.assertTrue(uri.startswith('data:image/png;base64,'))
