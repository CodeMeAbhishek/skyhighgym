from members.models import PunchLog, Device
from django.utils import timezone

d = Device.objects.get(serial_number='NCD8250200429')
print(f'429 last_seen_at : {d.last_seen_at}')
print(f'429 pending_cmd  : {d.pending_command!r}')

cnt = PunchLog.objects.filter(device_sn='NCD8250200429').count()
print(f'Punches from 429 : {cnt}')

for p in PunchLog.objects.filter(device_sn='NCD8250200429').order_by('-punched_at')[:5]:
    print(f'  {p.punched_at}  pin={p.pin}  verify={p.verify_type}  member={p.member}')

# Also check 425 latest punch for comparison
p425 = PunchLog.objects.filter(device_sn='NCD8250200425').order_by('-punched_at').first()
print(f'\n425 most recent punch: {p425.punched_at if p425 else "none"}')
