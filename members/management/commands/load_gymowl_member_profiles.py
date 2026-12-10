"""Fill SHG member profiles from a GET-only GymOWl profile extract.

Reads artifacts/.../raw/member_profiles/profiles.jsonl and updates matching
members (by phone) with address, emergency contact, marital status, anniversary,
firm/GST, Aadhaar number, vaccination flag, and files. Profile photos are
uploaded to Cloudinary when a URL is present and the member has no photo yet.

Does not call GymOWl write APIs and does not send device commands.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError

from members.models import Member
from members.utils.phone import normalize_member_phone


def _date(raw):
    text = str(raw or '').strip()[:10]
    if not text or text.startswith('0000'):
        return None
    for fmt in ('%Y-%m-%d', '%d-%m-%Y'):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _gender(raw):
    val = str(raw or '').strip().lower()
    if val in ('1', 'm', 'male'):
        return Member.GENDER_MALE
    if val in ('2', 'f', 'female'):
        return Member.GENDER_FEMALE
    return ''


def _marital(raw):
    val = str(raw or '').strip().lower()
    if val in ('1', 'single'):
        return Member.MARITAL_SINGLE
    if val in ('2', 'married'):
        return Member.MARITAL_MARRIED
    return ''


def _truthy(raw):
    return str(raw or '').strip().lower() in ('1', 'true', 'yes')


def _download(url: str, timeout: int = 30) -> bytes | None:
    if not url or not str(url).startswith('http'):
        return None
    req = Request(url, headers={'User-Agent': 'SHG-profile-import'})
    with urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    return data if data else None


class Command(BaseCommand):
    help = 'Load GymOWl member profile fields, photos, and documents into SHG.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--jsonl',
            default='artifacts/gymowl-extract/RUN_20261128_170249/raw/member_profiles/profiles.jsonl',
        )
        parser.add_argument('--limit', type=int, default=0)
        parser.add_argument('--skip-photos', action='store_true')
        parser.add_argument('--skip-files', action='store_true')

    def handle(self, *args, **options):
        path = Path(options['jsonl'])
        if not path.is_file():
            raise CommandError(f'Missing extract file: {path}')

        by_phone = {}
        for member in Member.all_objects.all().only(
            'id', 'phone', 'address', 'email', 'dob', 'gender',
            'emergency_contact_name', 'emergency_contact_number',
            'marital_status', 'anniversary_date', 'firm_name', 'firm_address',
            'firm_employee_name', 'gstin', 'aadhaar_number', 'is_vaccinated',
            'has_aadhaar_card', 'photo_cloudinary_id', 'is_device_blocked',
        ):
            if member.phone:
                by_phone[member.phone] = member

        stats = {
            'rows': 0, 'matched': 0, 'updated': 0, 'unmatched': 0,
            'photos': 0, 'photo_fail': 0, 'aadhaar_files': 0, 'vaccine_files': 0,
            'address': 0,
        }
        limit = options['limit'] or 0

        for line in path.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            if limit and stats['rows'] >= limit:
                break
            stats['rows'] += 1
            row = json.loads(line)
            member_raw = row.get('member') or {}
            phone_raw = member_raw.get('mobile_number') or member_raw.get('mobileNumber')
            try:
                phone = normalize_member_phone(phone_raw)
            except ValueError:
                phone = None
            member = by_phone.get(phone) if phone else None
            if not member:
                stats['unmatched'] += 1
                continue
            stats['matched'] += 1
            changed = self._apply_fields(member, member_raw, stats)
            if changed:
                member.save()
                stats['updated'] += 1
            if not options['skip_photos']:
                self._apply_photo(member, member_raw.get('profile_pic'), stats)
            if not options['skip_files']:
                self._apply_file(member, 'aadhaar_document', 'has_aadhaar_card', member_raw.get('aadhar_file'), stats, 'aadhaar_files')
                self._apply_file(member, 'vaccination_document', 'is_vaccinated', member_raw.get('vaccine_file'), stats, 'vaccine_files')

        self.stdout.write(json.dumps(stats, indent=2))

    def _apply_fields(self, member: Member, src: dict, stats: dict) -> bool:
        changed = False

        def fill(attr, value):
            nonlocal changed
            if value in (None, '', []):
                return
            current = getattr(member, attr)
            if current not in (None, '', []):
                return
            setattr(member, attr, value)
            changed = True

        address = (src.get('address') or '').strip()
        if address and not (member.address or '').strip():
            member.address = address
            changed = True
            stats['address'] += 1
        fill('email', (src.get('email') or '').strip() or None)
        fill('gender', _gender(src.get('gender')))
        fill('dob', _date(src.get('birth_date') or src.get('birthDate')))
        fill('emergency_contact_name', (src.get('emergency_contact_person') or '').strip())
        fill('emergency_contact_number', (src.get('emergency_contact_number') or '').strip())
        fill('marital_status', _marital(src.get('marital_status') or src.get('maritalStatus')))
        fill('anniversary_date', _date(src.get('aniversary_date') or src.get('aniversaryDate')))
        fill('firm_name', (src.get('firm_name') or '').strip())
        fill('firm_address', (src.get('firm_address') or '').strip())
        fill('firm_employee_name', (src.get('firm_billing_name') or '').strip())
        fill('gstin', (src.get('firm_gst_no') or '').strip())
        aadhaar = ''.join(ch for ch in str(src.get('aadharNo') or '') if ch.isdigit())
        if len(aadhaar) == 12:
            fill('aadhaar_number', aadhaar)
            if member.has_aadhaar_card is None:
                member.has_aadhaar_card = True
                changed = True
        if member.is_vaccinated is None and src.get('is_vaccinated') not in (None, ''):
            member.is_vaccinated = _truthy(src.get('is_vaccinated'))
            changed = True
        return changed

    def _apply_photo(self, member: Member, url, stats: dict) -> None:
        if not url or (member.photo_cloudinary_id or '').strip() or member.photo:
            return
        try:
            data = _download(url)
            if not data:
                stats['photo_fail'] += 1
                return
            from members.utils.member_photos import (
                cloudinary_configured,
                resize_image_to_jpeg,
                save_member_photo_from_upload,
            )
            blob = ContentFile(data, name='profile.jpg')
            if cloudinary_configured():
                ok, _msg = save_member_photo_from_upload(member, blob)
                if ok:
                    stats['photos'] += 1
                else:
                    stats['photo_fail'] += 1
                return
            jpeg = resize_image_to_jpeg(blob)
            member.photo.save(f'{member.reg_no}.jpg', jpeg, save=True)
            stats['photos'] += 1
        except Exception:
            stats['photo_fail'] += 1

    def _apply_file(self, member, field, flag, url, stats, stat_key) -> None:
        if not url or getattr(member, field):
            return
        try:
            data = _download(url)
            if not data:
                return
            name = str(url).rstrip('/').split('/')[-1] or 'document'
            getattr(member, field).save(name[:80], ContentFile(data), save=False)
            if flag == 'has_aadhaar_card':
                member.has_aadhaar_card = True
            if flag == 'is_vaccinated':
                member.is_vaccinated = True
            member.save()
            stats[stat_key] += 1
        except Exception:
            return
