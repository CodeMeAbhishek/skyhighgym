"""Member Report Card: BMI, units, list/detail CRUD surfaces."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.forms import MemberReportCardForm
from members.models import Member, MemberReportCard


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class MemberReportCardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('rc_admin', 'rc@b.com', 'pass')
        self.client = Client()
        self.client.force_login(self.user)
        self.member = Member.objects.create(
            reg_no='RC1',
            name='Report Card Member',
            phone='+919911100011',
        )

    def _payload(self, **overrides):
        data = {
            'member': self.member.pk,
            'recorded_on': date.today().isoformat(),
            'age': 30,
            'height_cm': '175.0',
            'weight_kg': '70.0',
            'skeletal_muscles': '30.00',
            'body_fat_percent': '18.00',
            'visceral_fat': '8.00',
            'bmi': '',
            'left_thigh_cm': '55.00',
            'right_thigh_cm': '55.00',
            'shoulder_cm': '110.00',
            'left_bicep_cm': '32.00',
            'right_bicep_cm': '32.00',
            'left_calf_cm': '36.00',
            'right_calf_cm': '36.00',
            'left_forearm_cm': '28.00',
            'right_forearm_cm': '28.00',
            'chest_cm': '95.00',
            'hips_cm': '98.00',
            'waist_cm': '80.00',
            'neck_cm': '38.00',
            'back_cm': '100.00',
            'notes': '',
            'thigh_unit': 'cm',
            'shoulder_unit': 'cm',
            'bicep_unit': 'cm',
            'calf_unit': 'cm',
            'forearm_unit': 'cm',
            'chest_unit': 'cm',
            'hip_unit': 'cm',
            'waist_unit': 'cm',
            'neck_unit': 'cm',
            'back_unit': 'cm',
        }
        data.update(overrides)
        return data

    def test_compute_bmi(self):
        bmi = MemberReportCard.compute_bmi(Decimal('175'), Decimal('70'))
        self.assertEqual(bmi, Decimal('22.86'))

    def test_inch_to_cm_on_form(self):
        form = MemberReportCardForm(
            data=self._payload(
                chest_unit='inch',
                chest_cm='40',
            )
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['chest_cm'], Decimal('101.60'))

    def test_list_page(self):
        resp = self.client.get(reverse('members:report_card_list'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Members Report Card')

    def test_add_and_detail(self):
        resp = self.client.post(reverse('members:report_card_add'), self._payload())
        self.assertEqual(resp.status_code, 302)
        card = MemberReportCard.objects.get(member=self.member)
        self.assertEqual(card.bmi, Decimal('22.86'))
        detail = self.client.get(reverse('members:report_card_detail', args=[card.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, 'Report card #1')

    def test_member_scoped_list(self):
        MemberReportCard.objects.create(
            member=self.member,
            recorded_on=date.today() - timedelta(days=30),
            age=29,
            height_cm=Decimal('175.0'),
            weight_kg=Decimal('72.0'),
            skeletal_muscles=Decimal('30'),
            body_fat_percent=Decimal('19'),
            visceral_fat=Decimal('9'),
            bmi=Decimal('23.51'),
            left_thigh_cm=Decimal('55'),
            right_thigh_cm=Decimal('55'),
            shoulder_cm=Decimal('110'),
            left_bicep_cm=Decimal('32'),
            right_bicep_cm=Decimal('32'),
            left_calf_cm=Decimal('36'),
            right_calf_cm=Decimal('36'),
            left_forearm_cm=Decimal('28'),
            right_forearm_cm=Decimal('28'),
            chest_cm=Decimal('95'),
            hips_cm=Decimal('98'),
            waist_cm=Decimal('82'),
            neck_cm=Decimal('38'),
            back_cm=Decimal('100'),
            created_by=self.user,
        )
        resp = self.client.get(reverse('members:member_report_card_list', args=[self.member.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Report cards')
        self.assertContains(resp, 'Report Card Member')

    def test_urls_resolve(self):
        self.assertEqual(reverse('members:report_card_list'), '/members/reports/report-cards/')
        self.assertEqual(
            reverse('members:member_report_card_add', args=[1]),
            '/members/1/report-cards/add/',
        )
