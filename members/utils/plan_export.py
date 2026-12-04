"""Helpers for member plan PDF / WhatsApp export."""
from __future__ import annotations


def _ascii_plain(text: str) -> str:
    """Normalize fancy punctuation for clean WhatsApp paste."""
    if not text:
        return ''
    replacements = {
        '\u00a0': ' ',
        '\u202f': ' ',
        '\u2010': '-',
        '\u2011': '-',
        '\u2012': '-',
        '\u2013': '-',
        '\u2014': '-',
        '\u2212': '-',
        '\u00d7': 'x',
        '\u2018': "'",
        '\u2019': "'",
        '\u201c': '"',
        '\u201d': '"',
        '\u2026': '...',
        '\u2248': '~',
        '\u00b7': '|',
    }
    out = str(text)
    for src, dst in replacements.items():
        out = out.replace(src, dst)
    return out.strip()


def _item_label(item) -> str:
    """Normalize a meal item that may be a string or {item/name, macros} dict."""
    if item is None:
        return ''
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        label = item.get('item') or item.get('name') or item.get('food') or ''
        bits = []
        for key, suffix in (('protein_g', 'P'), ('carbs_g', 'C'), ('fat_g', 'F')):
            val = item.get(key)
            if val is not None and val != '':
                bits.append(f'{val}g {suffix}')
        if bits and label:
            return f"{label} ({' / '.join(bits)})"
        return str(label or item).strip()
    return str(item).strip()


def normalize_meal_plan(meal_plan) -> list[dict]:
    """
    Normalize diet.meal_plan into a list of {meal, items, notes}.

    Supported shapes:
    - list[{meal, items, notes}]  (schema expected by prompts)
    - dict[meal_name -> items list|string]  (some model responses)
    - list[str]  (plain meal lines)
    """
    if not meal_plan:
        return []

    meals: list[dict] = []
    if isinstance(meal_plan, dict):
        for meal_name, items in meal_plan.items():
            if isinstance(items, list):
                item_labels = [_item_label(x) for x in items if _item_label(x)]
            elif isinstance(items, str):
                item_labels = [items.strip()] if items.strip() else []
            elif isinstance(items, dict):
                # Nested single meal object under a key
                item_labels = [_item_label(x) for x in (items.get('items') or []) if _item_label(x)]
                meals.append({
                    'meal': str(meal_name),
                    'items': item_labels or ([_item_label(items)] if _item_label(items) else []),
                    'notes': items.get('notes') or '',
                })
                continue
            else:
                item_labels = [_item_label(items)] if _item_label(items) else []
            meals.append({'meal': str(meal_name), 'items': item_labels, 'notes': ''})
        return meals

    if isinstance(meal_plan, list):
        for entry in meal_plan:
            if isinstance(entry, str):
                meals.append({'meal': 'Meal', 'items': [entry.strip()], 'notes': ''})
            elif isinstance(entry, dict):
                raw_items = entry.get('items')
                if raw_items is None and (entry.get('item') or entry.get('name')):
                    raw_items = [entry]
                if isinstance(raw_items, str):
                    item_labels = [raw_items.strip()] if raw_items.strip() else []
                else:
                    item_labels = [_item_label(x) for x in (raw_items or []) if _item_label(x)]
                meals.append({
                    'meal': entry.get('meal') or entry.get('name') or 'Meal',
                    'items': item_labels,
                    'notes': entry.get('notes') or '',
                })
        return meals

    return []


