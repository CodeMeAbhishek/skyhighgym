"""Door block must not masquerade as 'no active membership today'."""

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from members.models import Member, MemberMembership
from members.utils.punch_ingest import member_has_active_membership, member_has_frozen_membership


class MembershipActiveTodayTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.member = Member.objects.create(
            name='Badge Test',
            phone='+919900002222',
            reg_no='BADGE-ACT-1',
            is_device_blocked=True,
        )
        MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            plan='Monthly',
            program_type='GP',
            start_date=self.today,
            end_date=self.today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )

    def test_covering_membership_true_even_when_door_blocked(self):
        self.assertTrue(self.member.is_device_blocked)
        self.assertTrue(member_has_active_membership(self.member, self.today))
        self.assertFalse(member_has_frozen_membership(self.member, self.today))

    def test_no_covering_membership_false(self):
        MemberMembership.objects.filter(member=self.member).update(
            end_date=self.today - timedelta(days=1),
            status=MemberMembership.STATUS_EXPIRED,
        )
        self.member.is_device_blocked = False
        self.member.save(update_fields=['is_device_blocked'])
        self.assertFalse(member_has_active_membership(self.member, self.today))
