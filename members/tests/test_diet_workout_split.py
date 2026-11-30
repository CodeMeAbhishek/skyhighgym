"""Split AI workout vs diet: hubs, kinds, validators."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.groq_plans import _is_valid_diet_plan, _is_valid_workout_plan
from members.models import Member, MemberPlan


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class DietWorkoutSplitTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('plan_admin', 'p@b.com', 'pass')
        self.client = Client()
        self.client.force_login(self.user)
        self.member = Member.objects.create(
            reg_no='P1',
            name='Plan Member',
            phone='+919900011100',
        )
        now = timezone.now()
        self.workout = MemberPlan.objects.create(
            member=self.member,
            kind=MemberPlan.KIND_WORKOUT,
            body_snapshot={'goal': 'lose'},
            health_targets={'calories': 2000},
            plan_json={
                'summary': 'W',
                'workout': {'split_name': 'Full body', 'sessions': []},
                'coach_notes': '',
                'cautions': [],
            },
            calories=2000,
            created_by=self.user,
            created_at=now,
        )
        self.diet = MemberPlan.objects.create(
            member=self.member,
            kind=MemberPlan.KIND_DIET,
            body_snapshot={'diet_preference': 'veg'},
            health_targets={'calories': 1800},
            plan_json={
                'summary': 'D',
                'diet': {'meal_plan': [], 'hydration': '2L', 'tips': []},
                'coach_notes': '',
                'cautions': [],
            },
            calories=1800,
            created_by=self.user,
            created_at=now - timedelta(minutes=1),
        )
        self.combined = MemberPlan.objects.create(
            member=self.member,
            kind=MemberPlan.KIND_COMBINED,
            body_snapshot={},
            health_targets={},
            plan_json={
                'summary': 'C',
                'workout': {'split_name': 'Legacy', 'sessions': []},
                'diet': {'meal_plan': [], 'hydration': '', 'tips': []},
            },
            calories=1900,
            created_by=self.user,
            created_at=now - timedelta(minutes=2),
        )

    def test_validators(self):
        self.assertTrue(_is_valid_workout_plan({'workout': {}}))
        self.assertFalse(_is_valid_workout_plan({'diet': {}}))
        self.assertTrue(_is_valid_diet_plan({'diet': {}}))
        self.assertFalse(_is_valid_diet_plan({'workout': {}}))

    def test_workout_hub_filters_kinds(self):
        resp = self.client.get(reverse('members:workout_card_list'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Members Workout Card')
        self.assertContains(resp, 'Recent workout plans')
        plans = list(resp.context['recent_plans'])
        kinds = {p.kind for p in plans}
        self.assertIn(MemberPlan.KIND_WORKOUT, kinds)
        self.assertIn(MemberPlan.KIND_COMBINED, kinds)
        self.assertNotIn(MemberPlan.KIND_DIET, kinds)

    def test_diet_hub_filters_kinds(self):
        resp = self.client.get(reverse('members:diet_plan_list'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'DietPlan Management')
        plans = list(resp.context['recent_plans'])
        kinds = {p.kind for p in plans}
        self.assertIn(MemberPlan.KIND_DIET, kinds)
        self.assertIn(MemberPlan.KIND_COMBINED, kinds)
        self.assertNotIn(MemberPlan.KIND_WORKOUT, kinds)

    def test_diet_hub_search(self):
        resp = self.client.get(reverse('members:diet_plan_list'), {'q': 'Plan'})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context['searched'])
        self.assertEqual(len(resp.context['members']), 1)
        self.assertContains(resp, 'Generate diet')

    def test_detail_legacy_banner(self):
        resp = self.client.get(
            reverse('members:member_plan_detail', args=[self.member.pk, self.combined.pk])
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Legacy combined plan')

    def test_diet_detail_no_legacy_banner(self):
        resp = self.client.get(
            reverse('members:member_plan_detail', args=[self.member.pk, self.diet.pk])
        )
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'Legacy combined plan')
        self.assertContains(resp, 'Saved diet plan')


@override_settings(SECURE_SSL_REDIRECT=False)
class PlanKindModelTests(TestCase):
    def test_create_kinds_on_model(self):
        user = User.objects.create_superuser('gen_admin', 'g@b.com', 'pass')
        member = Member.objects.create(
            reg_no='G1',
            name='Gen Member',
            phone='+919900022200',
        )
        w = MemberPlan.objects.create(
            member=member,
            kind=MemberPlan.KIND_WORKOUT,
            plan_json={'workout': {}},
            created_by=user,
        )
        d = MemberPlan.objects.create(
            member=member,
            kind=MemberPlan.KIND_DIET,
            plan_json={'diet': {}},
            created_by=user,
        )
        self.assertTrue(w.is_workout)
        self.assertFalse(w.is_diet)
        self.assertTrue(d.is_diet)
        self.assertFalse(d.is_workout)

    def test_generate_urls_resolve(self):
        self.assertEqual(
            reverse('members:member_plan_generate', args=[1]),
            '/members/1/plans/generate/',
        )
        self.assertEqual(
            reverse('members:member_diet_generate', args=[1]),
            '/members/1/diet/generate/',
        )
        self.assertEqual(
            reverse('members:diet_plan_list'),
            '/members/diet-plans/',
        )
