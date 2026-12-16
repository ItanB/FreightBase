#!/bin/sh
set -e
python manage.py collectstatic --noinput
python manage.py migrate --noinput
exec uvicorn FreightDBase.asgi:application --host 0.0.0.0 --port "$PORT"