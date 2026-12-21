"""Внешний read-only API записей для калькулятора партнёра (v40–v41).

Только чтение: поддерживается исключительно GET (и OPTIONS для CORS-preflight).
Аутентификация — секретный токен в заголовке Authorization: Bearer <token>;
токен задаётся переменной окружения FREIGHT_API_TOKEN, без него API отключён
(404). Состав отдаваемых записей определяет флаг api_shared у каждой записи —
по умолчанию записи скрыты. Разрешённые origin'ы для браузерных запросов —
переменная FREIGHT_API_ORIGINS (список через запятую).
"""
import hmac
import os
from datetime import datetime

from django.http import HttpResponse, HttpResponseNotAllowed, JsonResponse

from .models import (AutoDelivery, ContainerRelease, FreightRates, RailTariffExport,
                     RailTariffImport, VesselSchedule)

CORS_ALLOW_METHODS = 'GET, OPTIONS'
CORS_ALLOW_HEADERS = 'Authorization, Content-Type'


def _cors_origin(request):
    allowed = [o.strip() for o in os.environ.get('FREIGHT_API_ORIGINS', '').split(',') if o.strip()]
    origin = request.META.get('HTTP_ORIGIN', '')
    return origin if origin in allowed else None


def _with_cors(request, response):
    origin = _cors_origin(request)
    if origin:
        response['Access-Control-Allow-Origin'] = origin
        response['Vary'] = 'Origin'
        response['Access-Control-Allow-Methods'] = CORS_ALLOW_METHODS
        response['Access-Control-Allow-Headers'] = CORS_ALLOW_HEADERS
        response['Access-Control-Max-Age'] = '86400'
    return response


def _json(request, status, payload):
    return _with_cors(request, JsonResponse(payload, status=status))


def _token_state(request):
    """None — API не настроен; False — токен не подошёл; True — запрос авторизован."""
    expected = os.environ.get('FREIGHT_API_TOKEN', '').strip()
    if not expected:
        return None
    header = request.META.get('HTTP_AUTHORIZATION', '')
    if not header.startswith('Bearer '):
        return False
    provided = header[len('Bearer '):].strip()
    return hmac.compare_digest(provided.encode('utf-8'), expected.encode('utf-8'))


def _serve(request, make_queryset, serialize, date_filters=None):
    """Общий каркас: OPTIONS → CORS-preflight, только GET, токен, ?on=."""
    if request.method == 'OPTIONS':
        return _with_cors(request, HttpResponse(status=204))
    if request.method != 'GET':
        return _with_cors(request, HttpResponseNotAllowed(['GET', 'OPTIONS']))
    state = _token_state(request)
    if state is None:
        return _json(request, 404, {'detail': 'API access is not configured.'})
    if not state:
        response = _json(request, 401, {'detail': 'Invalid or missing bearer token.'})
        response['WWW-Authenticate'] = 'Bearer realm="rates-api"'
        return response
    queryset = make_queryset()
    on_date = request.GET.get('on', '')
    if on_date:
        try:
            parsed = datetime.strptime(on_date, '%Y-%m-%d').date()
        except ValueError:
            return _json(request, 400, {'detail': 'Parameter "on" must be a date in YYYY-MM-DD format.'})
        if date_filters:
            queryset = queryset.filter(**{lookup: parsed for lookup in date_filters})
    records = [serialize(obj) for obj in queryset.order_by('pk')]
    return _json(request, 200, {'count': len(records), 'rates': records})


def _serialize_freight(rate):
    return {
        'id': rate.id,
        'valid_from': rate.valid_from.isoformat(),
        'valid_to': rate.valid_to.isoformat(),
        'shipping_line': str(rate.shipping_line),
        'container_size': rate.container_size.size,
        'container_type': rate.container_type.type,
        'container_ownership': rate.container_ownership,
        'freight_rate': str(rate.freight_rate),
        'currency': rate.currency.currency,
        'pol': str(rate.pol),
        'pod': str(rate.pod),
        'freight_terms_in_pol': rate.freight_terms_in_pol.code,
        'freight_terms_in_pod': rate.freight_terms_in_pod.code,
        'terminal': str(rate.terminal) if rate.terminal_id else None,
        'agent': str(rate.agent) if rate.agent_id else None,
        'city': str(rate.city) if rate.city_id else None,
        'drop_off_included': rate.drop_off_included,
        'pick_up_included': rate.pick_up_included,
        'pick_up': str(rate.pick_up) if rate.pick_up_id else None,
        'special_rate_note': rate.special_rate_note,
    }


