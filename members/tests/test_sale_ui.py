from django.test import SimpleTestCase

from members.sale_ui import member_sale_copy, renew_gp_payment_field_names


class MemberSaleCopyTests(SimpleTestCase):
    def test_renew_copy_only(self):
        renew = member_sale_copy()
        self.assertEqual(renew['submit_label'], 'Renew Membership')
        self.assertEqual(renew['page_title'], 'Renew Membership')
        self.assertIn('invoice', renew['selection_help'].lower())

    def test_gp_payment_fields_include_method_and_extras(self):
        names = renew_gp_payment_field_names()
        self.assertEqual(names[0], 'payment_method')
        self.assertIn('transaction_id', names)
        self.assertIn('invoice_date', names)
        self.assertIn('generate_invoice', names)
