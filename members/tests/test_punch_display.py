"""Staff/owner names resolve on punch feeds (not Unmapped)."""

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from members.models import Employee, Member, PunchLog
from members.utils.punch_display import enrich_punches_for_display, find_employee_by_pin


class PunchDisplayTests(TestCase):
    def test_find_employee_by_mobile_pin(self):
        emp = Employee.objects.create(
            name='Sachin Pathare',
            phone='+919924593159',
            email='sachin1712@gmail.com',
            job_role=Employee.JOB_BRANCH_MANAGER,
        )
        self.assertEqual(find_employee_by_pin('9924593159').pk, emp.pk)

    def test_enrich_shows_staff_and_owner_names(self):
        staff = Employee.objects.create(
            name='Floor Staff',
            phone='+919700001111',
            email='floor@test.com',
            job_role=Employee.JOB_TRAINER,
        )
        owner = Employee.objects.create(
            name='Ajay Pathak',
            phone='+919700002222',
            email='owner@test.com',
            job_role=Employee.JOB_GYM_OWNER,
        )
        member = Member.objects.create(reg_no='PD1', name='Trainee', phone='+919700003333')
        now = timezone.now()
        punches = [
            PunchLog(device_sn='SN1', pin='9700001111', punched_at=now, member=None),
            PunchLog(device_sn='SN1', pin='9700002222', punched_at=now - timedelta(seconds=1), member=None),
            PunchLog(device_sn='SN1', pin='9700003333', punched_at=now - timedelta(seconds=2), member=member),
            PunchLog(device_sn='SN1', pin='9999999999', punched_at=now - timedelta(seconds=3), member=None),
        ]
        enrich_punches_for_display(punches)

        self.assertEqual(punches[0].display_name, staff.name)
        self.assertEqual(punches[0].display_kind, 'staff')
        self.assertTrue(punches[0].is_identified)

        self.assertEqual(punches[1].display_name, owner.name)
        self.assertEqual(punches[1].display_kind, 'owner')
        self.assertEqual(punches[1].display_badge, 'Owner')

        self.assertEqual(punches[2].display_name, member.name)
        self.assertEqual(punches[2].display_kind, 'member')

        self.assertEqual(punches[3].display_kind, 'unmapped')
        self.assertFalse(punches[3].is_identified)