def _serialize_schedule(record):
    return {
        'id': record.id,
        'line': str(record.line),
        'vessel': record.vessel,
        'space_available': record.space_available,
        'containers_available': record.containers_available,
        'pol': str(record.pol),
        'departure_terminal': str(record.departure_terminal) if record.departure_terminal_id else None,
        'cut_off': record.cut_off.isoformat(),
        'etd': record.etd.isoformat(),
        'pod': str(record.pod),
        'arrival_terminal': str(record.arrival_terminal) if record.arrival_terminal_id else None,
        'eta': record.eta.isoformat(),
    }


def _serialize_rail(record, with_terminal):
    payload = {
        'id': record.id,
        'valid_from': record.valid_from.isoformat(),
        'valid_to': record.valid_to.isoformat(),
        'operator': str(record.operator),
        'port': str(record.port) if record.port_id else None,
        'city': str(record.city) if record.city_id else None,
        'station': str(record.station) if record.station_id else None,
        'container_size': record.container_size.size,
        'container_type': record.container_type.type,
        'container_ownership': record.container_ownership,
        'weight_choice': record.weight_choice,
        'rate': str(record.rate),
        'rate_currency': record.rate_currency.currency,
        'security_cost': str(record.security_cost),
        'security_currency': record.security_currency.currency,
    }
    if with_terminal:
        payload['terminal'] = str(record.terminal) if record.terminal_id else None
    return payload


def _serialize_container(record):
    return {
        'id': record.id,
        'owner': str(record.owner),
        'issue_port': str(record.issue_port) if record.issue_port_id else None,
        'issue_city': str(record.issue_city) if record.issue_city_id else None,
        'container_size': record.container_size.size,
        'container_type': record.container_type.type,
        'issue_rate': str(record.issue_rate),
        'currency': record.currency.currency,
        'free_days': record.free_days,
        'cnp_daily_cost': str(record.cnp_daily_cost),
        'return_port': str(record.return_port) if record.return_port_id else None,
        'return_city': str(record.return_city) if record.return_city_id else None,
        'valid_from': record.valid_from.isoformat(),
        'valid_to': record.valid_to.isoformat(),
    }


def _serialize_auto(record):
    return {
        'id': record.id,
        'loading_port': str(record.loading_port) if record.loading_port_id else None,
        'loading_city': str(record.loading_city) if record.loading_city_id else None,
        'loading_station': str(record.loading_station) if record.loading_station_id else None,
        'container_size': record.container_size.size,
        'container_type': record.container_type.type,
        'weight': str(record.weight),
        'unloading_place': record.unloading_place,
        'delivery_cost': str(record.delivery_cost),
        'currency': record.currency.currency,
        'valid_from': record.valid_from.isoformat(),
        'valid_to': record.valid_to.isoformat(),
    }


def api_rates(request):
    return _serve(
        request,
        lambda: FreightRates.objects.filter(api_shared=True).select_related(
            'shipping_line', 'container_size', 'container_type', 'currency', 'pol', 'pod',
            'freight_terms_in_pol', 'freight_terms_in_pod', 'terminal', 'agent', 'city', 'pick_up'),
        _serialize_freight,
        ('valid_from__lte', 'valid_to__gte'),
    )


def api_schedules(request):
    return _serve(
        request,
        lambda: VesselSchedule.objects.filter(api_shared=True).select_related(
            'line', 'pol', 'pod', 'departure_terminal', 'arrival_terminal'),
        _serialize_schedule,
        ('etd__gte',),
    )


def api_rail_import(request):
    return _serve(
        request,
        lambda: RailTariffImport.objects.filter(api_shared=True).select_related(
            'operator', 'port', 'terminal', 'city', 'station', 'container_size',
            'container_type', 'rate_currency', 'security_currency'),
        lambda record: _serialize_rail(record, with_terminal=True),
        ('valid_from__lte', 'valid_to__gte'),
    )


def api_rail_export(request):
    return _serve(
        request,
        lambda: RailTariffExport.objects.filter(api_shared=True).select_related(
            'operator', 'city', 'station', 'port', 'container_size',
            'container_type', 'rate_currency', 'security_currency'),
        lambda record: _serialize_rail(record, with_terminal=False),
        ('valid_from__lte', 'valid_to__gte'),
    )


def api_containers(request):
    return _serve(
        request,
        lambda: ContainerRelease.objects.filter(api_shared=True).select_related(
            'owner', 'issue_port', 'issue_city', 'container_size', 'container_type',
            'currency', 'return_port', 'return_city'),
        _serialize_container,
        ('valid_from__lte', 'valid_to__gte'),
    )


def api_auto_delivery(request):
    return _serve(
        request,
        lambda: AutoDelivery.objects.filter(api_shared=True).select_related(
            'loading_port', 'loading_city', 'loading_station', 'container_size',
            'container_type', 'currency'),
        _serialize_auto,
        ('valid_from__lte', 'valid_to__gte'),
    )
