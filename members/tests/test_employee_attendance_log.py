"""Employee Attendance lists door punches and downloads single or multiple logs."""

from datetime import datetime, time, timedelta
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from members.models import Employee, PunchLog


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class EmployeeAttendanceLogTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('att_admin', 'att@test.com', 'pass')
        self.client = Client()
        self.client.force_login(self.admin)
        self.day = timezone.localdate()
        self.sachin = Employee.objects.create(
            name='Sachin Pathare',
            phone='+919924593159',
            email='sachin-att@example.com',
            job_role=Employee.JOB_BRANCH_MANAGER,
            employee_type=Employee.EMPLOYEE_TYPE_SHIFT_TIME,
            shift1_in_time=time(6, 30),
            shift1_out_time=time(12, 30),
            shift2_in_time=time(16, 0),
            shift2_out_time=time(21, 30),
            is_active=True,
        )
        self.yash = Employee.objects.create(
            name='Yash Patel',
            phone='+918866292376',
            email='yash-att@example.com',
            job_role=Employee.JOB_GENERAL_TRAINER,
            employee_type=Employee.EMPLOYEE_TYPE_SHIFT_TIME,
            shift1_in_time=time(5, 45),
            shift1_out_time=time(12, 30),
            is_active=True,
        )
        self._punch(self.sachin, time(6, 50), '9924593159')
        self._punch(self.sachin, time(7, 2), '9924593159')
        self._punch(self.yash, time(5, 54), '8866292376')
        self._punch(self.yash, time(6, 12), '8866292376')

    def _punch(self, employee, clock, pin):
        naive = datetime.combine(self.day, clock)
        punched = timezone.make_aware(naive, timezone.get_current_timezone())
        PunchLog.objects.create(
            device_sn='NCD8250200429',
            pin=pin,
            punched_at=punched,
            status=255,
            verify_type=15,
        )
        return employee

    def _range(self):
        iso = self.day.isoformat()
        return {'from': iso, 'to': iso}

    def test_attendance_page_shows_staff_punches(self):
        resp = self.client.get(reverse('members:staff_shift_list'), self._range())
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Sachin Pathare')
        self.assertContains(resp, '9924593159')
        self.assertContains(resp, 'Yash Patel')
        self.assertContains(resp, '06:50')
        self.assertContains(resp, '07:02')
        self.assertContains(resp, 'Download single attendance')
        self.assertContains(resp, 'Download multiple attendance')
        self.assertNotContains(resp, 'Staff for single download')
        self.assertNotContains(resp, 'Staff for multiple download')

    def test_attendance_alias_serves_same_screen(self):
        resp = self.client.get('/members/staff/attendance/', self._range())
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Sachin Pathare')

    def test_date_filter_hides_other_days(self):
        other = self.day - timedelta(days=3)
        resp = self.client.get(
            reverse('members:staff_shift_list'),
            {'from': other.isoformat(), 'to': other.isoformat()},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, '9924593159')
        self.assertContains(resp, 'No employee attendance in this range.')

    def test_search_box_is_marked_for_live_results(self):
        resp = self.client.get(reverse('members:staff_shift_list'), self._range())
        self.assertContains(resp, 'id="att-results"')
        self.assertContains(resp, 'data-live-search="1"')

    def test_search_filters_by_name(self):
        params = self._range()
        params['q'] = 'Yash'
        resp = self.client.get(reverse('members:staff_shift_list'), params)
        self.assertContains(resp, '8866292376')
        self.assertNotContains(resp, '9924593159')

    def _authorize_owner_export(self):
        session = self.client.session
        session['report_export_authorized'] = True
        session['report_export_auth_time'] = timezone.now().isoformat()
        session.save()

    def test_download_single_attendance(self):
        params = self._range()
        params['employee'] = str(self.sachin.pk)
        denied = self.client.get(reverse('members:staff_attendance_single'), params)
        self.assertEqual(denied.status_code, 302)
        self.assertIn('/reports/export-otp/', denied.url)

        self._authorize_owner_export()
        resp = self.client.get(reverse('members:staff_attendance_single'), params)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(
            'spreadsheetml',
            resp['Content-Type'],
        )
        wb = load_workbook(BytesIO(resp.content))
        values = [cell for row in wb.active.iter_rows(values_only=True) for cell in row]
        joined = ' '.join(str(v) for v in values if v is not None)
        self.assertIn('Sachin Pathare', joined)
        self.assertNotIn('Yash Patel', joined)

    def test_download_single_requires_one_staff(self):
        self._authorize_owner_export()
        resp = self.client.get(reverse('members:staff_attendance_single'), self._range())
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/members/staff/shifts/', resp.url)

    def test_total_hours_excludes_break_between_shifts(self):
        """GymOWl-style: one row per session; midday ≥3h gap is not counted as work."""
        self._punch(self.sachin, time(8, 50), '9924593159')
        self._punch(self.sachin, time(10, 5), '9924593159')
        self._punch(self.sachin, time(16, 10), '9924593159')
        self._punch(self.sachin, time(18, 30), '9924593159')
        self._punch(self.sachin, time(21, 5), '9924593159')
        resp = self.client.get(reverse('members:staff_shift_list'), self._range())
        # Morning 06:50–10:05 = 3h15m; evening 16:10–21:05 = 4h55m (not one 8h10m day row).
        self.assertContains(resp, '3 hours 15 Minutes')
        self.assertContains(resp, '4 hours 55 Minutes')
        self.assertNotContains(resp, '8 hours 10 Minutes')
        self.assertNotContains(resp, '14 hours 15 Minutes')

    def test_split_shift_day_emits_two_session_rows(self):
        from members.utils.employee_attendance import build_attendance_rows

        self._punch(self.sachin, time(8, 50), '9924593159')
        self._punch(self.sachin, time(10, 5), '9924593159')
        self._punch(self.sachin, time(16, 10), '9924593159')
        self._punch(self.sachin, time(18, 30), '9924593159')
        self._punch(self.sachin, time(21, 5), '9924593159')
        rows = [
            r for r in build_attendance_rows(
                date_from=self.day, date_to=self.day, employee_id=str(self.sachin.pk),
            )
            if r['employee_id'] == self.sachin.pk
        ]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['date'], rows[1]['date'])
        self.assertNotEqual(rows[0]['in_time'], rows[1]['in_time'])
        self.assertNotEqual(rows[0]['out_time'], rows[1]['out_time'])
        # Newest session first within the day (evening above morning).
        self.assertIn('04:10', rows[0]['in_time'])
        self.assertIn('06:50', rows[1]['in_time'])
        self.assertEqual(rows[0]['total_hours'], '4 hours 55 Minutes')
        self.assertEqual(rows[1]['total_hours'], '3 hours 15 Minutes')

    def test_download_multiple_attendance(self):
        params = self._range()
        params['employees'] = [str(self.sachin.pk), str(self.yash.pk)]
        denied = self.client.get(reverse('members:staff_attendance_multiple'), params)
        self.assertEqual(denied.status_code, 302)
        self.assertIn('/reports/export-otp/', denied.url)

        self._authorize_owner_export()
        resp = self.client.get(reverse('members:staff_attendance_multiple'), params)
        self.assertEqual(resp.status_code, 200)
        wb = load_workbook(BytesIO(resp.content))
        values = [cell for row in wb.active.iter_rows(values_only=True) for cell in row]
        joined = ' '.join(str(v) for v in values if v is not None)
        self.assertIn('Sachin Pathare', joined)
        self.assertIn('Yash Patel', joined)
        self.assertIn('Name', joined)

    def test_desk_staff_cannot_see_or_download_attendance_export(self):
        from members.enhanced_permissions import (
            _JOB_ROLE_PERMISSIONS,
            assign_role_for_employee,
            force_sync_job_role_permissions,
            seed_job_role_roles,
        )

        seed_job_role_roles()
        force_sync_job_role_permissions(tuple(_JOB_ROLE_PERMISSIONS.keys()))
        staff = User.objects.create_user(
            'att_desk', email='att_desk@example.com', password='pass', is_staff=True,
        )
        emp = Employee.objects.create(
            name='Desk Att',
            phone='+919911122233',
            email='att_desk@example.com',
            job_roles=[Employee.JOB_BRANCH_MANAGER],
            user=staff,
            is_active=True,
        )
        assign_role_for_employee(emp)
        self.client.force_login(staff)

        page = self.client.get(reverse('members:staff_shift_list'), self._range())
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'Download single attendance')
        self.assertNotContains(page, 'Download multiple attendance')

        params = self._range()
        params['employee'] = str(self.sachin.pk)
        self.assertEqual(
            self.client.get(reverse('members:staff_attendance_single'), params).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse('members:staff_attendance_multiple'), self._range()).status_code,
            403,
        )
