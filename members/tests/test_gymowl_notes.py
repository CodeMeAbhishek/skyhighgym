"""GymOWl audit lines must not appear as customer Comment / Remark."""

from django.test import TestCase

from members.membership_addon import membership_remark_for_display
from members.utils.gymowl_notes import strip_gymowl_audit_notes


class StripGymowlNotesTests(TestCase):
    def test_keeps_sale_type_drops_gymowl_header(self):
        raw = (
            'GymOWl import export:sales\n'
            'Sale type: Renew Payment | Closed by: SACHIN PATHARE | Handle by: SACHIN PATHARE'
        )
        self.assertEqual(
            strip_gymowl_audit_notes(raw),
            'Sale type: Renew Payment | Closed by: SACHIN PATHARE | Handle by: SACHIN PATHARE',
        )

    def test_strips_delta_import_and_ids(self):
        raw = (
            'GymOWl delta import since 2026-11-28\n'
            'GymOWl payment_id=1510309 plan=GYM WORKOUT\n'
            'AXIS QR'
        )
        self.assertEqual(strip_gymowl_audit_notes(raw), 'AXIS QR')

    def test_strips_bracket_audit_lines(self):
        raw = (
            '[delta-import] Freed SHGF/1 for GymOWl +9198\n'
            '[import] Freed SHGF/2\n'
            '[gymowl-dues-reconcile clear] rem 1→0\n'
            'Keep me'
        )
        self.assertEqual(strip_gymowl_audit_notes(raw), 'Keep me')

    def test_remark_hides_gymowl_membership_line(self):
        notes = (
            'GymOWl membership 845783\n'
            'GymOWl user_id=845783 payment_id=1510309\n'
            'Add-on days (imported): 10'
        )
        self.assertEqual(membership_remark_for_display(notes), '')

    def test_remark_keeps_real_staff_line(self):
        notes = (
            'GymOWl user_id=1 payment_id=2\n'
            'Add-on +5 days (5 calendar days) → end 2026-11-14.\n'
            'Promotional extension agreed at desk'
        )
        self.assertEqual(
            membership_remark_for_display(notes),
            'Promotional extension agreed at desk',
        )
