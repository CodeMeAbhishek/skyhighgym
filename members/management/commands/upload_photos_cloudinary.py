"""
Upload existing local member photos to Cloudinary.

Finds members where:
  - photo (legacy ImageField) has a file, OR
  - photo_cloudinary_id is blank (meaning Cloudinary has no copy)

Uploads each via the standard member_photos pipeline (resize → JPEG → Cloudinary).
Skips members that already have photo_cloudinary_id set unless --force is passed.

Usage:
    py -3 manage.py upload_photos_cloudinary
    py -3 manage.py upload_photos_cloudinary --dry-run
    py -3 manage.py upload_photos_cloudinary --force   # re-upload even if id already set
"""
import io

from django.core.management.base import BaseCommand

from members.models import Member
from members.utils.member_photos import (
    cloudinary_configured,
    save_member_photo_from_upload,
)


class Command(BaseCommand):
    help = 'Upload local member photos to Cloudinary'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='List candidates without uploading')
        parser.add_argument('--force', action='store_true', help='Re-upload even if photo_cloudinary_id already set')

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        force   = options['force']

        if not cloudinary_configured():
            self.stderr.write(self.style.ERROR(
                'Cloudinary is not configured. Set MEMBER_PHOTOS_ENABLED=True and '
                'CLOUDINARY_CLOUD_NAME / API_KEY / API_SECRET in env, then retry.'
            ))
            return

        qs = Member.all_objects.exclude(photo='').exclude(photo=None)
        if not force:
            qs = qs.filter(photo_cloudinary_id='')

        total = qs.count()
        if total == 0:
            self.stdout.write(self.style.SUCCESS('No photos to upload.'))
            return

        self.stdout.write(f'Found {total} member(s) with local photos to upload.')
        if dry_run:
            for m in qs.order_by('reg_no'):
                self.stdout.write(f'  [{m.reg_no}] {m.name} — {m.photo.name}')
            self.stdout.write(self.style.WARNING('Dry run — nothing uploaded.'))
            return

        ok = failed = skipped = 0
        for m in qs.order_by('reg_no'):
            try:
                photo_file = m.photo
                photo_file.open('rb')
                file_bytes = photo_file.read()
                photo_file.close()
            except Exception as exc:
                self.stdout.write(self.style.WARNING(
                    f'  [{m.reg_no}] {m.name} — cannot read file: {exc}'
                ))
                skipped += 1
                continue

            self.stdout.write(f'  [{m.reg_no}] {m.name} ... ', ending='')
            success, err = save_member_photo_from_upload(m, io.BytesIO(file_bytes))
            if success:
                self.stdout.write(self.style.SUCCESS(f'OK ({m.photo_cloudinary_id})'))
                ok += 1
            else:
                self.stdout.write(self.style.ERROR(f'FAILED — {err}'))
                failed += 1

        self.stdout.write(
            f'\nDone. Uploaded: {ok}  Failed: {failed}  Skipped (unreadable): {skipped}'
        )
