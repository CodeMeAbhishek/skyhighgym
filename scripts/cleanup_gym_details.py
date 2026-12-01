"""Remove the old config flags block from gym_details_settings.html."""
import pathlib

f = pathlib.Path(r'members/templates/members/gym_details_settings.html')
content = f.read_text(encoding='utf-8')

MARKER_START = '        {# \u2500\u2500 PLACEHOLDER (never reached - kept to avoid removing the card below) \u2500\u2500 #}'
SAVE_MARKER = '        <div class="mt-3 mb-4 d-flex flex-wrap gap-2">'

s = content.find(MARKER_START)
e = content.find(SAVE_MARKER)

if s != -1 and e != -1 and e > s:
    content = content[:s] + content[e:]
    f.write_text(content, encoding='utf-8')
    print(f'Done. Removed {e-s} characters.')
else:
    print(f'Markers not found: start={s}, end={e}')
    print('Content around 250:', repr(content[content.find('PLACEHOLDER'):content.find('PLACEHOLDER')+100]))
