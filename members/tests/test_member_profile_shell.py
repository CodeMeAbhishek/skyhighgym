"""Member profile view mirrors the GymOWl shell (screen 44 parity)."""

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.models import Member

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class MemberProfileShellTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('shell_owner', 'shell@test.com', 'pass')
        self.client = Client()
        self.client.force_login(self.user)
        self.member = Member.objects.create(
            reg_no='SH1', name='Shell Member', phone='+919900011122',
        )
        self.html = self.client.get(
            reverse('members:member_detail', kwargs={'pk': self.member.pk})
        ).content.decode()

    def test_photo_click_opens_lightbox_markup(self):
        self.member.photo_cloudinary_id = 'sky-high-gym/members/photos/test'
        self.member.save(update_fields=['photo_cloudinary_id'])
        with override_settings(MEMBER_PHOTOS_ENABLED=True):
            html = self.client.get(
                reverse('members:member_detail', kwargs={'pk': self.member.pk})
            ).content.decode()
        self.assertIn('data-shg-photo-zoom', html)
        self.assertIn('shg_photo_lightbox.js', html)

    def test_rail_identity_is_horizontal_card(self):
        # GymOWl: avatar left, name + Client ID right, inside a tinted box
        self.assertIn('member-rail-identity', self.html)
        # Phone / Client ID must not be clipped with ellipsis in the rail
        self.assertIn('Client ID :', self.html)
        self.assertIn(self.member.reg_no, self.html)
        self.assertNotIn('member-rail-client mb-0 text-truncate', self.html)
        self.assertNotIn('member-rail-name mb-1 text-truncate', self.html)
        self.assertIn('overflow-wrap: anywhere', self.html)
        self.assertIn('--member-rail-width: 280px', self.html)

    def test_personal_info_is_bordered_cell_grid(self):
        self.assertIn('member-personal-cells', self.html)
        self.assertEqual(self.html.count('class="member-personal-cell"'), 6)

    def test_each_membership_tab_panel_is_a_titled_card(self):
        # GymOWl wraps each tab's content in a bordered card with a bold header row
        self.assertEqual(self.html.count('class="membership-owl-panel"'), 7)
        self.assertEqual(self.html.count('class="membership-owl-panel-title"'), 7)
        self.assertNotIn('membership-pane-title', self.html)
