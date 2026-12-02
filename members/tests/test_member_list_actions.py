"""Member search row menus must open fully outside the scrolling table."""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from members.models import Member


@override_settings(SECURE_SSL_REDIRECT=False)
class MemberListActionMenuTests(TestCase):
    def test_more_actions_menu_escapes_the_table_scroller(self):
        user = get_user_model().objects.create_superuser('list_menu', 'listmenu@test.com', 'pass')
        self.client.force_login(user)
        Member.objects.create(reg_no='LM1', name='List Menu', phone='+919900011188')
        html = self.client.get(reverse('members:member_list'), {'search': 'List Menu'}).content.decode()
        self.assertIn('shg-actions-menu', html)
        self.assertIn('Schedule Followup (CRM)', html)
        self.assertIn('"strategy":"fixed"', html)
        self.assertIn('shg-table-wrap', html)