def normalize_plan_content(content) -> dict:
    """Return a display-safe copy of plan_json with stable workout/diet shapes."""
    if not isinstance(content, dict):
        return {}
    out = dict(content)
    workout = out.get('workout')
    if isinstance(workout, dict):
        workout = dict(workout)
        sessions = []
        for session in workout.get('sessions') or []:
            if not isinstance(session, dict):
                continue
            s = dict(session)
            if not s.get('day_label'):
                s['day_label'] = s.get('day') or s.get('focus') or 'Session'
            exercises = []
            for ex in s.get('exercises') or []:
                if isinstance(ex, str):
                    exercises.append({'name': ex, 'sets': '', 'reps': '', 'notes': ''})
                elif isinstance(ex, dict):
                    exercises.append(ex)
            s['exercises'] = exercises
            sessions.append(s)
        workout['sessions'] = sessions
        if not workout.get('split_name'):
            spw = workout.get('sessions_per_week')
            workout['split_name'] = f'{spw}-day plan' if spw else 'Workout'
        out['workout'] = workout

    diet = out.get('diet')
    if isinstance(diet, dict):
        diet = dict(diet)
        diet['meal_plan'] = normalize_meal_plan(diet.get('meal_plan'))
        tips = diet.get('tips')
        if isinstance(tips, str) and tips.strip():
            diet['tips'] = [tips.strip()]
        elif not isinstance(tips, list):
            diet['tips'] = []
        # Promote free-form diet notes into tips when tips are empty
        if not diet['tips'] and diet.get('notes'):
            note = diet.get('notes')
            diet['tips'] = [note] if isinstance(note, str) else [str(x) for x in note]
        out['diet'] = diet
    return out


def build_full_plan_text(*, member, plan, gym_name: str = 'SHG') -> str:
    """Full plan text for clipboard paste into WhatsApp (no URL length limit)."""
    content = normalize_plan_content(plan.plan_json or {})
    health = plan.health_targets or {}
    kind = getattr(plan, 'kind', None) or 'combined'
    kind_title = {
        'workout': 'Workout Plan',
        'diet': 'Diet Plan',
        'combined': 'Member Plan (legacy)',
    }.get(kind, 'Member Plan')
    lines: list[str] = [
        f'*{gym_name} - {kind_title}*',
        f'{member.reg_no} - {member.name}',
        f'Date: {plan.created_at.strftime("%d-%m-%Y")}',
        '',
    ]
    if content.get('summary'):
        lines.append(_ascii_plain(content['summary']))
        lines.append('')

    lines.extend([
        '*Health targets*',
        f"BMR (Basal Metabolic Rate): {health.get('bmr', '-')} kcal/day",
        f"TDEE (Total Daily Energy Expenditure): {health.get('tdee', '-')} kcal/day",
        f'Goal calories: {plan.calories} kcal/day',
        f'Protein {plan.protein_g}g | Carbs {plan.carbs_g}g | Fat {plan.fat_g}g',
        '',
    ])

    show_workout = kind in ('workout', 'combined')
    show_diet = kind in ('diet', 'combined')

    workout = content.get('workout') or {}
    if show_workout and workout:
        lines.append(f"*{_ascii_plain(workout.get('split_name') or 'Workout')}*")
        if workout.get('progression_notes'):
            lines.append(_ascii_plain(workout['progression_notes']))
        for session in workout.get('sessions') or []:
            if not isinstance(session, dict):
                continue
            lines.append('')
            lines.append(f"*{_ascii_plain(session.get('day_label') or session.get('focus') or 'Session')}*")
            for ex in session.get('exercises') or []:
                if not isinstance(ex, dict):
                    lines.append(f'- {_ascii_plain(ex)}')
                    continue
                note = f" ({_ascii_plain(ex.get('notes'))})" if ex.get('notes') else ''
                lines.append(
                    f"- {_ascii_plain(ex.get('name'))} - {ex.get('sets')}x{_ascii_plain(str(ex.get('reps') or ''))}{note}"
                )
        lines.append('')

    diet = content.get('diet') or {}
    if show_diet and diet:
        lines.append('*Diet*')
        if diet.get('hydration'):
            lines.append(_ascii_plain(diet['hydration']))
        for meal in diet.get('meal_plan') or []:
            if not isinstance(meal, dict):
                lines.append(f'- {_ascii_plain(meal)}')
                continue
            lines.append('')
            lines.append(f"*{_ascii_plain(meal.get('meal') or 'Meal')}*")
            for item in meal.get('items') or []:
                lines.append(f'- {_ascii_plain(item)}')
            if meal.get('notes'):
                lines.append(_ascii_plain(meal['notes']))
        if diet.get('tips'):
            lines.append('')
            lines.append('*Tips*')
            for tip in diet['tips']:
                lines.append(f'- {_ascii_plain(tip)}')
        lines.append('')

    if content.get('coach_notes'):
        lines.append('*Coach notes*')
        lines.append(_ascii_plain(content['coach_notes']))
        lines.append('')

    if content.get('cautions'):
        lines.append('*Cautions*')
        for c in content['cautions']:
            lines.append(f'- {_ascii_plain(c)}')
        lines.append('')

    lines.append('_Estimates only - not medical advice._')
    return '\n'.join(lines).strip()


