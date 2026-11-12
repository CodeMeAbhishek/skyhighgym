"""
Persist selected settings back into the active .env file (desktop / EXE friendly).
"""

import os
import re
import sys
from pathlib import Path

from django.conf import settings


def resolve_env_path():
    """Locate the .env file currently used (EXE dir preferred when frozen)."""
    candidates = []
    if getattr(sys, 'frozen', False):
        candidates.append(Path(os.path.dirname(sys.executable)) / '.env')
    candidates.extend([
        Path(settings.BASE_DIR) / '.env',
        Path.cwd() / '.env',
    ])
    for path in candidates:
        if path.exists():
            return path
    # Create next to BASE_DIR if missing
    return Path(settings.BASE_DIR) / '.env'


def upsert_env_value(key, value, env_path=None):
    """
    Set KEY=value in .env (create file/key if needed) and update os.environ + Django settings attr if present.
    Returns the path written.
    """
    path = Path(env_path) if env_path else resolve_env_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    lines = []
    if path.exists():
        lines = path.read_text(encoding='utf-8').splitlines()

    pattern = re.compile(rf'^\s*{re.escape(key)}\s*=')
    replaced = False
    new_lines = []
    for line in lines:
        if pattern.match(line):
            new_lines.append(f'{key}={value}')
            replaced = True
        else:
            new_lines.append(line)
    if not replaced:
        if new_lines and new_lines[-1].strip():
            new_lines.append('')
        new_lines.append(f'{key}={value}')

    path.write_text('\n'.join(new_lines) + '\n', encoding='utf-8')
    os.environ[key] = value
    if hasattr(settings, key):
        setattr(settings, key, value)
    return path
