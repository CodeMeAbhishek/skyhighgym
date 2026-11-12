#!/usr/bin/env bash
# Render (and similar PaaS) build script for VFG web deploy.
set -o errexit
set -o pipefail

python -m pip install --upgrade pip
python -m pip install -r requirements-web.txt

python manage.py collectstatic --noinput
python manage.py migrate --noinput