def whatsapp_chat_url(phone: str | None = None) -> str:
    """Open WhatsApp chat only (paste full plan from clipboard)."""
    digits = ''.join(ch for ch in (phone or '') if ch.isdigit())
    if len(digits) == 10:
        digits = '91' + digits
    if 11 <= len(digits) <= 15:
        return f'https://wa.me/{digits}'
    return 'https://wa.me/'


def plan_pdf_filename(member, plan) -> str:
    safe_reg = ''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in str(member.reg_no))
    return f'plan_{safe_reg}_{plan.pk}.pdf'


def plan_docx_filename(member, plan) -> str:
    safe_reg = ''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in str(member.reg_no))
    return f'plan_{safe_reg}_{plan.pk}.docx'


def _add_docx_hyperlink(paragraph, url: str, text: str | None = None):
    """Add a clickable hyperlink run to a python-docx paragraph."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    label = text or url
    part = paragraph.part
    r_id = part.relate_to(
        url,
        'http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink',
        is_external=True,
    )
    hyperlink = OxmlElement('w:hyperlink')
    hyperlink.set(qn('r:id'), r_id)

    new_run = OxmlElement('w:r')
    r_pr = OxmlElement('w:rPr')

    color = OxmlElement('w:color')
    color.set(qn('w:val'), '0563C1')
    r_pr.append(color)

    underline = OxmlElement('w:u')
    underline.set(qn('w:val'), 'single')
    r_pr.append(underline)

    new_run.append(r_pr)
    text_el = OxmlElement('w:t')
    text_el.text = label
    new_run.append(text_el)
    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)
    return paragraph


def build_plan_docx_bytes(*, member, plan, gym_name: str = 'SHG', sources=None, disclaimer: str = '') -> bytes:
    """Build a client-friendly .docx for the saved member plan."""
    from io import BytesIO

    from docx import Document
    from docx.shared import Pt
    from members.plan_math import SOURCES, DISCLAIMER

    content = normalize_plan_content(plan.plan_json or {})
    health = plan.health_targets or {}
    sources = sources if sources is not None else SOURCES
    disclaimer = disclaimer or DISCLAIMER
    kind = getattr(plan, 'kind', None) or 'combined'
    kind_title = {
        'workout': 'Workout Plan',
        'diet': 'Diet Plan',
        'combined': 'Member Plan (legacy)',
    }.get(kind, 'Member Plan')
    show_workout = kind in ('workout', 'combined')
    show_diet = kind in ('diet', 'combined')

    doc = Document()
    style = doc.styles['Normal']
    style.font.name = 'Calibri'
    style.font.size = Pt(11)

    doc.add_heading(f'{gym_name} — {kind_title}', level=1)
    doc.add_paragraph(f'{member.reg_no} — {member.name}')
    doc.add_paragraph(f'Date: {plan.created_at.strftime("%d-%m-%Y %H:%M")}')
    if member.phone:
        doc.add_paragraph(f'Phone: {member.phone}')
    if member.email:
        doc.add_paragraph(f'Email: {member.email}')

    if content.get('summary'):
        doc.add_paragraph(_ascii_plain(content['summary']))

    doc.add_heading('Health targets', level=2)
    doc.add_paragraph(f"BMR (Basal Metabolic Rate): {health.get('bmr', '—')} kcal/day")
    doc.add_paragraph(f"TDEE (Total Daily Energy Expenditure): {health.get('tdee', '—')} kcal/day")
    doc.add_paragraph(f'Goal calories: {plan.calories} kcal/day')
    doc.add_paragraph(
        f'Protein: {plan.protein_g} g · Carbs (Carbohydrates): {plan.carbs_g} g · Fat: {plan.fat_g} g'
    )
    if health.get('goal_calorie_label'):
        doc.add_paragraph(
            f"{_ascii_plain(health['goal_calorie_label'])} · activity x{health.get('activity_factor', '')}"
        )

    body = plan.body_snapshot or {}
    if body:
        doc.add_heading('Inputs used', level=2)
        doc.add_paragraph(
            f"Age {body.get('age')} · {body.get('sex')} · {body.get('height_cm')} cm · "
            f"{body.get('weight_kg')} kg · Goal: {body.get('goal')} · "
            f"Equipment: {body.get('equipment')} · Diet: {body.get('diet_preference')} · "
            f"{body.get('workouts_per_week')} days/week"
        )
        if body.get('injuries_notes'):
            doc.add_paragraph(f"Notes: {_ascii_plain(body['injuries_notes'])}")

    workout = content.get('workout') or {}
    if show_workout and workout:
        doc.add_heading(_ascii_plain(workout.get('split_name') or 'Workout'), level=2)
        if workout.get('progression_notes'):
            doc.add_paragraph(_ascii_plain(workout['progression_notes']))
        for session in workout.get('sessions') or []:
            doc.add_heading(
                _ascii_plain(session.get('day_label') or session.get('focus') or 'Session'),
                level=3,
            )
            if session.get('focus'):
                doc.add_paragraph(f"Focus: {_ascii_plain(session['focus'])}")
            if session.get('warmup'):
                doc.add_paragraph(f"Warm-up: {_ascii_plain(session['warmup'])}")
            for ex in session.get('exercises') or []:
                note = f" ({_ascii_plain(ex.get('notes'))})" if ex.get('notes') else ''
                doc.add_paragraph(
                    f"{_ascii_plain(ex.get('name'))} — {ex.get('sets')}x{_ascii_plain(str(ex.get('reps') or ''))}{note}",
                    style='List Bullet',
                )
            if session.get('cooldown'):
                doc.add_paragraph(f"Cool-down: {_ascii_plain(session['cooldown'])}")

    diet = content.get('diet') or {}
    if show_diet and diet:
        doc.add_heading('Diet', level=2)
        if diet.get('hydration'):
            doc.add_paragraph(_ascii_plain(diet['hydration']))
        for meal in diet.get('meal_plan') or []:
            doc.add_heading(_ascii_plain(meal.get('meal') or 'Meal'), level=3)
            for item in meal.get('items') or []:
                doc.add_paragraph(_ascii_plain(item), style='List Bullet')
            if meal.get('notes'):
                doc.add_paragraph(_ascii_plain(meal['notes']))
        if diet.get('tips'):
            doc.add_heading('Tips', level=3)
            for tip in diet['tips']:
                doc.add_paragraph(_ascii_plain(tip), style='List Bullet')

    if content.get('coach_notes'):
        doc.add_heading('Coach notes', level=2)
        doc.add_paragraph(_ascii_plain(content['coach_notes']))

    if content.get('cautions'):
        doc.add_heading('Cautions', level=2)
        for c in content['cautions']:
            doc.add_paragraph(_ascii_plain(c), style='List Bullet')

    doc.add_heading('How we calculated this', level=2)
    if health.get('bmr_formula_display'):
        doc.add_paragraph(
            f"BMR — Basal Metabolic Rate: {_ascii_plain(health['bmr_formula_display'])} → "
            f"{health.get('bmr')} kcal/day"
        )
    if health.get('tdee_formula_display'):
        doc.add_paragraph(
            f"TDEE — Total Daily Energy Expenditure: {_ascii_plain(health['tdee_formula_display'])} → "
            f"{health.get('tdee')} kcal/day"
        )
    if health.get('goal_calorie_label'):
        doc.add_paragraph(_ascii_plain(health['goal_calorie_label']))

    doc.add_heading('Sources', level=2)
    for s in sources or []:
        title = _ascii_plain(s.get('title') or 'Source')
        citation = _ascii_plain(s.get('citation') or '')
        url = (s.get('url') or '').strip()
        p = doc.add_paragraph()
        run = p.add_run(title)
        run.bold = True
        if citation:
            doc.add_paragraph(citation)
        if url:
            link_p = doc.add_paragraph()
            _add_docx_hyperlink(link_p, url, url)

    doc.add_paragraph('')
    doc.add_paragraph(_ascii_plain(disclaimer))
    doc.add_paragraph(f'Generated by {gym_name}')

    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()
