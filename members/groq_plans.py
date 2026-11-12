"""
AI plan client for member workout + diet plans (Chat Completions + structured outputs).
"""
from __future__ import annotations

import json
import logging
import re
import socket
from typing import Any

from django.conf import settings
from groq import APIConnectionError, APIStatusError, APITimeoutError, Groq, RateLimitError

logger = logging.getLogger(__name__)

# Schema for Structured Outputs (strict mode requires every property in `required`
# and additionalProperties: false on all objects).
PLAN_SCHEMA: dict[str, Any] = {
    'type': 'object',
    'additionalProperties': False,
    'properties': {
        'summary': {'type': 'string'},
        'workout': {
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'split_name': {'type': 'string'},
                'days_per_week': {'type': 'integer'},
                'sessions': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'additionalProperties': False,
                        'properties': {
                            'day_label': {'type': 'string'},
                            'focus': {'type': 'string'},
                            'warmup': {'type': 'string'},
                            'cooldown': {'type': 'string'},
                            'exercises': {
                                'type': 'array',
                                'items': {
                                    'type': 'object',
                                    'additionalProperties': False,
                                    'properties': {
                                        'name': {'type': 'string'},
                                        'sets': {'type': 'integer'},
                                        'reps': {'type': 'string'},
                                        'notes': {'type': 'string'},
                                    },
                                    'required': ['name', 'sets', 'reps', 'notes'],
                                },
                            },
                        },
                        'required': ['day_label', 'focus', 'warmup', 'cooldown', 'exercises'],
                    },
                },
                'progression_notes': {'type': 'string'},
            },
            'required': ['split_name', 'days_per_week', 'sessions', 'progression_notes'],
        },
        'diet': {
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'daily_calories': {'type': 'integer'},
                'macros': {
                    'type': 'object',
                    'additionalProperties': False,
                    'properties': {
                        'protein_g': {'type': 'integer'},
                        'carbs_g': {'type': 'integer'},
                        'fat_g': {'type': 'integer'},
                    },
                    'required': ['protein_g', 'carbs_g', 'fat_g'],
                },
                'meal_plan': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'additionalProperties': False,
                        'properties': {
                            'meal': {'type': 'string'},
                            'items': {
                                'type': 'array',
                                'items': {'type': 'string'},
                            },
                            'notes': {'type': 'string'},
                        },
                        'required': ['meal', 'items', 'notes'],
                    },
                },
                'hydration': {'type': 'string'},
                'tips': {
                    'type': 'array',
                    'items': {'type': 'string'},
                },
            },
            'required': ['daily_calories', 'macros', 'meal_plan', 'hydration', 'tips'],
        },
        'coach_notes': {'type': 'string'},
        'cautions': {
            'type': 'array',
            'items': {'type': 'string'},
        },
    },
    'required': ['summary', 'workout', 'diet', 'coach_notes', 'cautions'],
}


class PlanError(Exception):
    """Typed error for plan generation UX (no stack traces to staff)."""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


def check_internet(timeout: float = 3.0) -> bool:
    try:
        socket.create_connection(('1.1.1.1', 53), timeout=timeout)
        return True
    except OSError:
        try:
            socket.create_connection(('8.8.8.8', 53), timeout=timeout)
            return True
        except OSError:
            return False


def _get_groq_config() -> tuple[str, str, float]:
    api_key = (getattr(settings, 'GROQ_API_KEY', None) or '').strip()
    # Docs default / free-tier friendly production model
    model = (getattr(settings, 'GROQ_MODEL', None) or 'openai/gpt-oss-120b').strip()
    timeout = float(getattr(settings, 'GROQ_TIMEOUT_SECONDS', 90) or 90)
    return api_key, model, timeout


def _extract_json_object(text: str) -> dict[str, Any]:
    if not text or not str(text).strip():
        raise ValueError('empty content')
    raw = str(text).strip()
    fence = re.search(r'```(?:json)?\s*([\s\S]*?)```', raw, re.IGNORECASE)
    if fence:
        raw = fence.group(1).strip()
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    start = raw.find('{')
    end = raw.rfind('}')
    if start >= 0 and end > start:
        data = json.loads(raw[start : end + 1])
        if isinstance(data, dict):
            return data
    raise ValueError('no JSON object found')


def _is_valid_plan(plan: Any) -> bool:
    return isinstance(plan, dict) and 'workout' in plan and 'diet' in plan


def _map_api_error(exc: APIStatusError, model: str) -> PlanError:
    status = getattr(exc, 'status_code', None) or 0
    detail = ''
    try:
        body = getattr(exc, 'body', None) or {}
        if isinstance(body, dict):
            detail = (body.get('error') or {}).get('message') or ''
    except Exception:
        detail = str(exc)[:200]

    if status in (401, 403):
        return PlanError('auth', 'Plan service rejected the API key. Contact the developer.')
    if status == 429:
        return PlanError(
            'quota',
            'AI daily quota is over for today. Try again tomorrow, or contact the developer.',
        )
    if status == 404:
        return PlanError(
            'model',
            'Plan service model is not available. Contact the developer to update the configuration.',
        )
    if status >= 500:
        return PlanError('server', 'Plan service is temporarily unavailable. Try again shortly.')
    return PlanError(
        'server',
        f'Plan service returned an unexpected error (HTTP {status})'
        + (f': {detail}' if detail else '. Try again.'),
    )


