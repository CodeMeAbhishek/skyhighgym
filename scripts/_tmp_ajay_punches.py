from members.models import PunchLog
from django.utils import timezone
import datetime

pin = '9979293610'

# All punches today for this PIN across both devices
punches = PunchLog.objects.filter(
    pin=pin,
).order_by('-punched_at')[:20]

print(f'Last 20 punches for PIN {pin}:')
print(f'{"Time":<30} {"Device SN":<20} {"Verify":<8} {"Member"}')
print('-' * 80)
for p in punches:
    print(f'{str(p.punched_at):<30} {str(p.device_sn):<20} {str(p.verify_type):<8} {p.member or "unmapped"}')
