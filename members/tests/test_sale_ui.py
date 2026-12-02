from django.test import SimpleTestCase

from members.sale_ui import member_sale_copy, renew_gp_payment_field_names


class MemberSaleCopyTests(SimpleTestCase):
    def test_resale_distinct_submit_label(self):
        resale = member_sale_copy(True)
        renew = member_sale_copy(False)
        self.assertEqual(resale['submit_label'], 'Submit Resale')
        self.assertEqual(renew['submit_label'], 'Renew Membership')
        self.assertIn('invoice', resale['selection_help'].lower())
        self.assertIn('invoice', renew['selection_help'].lower())
        self.assertIn('resale', resale['header_blurb'].lower())
        self.assertNotEqual(resale['submit_label'], renew['submit_label'])

    def test_gp_payment_fields_include_method_and_extras(self):
        names = renew_gp_payment_field_names()
        self.assertEqual(names[0], 'payment_method')
        self.assertIn('transaction_id', names)
        self.assertIn('invoice_date', names)
        self.assertIn('generate_invoice', names)