#!/usr/bin/env bash
set -euo pipefail

echo "==> Instalando dependencias"
pip install -r requirements.txt

echo "==> Recolectando estáticos"
python manage.py collectstatic --no-input

echo "==> Aplicando migraciones"
python manage.py migrate --no-input

echo "==> Sincronizando carta Monsterfood"
python manage.py seed_menu

if [ -n "${STAFF_USERNAME:-}" ] && [ -n "${STAFF_PASSWORD:-}" ]; then
  echo "==> Asegurando usuario de cocina/reparto"
  python manage.py ensure_staff
fi
