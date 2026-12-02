"""Renew/resale/upgrade sale profile: no redundant Client ID / Aadhaar Yes-No."""

from django.test import TestCase

from members.models import Member
from members.sale_profile import (
    apply_member_sale_profile,
    sale_profile_fields,
)


class SaleProfileRedundancyTests(TestCase):
    def test_fields_omit_client_id_and_aadhaar_flag(self):
        fields = sale_profile_fields()
        self.assertNotIn('client_id', fields)
        self.assertNotIn('has_aadhaar_card', fields)
        self.assertIn('aadhaar_number', fields)
        self.assertIn('aadhaar_document', fields)
        self.assertFalse(fields['aadhaar_number'].required)
        self.assertFalse(fields['is_vaccinated'].required)
        self.assertFalse(fields['vaccination_document'].required)

    def test_apply_derives_client_id_and_aadhaar_flag(self):
        member = Member.objects.create(
            reg_no='T-SALE-1',
            name='Sale Test',
            phone='+919811122233',
            client_id='',
            has_aadhaar_card=False,
        )
        updated = apply_member_sale_profile(
            member,
            {
                'phone': '9811122233',
                'email': '',
                'aadhaar_number': '123456789012',
                'is_vaccinated': None,
            },
        )
        member.refresh_from_db()
        self.assertEqual(member.client_id, '9811122233')
        self.assertTrue(member.has_aadhaar_card)
        self.assertIn('client_id', updated)
        self.assertIn('has_aadhaar_card', updated)
