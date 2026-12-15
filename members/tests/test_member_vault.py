"""Owner member vault — hidden members vanish everywhere except door / punch / numbering."""

import json
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from members.enhanced_permissions import (
    _JOB_ROLE_PERMISSIONS,
    assign_role_for_employee,
    force_sync_job_role_permissions,
    seed_job_role_roles,
)
from members.models import (
    AttendanceRecord,
    Employee,
    Member,
    MemberMembership,
    MemberVisibilityLog,
    MobileStaffToken,
    PaymentHistory,
    PunchLog,
    Role,
    UserRole,
    VaultPin,
)

User = get_user_model()


@override_settings(
    SECURE_SSL_REDIRECT=False,
    DEVICE_COMMANDS_LIVE=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    SMS_LIVE=False,
    WHATSAPP_ENABLED=False,
    DEVELOPER_EMAIL='vault_dev@example.com',
)
class MemberVaultTests(TestCase):
    def setUp(self):
        seed_job_role_roles()
        force_sync_job_role_permissions(tuple(_JOB_ROLE_PERMISSIONS.keys()))

        self.owner = User.objects.create_superuser('vault_owner', 'vault_owner@example.com', 'ownerpass')
        UserRole.objects.get_or_create(
            user=self.owner, role=Role.objects.get(name='Gym Owner'), defaults={'is_active': True}
        )
        self.developer = User.objects.create_superuser('vault_dev', 'vault_dev@example.com', 'devpass')

        self.staff = User.objects.create_user(
            username='vault_staff', email='vault_staff@example.com', password='9876543210', is_staff=True,
        )
        emp = Employee.objects.create(
            name='Vault Staff', phone='+919876500001', email='vault_staff@example.com',
            job_roles=[Employee.JOB_FRONT_DESK], is_active=True, user=self.staff,
        )
        assign_role_for_employee(emp)

        today = date.today()
        self.uq = self._member('UQ-7', 'Uq Hidden Person', '+919900000701')
        self.rs1 = self._member('A901', 'Rupee One Person', '+919900000702')
        self.plain = self._member('A902', 'Plain Visible Person', '+919900000703')
        for m in (self.uq, self.rs1, self.plain):
            MemberMembership.objects.create(
                member=m, membership_type='Gym', program_type='GP', plan='Monthly',
                start_date=today - timedelta(days=5), end_date=today + timedelta(days=25),
            )
        self.rs1_pay = PaymentHistory.objects.create(
            member=self.rs1, amount=Decimal('1.00'), payment_date=today,
            payment_type='GYM', invoice_number='SHG/2099-00/1',
        )
        PaymentHistory.objects.create(member=self.plain, amount=Decimal('1500.00'), payment_date=today, payment_type='GYM')
        PaymentHistory.objects.create(member=self.uq, amount=Decimal('900.00'), payment_date=today, payment_type='GYM')

    # ── helpers ────────────────────────────────────────────────────────────────
    def _member(self, reg, name, phone):
        return Member.objects.create(reg_no=reg, name=name, phone=phone, client_id=phone[-10:])

    def _token(self, user):
        return MobileStaffToken.issue_for_user(user).key

    def _api(self, method, name, token, data=None, **query):
        c = Client()
        url = reverse(f'mobile_api:{name}')
        headers = {'HTTP_AUTHORIZATION': f'Bearer {token}'} if token else {}
        if method == 'get':
            return c.get(url, query, **headers)
        return c.post(url, json.dumps(data or {}), content_type='application/json', **headers)

    def _unlocked_owner(self):
        tok = self._token(self.owner)
        r = self._api('post', 'vault_set_pin', tok, {'pin': '4321'})
        self.assertEqual(r.status_code, 200, r.content)
        return tok

    def _hide(self, *members):
        Member.all_objects.filter(pk__in=[m.pk for m in members]).update(is_hidden=True, hidden_at=timezone.now())

    # ── access ─────────────────────────────────────────────────────────────────
    def test_vault_404_for_staff_and_anonymous(self):
        for tok in (None, 'bogus', self._token(self.staff)):
            for name in ('vault_status', 'vault_candidates', 'vault_hidden'):
                self.assertEqual(self._api('get', name, tok).status_code, 404, (tok, name))
            for name in ('vault_set_pin', 'vault_unlock', 'vault_hide', 'vault_unhide', 'vault_lock'):
                self.assertEqual(self._api('post', name, tok, {'pin': '1234', 'ids': [self.uq.pk]}).status_code, 404)
        self.assertFalse(Member.all_objects.filter(is_hidden=True).exists())

    def test_can_open_vault_flag_owner_and_developer(self):
        for user, expected in ((self.owner, True), (self.developer, True), (self.staff, False)):
            r = Client().get(reverse('mobile_api:me'), HTTP_AUTHORIZATION=f'Bearer {self._token(user)}')
            self.assertEqual(r.json()['user']['can_open_vault'], expected, user.username)

    def test_developer_can_unlock_and_hide(self):
        tok = self._token(self.developer)
        self.assertEqual(self._api('post', 'vault_set_pin', tok, {'pin': '8642'}).status_code, 200)
        r = self._api('post', 'vault_hide', tok, {'ids': [self.uq.pk]})
        self.assertEqual(r.json()['hidden'], 1)

    def test_no_web_vault_route(self):
        for name in ('members:vault', 'members:vault_home', 'members:member_vault', 'vault'):
            with self.assertRaises(NoReverseMatch):
                reverse(name)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get('/members/vault/').status_code, 404)

    def test_pin_flow_locked_wrong_pin_and_lockout(self):
        tok = self._token(self.owner)
        self.assertFalse(self._api('get', 'vault_status', tok).json()['pin_set'])
        self.assertEqual(self._api('post', 'vault_set_pin', tok, {'pin': '12'}).status_code, 400)
        self.assertEqual(self._api('post', 'vault_set_pin', tok, {'pin': '2468'}).status_code, 200)
        self._api('post', 'vault_lock', tok)
        self.assertEqual(self._api('get', 'vault_candidates', tok).status_code, 403)

        # Changing PIN needs the current one.
        self.assertEqual(self._api('post', 'vault_set_pin', tok, {'pin': '1111'}).status_code, 403)

        for _ in range(3):
            self.assertEqual(self._api('post', 'vault_unlock', tok, {'pin': '0000'}).status_code, 403)
        r = self._api('post', 'vault_unlock', tok, {'pin': '0000'})
        self.assertEqual(r.status_code, 429)
        self.assertTrue(r.json().get('locked_until'))
        # Correct PIN refused while locked out.
        self.assertEqual(self._api('post', 'vault_unlock', tok, {'pin': '2468'}).status_code, 429)

        VaultPin.objects.filter(user=self.owner).update(locked_until=timezone.now() - timedelta(seconds=1))
        r = self._api('post', 'vault_unlock', tok, {'pin': '2468'})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()['unlocked'])
        self.assertEqual(self._api('get', 'vault_candidates', tok).status_code, 200)

    def test_each_account_has_own_pin_and_lockout(self):
        owner_tok = self._token(self.owner)
        dev_tok = self._token(self.developer)
        self.assertEqual(self._api('post', 'vault_set_pin', owner_tok, {'pin': '2468'}).status_code, 200)
        # Developer has no PIN yet even though the owner set one.
        self.assertFalse(self._api('get', 'vault_status', dev_tok).json()['pin_set'])
        self.assertEqual(self._api('post', 'vault_unlock', dev_tok, {'pin': '2468'}).status_code, 409)
        # Developer creates their own PIN without knowing the owner's.
        self.assertEqual(self._api('post', 'vault_set_pin', dev_tok, {'pin': '1357'}).status_code, 200)
        self._api('post', 'vault_lock', owner_tok)
        self._api('post', 'vault_lock', dev_tok)
        self.assertEqual(self._api('post', 'vault_unlock', owner_tok, {'pin': '1357'}).status_code, 403)
        self.assertEqual(self._api('post', 'vault_unlock', dev_tok, {'pin': '2468'}).status_code, 403)

        # Developer locks out; owner is unaffected.
        for _ in range(4):
            self._api('post', 'vault_unlock', dev_tok, {'pin': '0000'})
        self.assertEqual(self._api('post', 'vault_unlock', dev_tok, {'pin': '1357'}).status_code, 429)
        self.assertEqual(self._api('post', 'vault_unlock', owner_tok, {'pin': '2468'}).status_code, 200)

    # ── filters / hide / unhide ────────────────────────────────────────────────
    def test_candidates_or_filters(self):
        tok = self._unlocked_owner()
        ids = lambda r: {row['id'] for row in r.json()['results']}
        # No filter → all visible members (vault UI default).
        self.assertEqual(
            ids(self._api('get', 'vault_candidates', tok)),
            {self.uq.pk, self.rs1.pk, self.plain.pk},
        )
        self.assertEqual(ids(self._api('get', 'vault_candidates', tok, uq='1')), {self.uq.pk})
        r = self._api('get', 'vault_candidates', tok, rs1='1')
        self.assertEqual(ids(r), {self.rs1.pk})
        self.assertEqual(r.json()['results'][0]['rs1_invoices'], 1)
        self.assertEqual(ids(self._api('get', 'vault_candidates', tok, rs1='1', uq='1')), {self.uq.pk, self.rs1.pk})

    def test_select_all_hides_exact_filter_set_and_unhide(self):
        tok = self._unlocked_owner()
        r = self._api('post', 'vault_hide', tok, {'select_all': True, 'rs1': True, 'uq': True})
        self.assertEqual(r.json()['hidden'], 2)
        self.assertEqual(
            set(Member.all_objects.filter(is_hidden=True).values_list('pk', flat=True)),
            {self.uq.pk, self.rs1.pk},
        )
        self.assertEqual(MemberVisibilityLog.objects.filter(action='hide').count(), 2)
        hidden = self._api('get', 'vault_hidden', tok).json()
        self.assertEqual(hidden['total'], 2)
        # Hidden members no longer show as candidates.
        self.assertEqual(self._api('get', 'vault_candidates', tok, uq='1').json()['total'], 0)

        r = self._api('post', 'vault_unhide', tok, {'ids': [self.uq.pk]})
        self.assertEqual(r.json()['unhidden'], 1)
        self.assertFalse(Member.all_objects.get(pk=self.uq.pk).is_hidden)
        self.assertEqual(MemberVisibilityLog.objects.filter(action='unhide').count(), 1)

    # ── surfaces ───────────────────────────────────────────────────────────────
    def test_hidden_member_absent_from_web_surfaces(self):
        self._hide(self.uq, self.rs1)
        self.client.force_login(self.owner)

        r = self.client.get(reverse('members:member_list'))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'Uq Hidden Person')
        self.assertContains(r, 'Plain Visible Person')

        r = self.client.get(reverse('members:member_live_search'), {'q': 'Person'})
        names = {row.get('name') for row in r.json()['results']}
        self.assertEqual(names, {'Plain Visible Person'})

        self.assertEqual(self.client.get(reverse('members:member_detail', args=[self.uq.pk])).status_code, 404)
        self.assertEqual(
            self.client.get(reverse('members:generate_invoice', args=[self.rs1.pk, self.rs1_pay.pk])).status_code,
            404,
        )

        r = self.client.get(reverse('members:payment_list'))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'Rupee One Person')

        self.assertEqual(self.client.get(reverse('members:dashboard')).status_code, 200)
        self.assertEqual(PaymentHistory.objects.count(), 1)
        self.assertEqual(MemberMembership.objects.count(), 1)
        self.assertEqual(PaymentHistory.all_objects.count(), 3)

    def test_hidden_member_absent_from_mobile_api(self):
        self._hide(self.uq)
        tok = self._token(self.staff)
        r = Client().get(reverse('mobile_api:member_search'), {'q': 'Person'}, HTTP_AUTHORIZATION=f'Bearer {tok}')
        names = {row['name'] for row in r.json()['results']}
        self.assertNotIn('Uq Hidden Person', names)
        self.assertIn('Plain Visible Person', names)
        r = Client().get(reverse('mobile_api:member_detail', args=[self.uq.pk]), HTTP_AUTHORIZATION=f'Bearer {tok}')
        self.assertEqual(r.status_code, 404)

    def test_staff_excel_skips_hidden_owner_backup_keeps_them(self):
        from openpyxl import load_workbook

        from members.excel_utils import generate_excel_file

        self._hide(self.uq)

        def _db_sheet(**kw):
            wb = load_workbook(generate_excel_file(all_members=True, **kw))
            ws = wb['Members DB']
            header = [c.value for c in ws[1]]
            rows = [[c.value for c in row] for row in ws.iter_rows(min_row=2)]
            return header, rows

        header, rows = _db_sheet()
        self.assertNotIn('is_hidden', header)
        self.assertNotIn('UQ-7', {r[1] for r in rows})

        header, rows = _db_sheet(include_hidden=True)
        idx = header.index('is_hidden')
        by_reg = {r[1]: r[idx] for r in rows}
        self.assertEqual(by_reg['UQ-7'], 'Yes')
        self.assertEqual(by_reg['A902'], 'No')

    # ── things that must keep working ─────────────────────────────────────────
    def test_punch_for_hidden_member_still_matches(self):
        from members.utils.punch_ingest import find_member_by_pin, ingest_punch

        self._hide(self.uq)
        self.assertEqual(find_member_by_pin('9900000701').pk, self.uq.pk)
        ingest_punch(pin='9900000701', punched_at=timezone.now(), device_sn='VAULTTESTSN', verify_type=15)
        self.assertTrue(PunchLog.all_objects.filter(member=self.uq).exists())
        self.assertFalse(PunchLog.objects.filter(member=self.uq).exists())
        self.assertTrue(AttendanceRecord.all_objects.filter(member=self.uq, date=timezone.localdate()).exists())

    def test_numbering_and_phone_never_reuse_hidden(self):
        from members.forms import MemberForm
        from members.utils.invoice_series import _seed_from_existing_payments
        from members.utils.reg_no_series import allocate_reg_no

        self._hide(self.uq, self.rs1)
        self.assertEqual(allocate_reg_no('UQ'), 'UQ-8')
        self.assertEqual(_seed_from_existing_payments('2099-00'), 1)
        self.assertEqual(allocate_reg_no('A'), 'A903')

        form = MemberForm(data={'first_name': 'Dup', 'phone': '+919900000701'})
        form.is_valid()
        self.assertIn('phone', form.errors)

    def test_side_tables_skip_hidden_member(self):
        from crm.models import Lead, LeadSource, LeadStatus
        from members.models import MemberSmsLog
        from members.utils.report_queries import message_send_log_rows

        today = timezone.localdate()
        for m in (self.uq, self.plain):
            MemberSmsLog.objects.create(member=m, kind='due', ref_key=f'due:{m.pk}', phone=m.phone)
        lead = Lead.objects.create(
            first_name='Converted', last_name='Ghost', phone='9900000701',
            source=LeadSource.objects.first(), status=LeadStatus.objects.first(),
            converted_to_member=self.uq,
        )
        self._hide(self.uq)

        names = {r['member'].name for r in message_send_log_rows(date_from=today, date_to=today)}
        self.assertEqual(names, {'Plain Visible Person'})
        self.assertFalse(Lead.objects.filter(pk=lead.pk).exists())
        self.assertTrue(Lead.all_objects.filter(pk=lead.pk).exists())

        self.client.force_login(self.owner)
        r = self.client.get(reverse('crm:lead_list'))
        self.assertNotContains(r, 'Ghost')
        self.assertEqual(self.client.get(reverse('crm:lead_detail', args=[lead.pk])).status_code, 404)

    def test_reset_vault_pin_command(self):
        from io import StringIO

        from django.core.management import call_command

        tok = self._unlocked_owner()
        dev_tok = self._token(self.developer)
        self._api('post', 'vault_set_pin', dev_tok, {'pin': '1357'})

        call_command('reset_vault_pin', '--email', 'vault_owner@example.com', stdout=StringIO())
        self.assertFalse(VaultPin.objects.filter(user=self.owner).exists())
        self.assertEqual(self._api('get', 'vault_candidates', tok).status_code, 403)
        self.assertFalse(self._api('get', 'vault_status', tok).json()['pin_set'])
        self.assertEqual(self._api('get', 'vault_candidates', dev_tok).status_code, 200)

        call_command('reset_vault_pin', stdout=StringIO())
        self.assertFalse(VaultPin.objects.exists())

    def test_no_real_notifications(self):
        tok = self._unlocked_owner()
        self._api('post', 'vault_hide', tok, {'select_all': True, 'uq': True})
        self.assertEqual(len(mail.outbox), 0)