def _diet_rules(diet_preference: str) -> str:
    """Hard diet constraints for the model (Indian gym context)."""
    pref = (diet_preference or '').strip().lower()
    if pref in ('veg', 'vegetarian'):
        return (
            'DIET RULE (Vegetarian — STRICT): Lacto-vegetarian only. '
            'Allowed: dairy (milk, curd, paneer, buttermilk, ghee), legumes, grains, vegetables, fruits, nuts, seeds, plant protein. '
            'FORBIDDEN: eggs (including egg whites), meat, chicken, fish, seafood, gelatin, non-veg stock. '
            'Do not suggest omelettes, egg whites, or any egg product.'
        )
    if pref in ('egg', 'eggetarian'):
        return (
            'DIET RULE (Eggetarian — STRICT): Eggs and dairy allowed. '
            'FORBIDDEN: meat, chicken, fish, seafood. Eggs and egg whites are OK.'
        )
    return (
        'DIET RULE (Non-vegetarian): Meat, chicken, fish, eggs, and dairy are allowed. '
        'Prefer common Indian options. Still avoid foods that conflict with injuries_notes.'
    )


def generate_plan_content(
    *,
    member_name: str,
    body: dict[str, Any],
    health_targets: dict[str, Any],
) -> tuple[dict[str, Any], str]:
    """
    Call Chat Completions with Structured Outputs and return (plan_json, model_used).
    """
    if not check_internet():
        raise PlanError(
            'offline',
            'No internet connection. Plan generation needs an internet connection.',
        )

    api_key, model, timeout = _get_groq_config()
    if not api_key:
        raise PlanError(
            'missing_key',
            'Plan generation is not configured. Contact the developer.',
        )

    days = int(body.get('workouts_per_week') or 4)
    diet_rule = _diet_rules(str(body.get('diet_preference') or ''))
    messages = [
        {
            'role': 'system',
            'content': (
                'You are a certified fitness coach writing practical gym plans for Indian adults. '
                'Respect diet preference and injuries. Do not invent medical claims. '
                'Use common Indian foods when possible. Keep exercise and meal lists concise. '
                f'{diet_rule}'
            ),
        },
        {
            'role': 'user',
            'content': (
                f'Create a {days}-day/week workout + diet plan for {member_name}.\n'
                f'Inputs: {json.dumps(body, ensure_ascii=False)}\n'
                f'{diet_rule}\n'
                'Every meal item must obey the DIET RULE above. If diet is vegetarian, never include eggs.\n'
                'Use these health targets exactly in diet.daily_calories and diet.macros: '
                f'{json.dumps({k: health_targets.get(k) for k in ("calories", "protein_g", "carbs_g", "fat_g", "goal")}, ensure_ascii=False)}\n'
                f'workout.sessions must have exactly {days} sessions.\n'
                'diet.meal_plan should include Breakfast, Lunch, Snack, Dinner.\n'
                'For vegetarian protein, prefer paneer, dal, curd, soya, sprouts, milk, whey/plant protein — not eggs.\n'
                'cautions must address any injuries_notes.'
            ),
        },
    ]

    client = Groq(api_key=api_key, timeout=timeout)

    # 1) Structured Outputs — strict mode (docs recommended for gpt-oss)
    # https://console.groq.com/docs/structured-outputs
    create_kwargs: dict[str, Any] = {
        'model': model,
        'messages': messages,
        'temperature': 0.3,
        'response_format': {
            'type': 'json_schema',
            'json_schema': {
                'name': 'member_fitness_plan',
                'strict': True,
                'schema': PLAN_SCHEMA,
            },
        },
    }
    if model.startswith('openai/gpt-oss'):
        create_kwargs['reasoning_effort'] = 'low'

    try:
        response = client.chat.completions.create(**create_kwargs)
        content = (response.choices[0].message.content or '').strip()
        plan = json.loads(content)
        if _is_valid_plan(plan):
            return plan, str(response.model or model)
        raise ValueError('incomplete plan')
    except PlanError:
        raise
    except RateLimitError as exc:
        raise _map_api_error(exc, model) from None
    except APITimeoutError:
        raise PlanError('timeout', 'Plan generation took too long. Try again in a moment.') from None
    except APIConnectionError:
        raise PlanError(
            'network',
            'Could not reach the plan service (network/DNS). Check internet and try again.',
        ) from None
    except APIStatusError as exc:
        # Fall through to JSON Object Mode on structured-output failures
        logger.warning('Structured Outputs failed; falling back to JSON Object Mode: %s', exc)
        if getattr(exc, 'status_code', None) in (401, 403, 404, 429) or (
            getattr(exc, 'status_code', None) or 0
        ) >= 500:
            raise _map_api_error(exc, model) from None
    except (json.JSONDecodeError, ValueError, KeyError, IndexError, TypeError) as exc:
        logger.warning('Strict structured parse failed: %s', exc)

    # 2) JSON Object Mode fallback (docs: Text Generation → Structured Outputs and JSON)
    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages
            + [
                {
                    'role': 'user',
                    'content': 'Return a single valid JSON object only matching the plan structure.',
                }
            ],
            temperature=0.3,
            response_format={'type': 'json_object'},
            **({'reasoning_effort': 'low'} if model.startswith('openai/gpt-oss') else {}),
        )
        content = response.choices[0].message.content or ''
        plan = _extract_json_object(content)
        if _is_valid_plan(plan):
            return plan, str(response.model or model)
    except RateLimitError as exc:
        raise _map_api_error(exc, model) from None
    except APITimeoutError:
        raise PlanError('timeout', 'Plan generation took too long. Try again in a moment.') from None
    except APIConnectionError:
        raise PlanError(
            'network',
            'Could not reach the plan service (network/DNS). Check internet and try again.',
        ) from None
    except APIStatusError as exc:
        raise _map_api_error(exc, model) from None
    except (json.JSONDecodeError, ValueError, KeyError, IndexError, TypeError):
        logger.warning('JSON Object Mode parse failed')

    raise PlanError(
        'invalid_json',
        'AI returned an invalid plan. Nothing was saved. Please generate again.',
    )
