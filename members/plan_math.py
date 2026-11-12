"""
Local health-target calculations for member plans.

Formulas and citations are shown in the UI / PDF. Values are estimates only
and are not medical advice.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any


ACTIVITY_FACTORS = {
    1: 1.2,
    2: 1.375,
    3: 1.55,
    4: 1.725,
    5: 1.9,
}

ACTIVITY_LABELS = {
    1: 'Sedentary',
    2: 'Lightly active',
    3: 'Moderately active',
    4: 'Active',
    5: 'Very active',
}

GOAL_CALORIE_ADJUST = {
    'fat_loss': (-0.15, '≈ −15% from TDEE (estimate)'),
    'maintain': (0.0, '≈ maintenance (0% from TDEE)'),
    'muscle_gain': (0.10, '≈ +10% from TDEE (estimate)'),
}

SOURCES = [
    {
        'id': 'mifflin',
        'title': 'Mifflin–St Jeor equation (BMR — Basal Metabolic Rate)',
        'citation': (
            'Mifflin MD, St Jeor ST, Hill LA, Scott BJ, Daugherty SA, Koh YO. '
            'A new predictive equation for resting energy expenditure in healthy individuals. '
            'Am J Clin Nutr. 1990;51(2):241–247. PMID: 2305711.'
        ),
        'url': 'https://pubmed.ncbi.nlm.nih.gov/2305711/',
    },
    {
        'id': 'activity',
        'title': 'Activity multipliers (TDEE — Total Daily Energy Expenditure)',
        'citation': (
            'Standard Harris–Benedict / Mifflin activity factors commonly used in '
            'clinical and coaching practice (sedentary 1.2 through very active 1.9).'
        ),
        'url': 'https://en.wikipedia.org/wiki/Harris-Benedict_equation',
    },
    {
        'id': 'protein',
        'title': 'Protein intake range (ISSN — International Society of Sports Nutrition)',
        'citation': (
            'Jäger R, et al. International Society of Sports Nutrition Position Stand: '
            'protein and exercise. J Int Soc Sports Nutr. 2017;14:20. '
            'Suggests ~1.6–2.2 g/kg for most exercising individuals.'
        ),
        'url': 'https://jissn.biomedcentral.com/articles/10.1186/s12970-017-0177-8',
    },
]

DISCLAIMER = (
    'These figures are general estimates for healthy adults and are not medical advice. '
    'Adjust for clinical conditions, medications, or under professional supervision.'
)


def _f(value: Any) -> float:
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def mifflin_st_jeor_bmr(*, weight_kg: float, height_cm: float, age: int, sex: str) -> float:
    """BMR (kcal/day) via Mifflin–St Jeor."""
    base = 10.0 * weight_kg + 6.25 * height_cm - 5.0 * age
    if sex == 'female':
        return base - 161.0
    return base + 5.0


def compute_health_targets(
    *,
    age: int,
    sex: str,
    height_cm: float | Decimal,
    weight_kg: float | Decimal,
    goal: str,
    activity_level: int,
) -> dict[str, Any]:
    """Return calories, macros, and display metadata for UI/PDF."""
    w = _f(weight_kg)
    h = _f(height_cm)
    activity_level = int(activity_level)
    factor = ACTIVITY_FACTORS.get(activity_level, 1.55)
    bmr = mifflin_st_jeor_bmr(weight_kg=w, height_cm=h, age=int(age), sex=sex)
    tdee = bmr * factor

    adj, goal_label = GOAL_CALORIE_ADJUST.get(goal, (0.0, 'maintenance'))
    calories = tdee * (1.0 + adj)

    # Mid-range protein target within ISSN 1.6–2.2 g/kg
    protein_g_per_kg = 1.8 if goal != 'muscle_gain' else 2.0
    protein_g = protein_g_per_kg * w
    fat_kcal = calories * 0.25
    fat_g = fat_kcal / 9.0
    carb_kcal = max(0.0, calories - (protein_g * 4.0) - fat_kcal)
    carbs_g = carb_kcal / 4.0

    bmr_formula = (
        f'10×{w:.1f} + 6.25×{h:.1f} − 5×{age} {"− 161" if sex == "female" else "+ 5"}'
    )

    return {
        'bmr': round(bmr),
        'tdee': round(tdee),
        'calories': round(calories),
        'protein_g': round(protein_g),
        'carbs_g': round(carbs_g),
        'fat_g': round(fat_g),
        'activity_factor': factor,
        'activity_level': activity_level,
        'activity_label': ACTIVITY_LABELS.get(activity_level, ''),
        'goal': goal,
        'goal_calorie_label': goal_label,
        'protein_g_per_kg': protein_g_per_kg,
        'fat_calorie_pct': 25,
        'bmr_formula_display': bmr_formula,
        'tdee_formula_display': f'BMR × {factor}',
        'sources': SOURCES,
        'disclaimer': DISCLAIMER,
        'inputs': {
            'age': int(age),
            'sex': sex,
            'height_cm': round(h, 1),
            'weight_kg': round(w, 1),
            'goal': goal,
            'activity_level': activity_level,
        },
    }
