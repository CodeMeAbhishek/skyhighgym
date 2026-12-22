"""Birthday and due SMS clocks live in notify_schedule (SSOT)."""
from datetime import timedelta

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from members.models import MemberSmsLog
from members.utils.notify_schedule import (
    birthday_sms_cron_utc,
    birthday_sms_hour_ist,
    due_sms_cron_utc,
    due_sms_hour_ist,
    ist_hour_to_pg_cron,
)


class NotifyScheduleSsotTests(SimpleTestCase):
    def test_default_birthday_is_midnight_ist(self):
        self.assertEqual(birthday_sms_hour_ist(), 0)
        self.assertEqual(birthday_sms_cron_utc(), '30 18 * * *')

    def test_default_due_stays_9am_ist(self):
        self.assertEqual(due_sms_hour_ist(), 9)
        self.assertEqual(due_sms_cron_utc(), '30 3 * * *')

    def test_ist_hour_to_pg_cron(self):
        self.assertEqual(ist_hour_to_pg_cron(0), '30 18 * * *')
        self.assertEqual(ist_hour_to_pg_cron(9), '30 3 * * *')

    @override_settings(BIRTHDAY_SMS_HOUR_IST=7, DUE_SMS_HOUR_IST=10)
    def test_hours_are_not_hardcoded(self):
        self.assertEqual(birthday_sms_hour_ist(), 7)
        self.assertEqual(due_sms_hour_ist(), 10)
        self.assertEqual(birthday_sms_cron_utc(), '30 1 * * *')
        self.assertEqual(due_sms_cron_utc(), '30 4 * * *')


class BirthdayDigestCountTests(TestCase):
    def test_counts_todays_birthday_sms_without_sending(self):
        from members.models import Member
        from members.utils.notify_schedule import birthday_sms_sent_today

        member = Member.objects.create(
            name='Bday Count',
            phone='+919900001111',
            reg_no='BD-COUNT-1',
        )
        MemberSmsLog.objects.create(
            member=member,
            kind=MemberSmsLog.KIND_BIRTHDAY,
            ref_key=str(timezone.localdate().year),
            phone=member.phone,
        )
        self.assertEqual(birthday_sms_sent_today(), 1)

        old = MemberSmsLog.objects.get(member=member)
        MemberSmsLog.objects.filter(pk=old.pk).update(
            sent_at=timezone.now() - timedelta(days=2)
        )
        self.assertEqual(birthday_sms_sent_today(), 0)
