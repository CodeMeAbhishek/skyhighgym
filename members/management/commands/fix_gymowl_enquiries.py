"""Replace fake follow-up Leads with real GymOWl enquiry export rows."""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from crm.bootstrap import ensure_crm_defaults
from crm.models import Lead, LeadFollowUp
from members.migration_gymowl.load import import_run
from members.migration_gymowl.normalize import normalize_from_exports, write_jsonl


class Command(BaseCommand):
    help = (
        'Delete follow-up-generated fake Enquiry leads, then import real '
        'GymOWl enquiry_open/closed (or enquiry.xlsx) from a RUN exports folder.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--run',
            default='RUN_20261128_170249',
            help='artifacts/gymowl-extract/RUN_* folder name',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Report counts only; do not write',
        )

    def handle(self, *args, **options):
        ensure_crm_defaults()
        run_name = options['run']
        dry = options['dry_run']
        root = Path('artifacts') / 'gymowl-extract' / run_name
        if not root.is_dir():
            root = Path(run_name)
        if not root.is_dir():
            raise CommandError(f'Run folder not found: {run_name}')

        exports = root / 'exports'
        if not exports.is_dir():
            raise CommandError(f'No exports/ under {root}')

        # Fake leads from prior followups.xlsx import
        fake_qs = Lead.all_objects.filter(
            Q(lead_type='Imported')
            | Q(notes__icontains='membership will be expired')
            | Q(notes__icontains='Birthday Wish')
            | Q(notes__icontains='renewal due on')
            | Q(notes__icontains='Membership ended on')
        ).filter(gymowl_enquiry_id__isnull=True)

        # Also catch remaining New/Walk-in batch with no gymowl id (legacy import)
        orphan_new = Lead.all_objects.filter(
            gymowl_enquiry_id__isnull=True,
            status__name='New',
            source__name='Walk-in',
        ).exclude(pk__in=fake_qs.values_list('pk', flat=True))

        delete_ids = list(fake_qs.values_list('pk', flat=True)) + list(
            orphan_new.values_list('pk', flat=True)
        )
        delete_ids = list(dict.fromkeys(delete_ids))

        fu_count = LeadFollowUp.objects.filter(lead_id__in=delete_ids).count()
        self.stdout.write(
            f'Fake/orphan leads to remove: {len(delete_ids)} '
            f'(follow-ups attached: {fu_count})'
        )

        data = normalize_from_exports(exports)
        enquiries = data.get('enquiries') or []
        open_n = sum(1 for e in enquiries if e.get('pipeline') == 'open')
        closed_n = sum(1 for e in enquiries if e.get('pipeline') == 'closed')
        self.stdout.write(
            f'Normalized enquiries: {len(enquiries)} (open={open_n}, closed={closed_n})'
        )
        if not enquiries:
            raise CommandError(
                'No enquiry rows found. Place enquiry_open.xlsx + enquiry_closed.xlsx '
                '(or enquiry.xlsx) under RUN exports/.'
            )

        if dry:
            self.stdout.write(self.style.WARNING('Dry run — no changes written'))
            return

        with transaction.atomic():
            # Cascade deletes follow-ups / notes / tasks via FK
            deleted, detail = Lead.all_objects.filter(pk__in=delete_ids).delete()
            self.stdout.write(f'Deleted lead graph: {deleted} rows ({detail})')

            norm_dir = root / 'normalized'
            norm_dir.mkdir(parents=True, exist_ok=True)
            write_jsonl(norm_dir / 'enquiries.jsonl', enquiries)

            # Load only enquiry portion via import_run's enquiry loop:
            # import_run also loads members etc. — call a focused helper instead.
            from members.migration_gymowl.load import (
                _ensure_lead_meta,
                _find_user_by_name,
                _score_from_lead_type,
                _split_name,
                _date,
            )
            from members.migration_gymowl.id_map import IdMap
            from django.utils import timezone
            from datetime import datetime

            idmap = IdMap.load(root)
            source, status_new, status_closed = _ensure_lead_meta()
            gender_map = {'male': 'M', 'female': 'F', 'other': 'O'}
            created = 0
            skipped = 0
            for row in enquiries:
                eid = row.get('gymowl_enquiry_id')
                if eid and Lead.all_objects.filter(gymowl_enquiry_id=eid).exists():
                    skipped += 1
                    continue
                name = (row.get('name') or 'Enquiry').strip() or 'Enquiry'
                first, last = _split_name(name)
                phone = (row.get('phone') or '').strip()
                pipeline = (row.get('pipeline') or 'open').strip().lower()
                status = status_closed if pipeline == 'closed' and status_closed else status_new
                lead_type = (row.get('lead_type') or '').strip()
                lead = Lead(
                    first_name=first[:50] or 'Unknown',
                    last_name=last[:50],
                    phone=phone[:15] if phone else '',
                    source=source,
                    status=status,
                    notes=(row.get('remark') or '')[:5000],
                    gym_services='Gym',
                    lead_type=lead_type[:80],
                    gender=gender_map.get((row.get('gender') or '').lower(), ''),
                    assigned_to=_find_user_by_name(row.get('handle_by') or ''),
                    gymowl_enquiry_id=eid,
                    score_tier=_score_from_lead_type(lead_type),
                )
                if eid:
                    lead.lead_id = str(eid)[:20]
                lead.save(skip_score_refresh=True)
                enq_date = _date(row.get('enquiry_date'))
                if enq_date:
                    aware = timezone.make_aware(
                        datetime.combine(enq_date, datetime.min.time()),
                        timezone.get_current_timezone(),
                    )
                    Lead.all_objects.filter(pk=lead.pk).update(created_at=aware)
                if eid:
                    idmap.leads[str(eid)] = lead.pk
                    idmap.record_join(
                        kind='enquiry', gymowl=str(eid), shg=lead.pk, via='enquiry_id'
                    )
                if phone:
                    idmap.leads_by_phone[phone] = lead.pk
                created += 1

            idmap.save(root)

        open_db = Lead.all_objects.filter(
            converted_to_member__isnull=True, status__is_final=False
        ).count()
        closed_db = Lead.all_objects.filter(
            Q(converted_to_member__isnull=False) | Q(status__is_final=True)
        ).count()
        self.stdout.write(self.style.SUCCESS(
            f'Imported {created} enquiries (skipped {skipped}). '
            f'DB now open={open_db} closed={closed_db} total={Lead.all_objects.count()}'
        ))
