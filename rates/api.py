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
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .models import (AutoDelivery, Cities, ContainerRelease, ContainerSizesTypes,
                     DropOff, ExchangeRate, FreightRates, LocalCostLineCharge,
                     LocalCosts, PickUp, Ports, RailStations, RailTariffExport,
                     RailTariffImport, ShippingLines, StorageDemurrage,
                     Terminals, VesselSchedule)

CORS_ALLOW_METHODS = 'GET, POST, OPTIONS'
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


def _freight_queryset():
    return FreightRates.objects.filter(api_shared=True).select_related(
        'shipping_line', 'container_size', 'container_type', 'currency', 'pol', 'pod',
        'freight_terms_in_pol', 'freight_terms_in_pod', 'terminal', 'agent', 'city', 'pick_up')


def _serialize_freight(rate, brief=False):
    # «Итого» и блок «В ставку входит» — тот же расчёт, что в списке и на
    # карточке ставки сайта (model.calculation → calculations.calculate_freight).
    # Список (brief=True) считает только итог — по одному расчёту на ставку.
    # Блок и THC 3-й категории отдаёт карточка api_freight_detail (v49):
    # раньше THC-свойства стоили 5 запросов на ставку и замедляли список.
    calculation = rate.calculation

    def money(value):
        return None if value is None else f'{value:.2f}'

    payload = {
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
        'comments': rate.comments,
        # Итого в списке и «В ставку входит» в окне «Подробнее» (v48).
        'total_rate': money(calculation['total']),
        'total_partial': bool(calculation['partial']),
        'calculation': {
            'items': [{'name': item['name'], 'amount': money(item['amount']),
                       'source': item['source']} for item in calculation['items']],
            'total': money(calculation['total']),
            'partial': bool(calculation['partial']),
            'warnings': list(calculation['warnings']),
        },
        'drop_included': bool(rate.drop_off_included),
        # Для кликабельных объектов в просмотрщике партнёра (v47).
        'shipping_line_id': rate.shipping_line_id,
        'terminal_id': rate.terminal_id,
    }
    if not brief:
        # Один запрос вместо пары свойств модели thc_3d_cat/thc_3d_cat_currency
        # (каждое своё время вызывало _get_local_costs, а обращение к свойству
        # повторялось в условии и в значении — 5 запросов на ставку).
        local = rate._get_local_costs()
        thc3_amount = local.thc_3d_cat if local else None
        thc3_currency = local.currency_thc_3d_cat if (local and thc3_amount) else None
        payload['thc3'] = {
            'amount': money(thc3_amount) if thc3_amount else None,
            'currency': thc3_currency.currency if thc3_currency else None,
            'included': bool(rate.thc_3d_included),
        }
    return payload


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
        'line_id': record.line_id,
        'departure_terminal_id': record.departure_terminal_id,
        'arrival_terminal_id': record.arrival_terminal_id,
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
        'station_id': record.station_id,
    }
    if with_terminal:
        payload['terminal'] = str(record.terminal) if record.terminal_id else None
        payload['terminal_id'] = record.terminal_id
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
        _freight_queryset,
        _serialize_freight_brief,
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


def _container_label(record):
    """Метка контейнера как в списках сайта: «40/HC» (+ « / лизинг»)."""
    label = '%s/%s' % (record.container_size.size, record.container_type.type)
    if record.container_ownership:
        label += ' / %s' % record.container_ownership
    return label


def _serialize_localcost(record):
    charges = ['%s: %s %s' % (c.charge_name, c.charge_amount, c.currency.currency)
               for c in record.line_charges.all()]
    return {
        'id': record.id,
        'valid_from': record.valid_from.isoformat(),
        'valid_to': record.valid_to.isoformat(),
        'line': record.line.lines,
        'agent': record.agent.agents if record.agent_id else None,
        'port': record.port.sea_ports,
        'terminal': record.terminal.terminal if record.terminal_id else None,
        'container': _container_label(record),
        'conversion': '%s%%' % record.conversion,
        'thc': '%s %s' % (record.thc, record.currency_thc.currency),
        'thc_3d': '%s %s' % (record.thc_3d_cat, record.currency_thc_3d_cat.currency),
        'line_charges': '; '.join(charges) or None,
        'direction': record.direction or None,
        'line_id': record.line_id,
        'terminal_id': record.terminal_id,
    }


def _serialize_dropoff(record):
    cost = str(record.drop_off_cost)
    if record.currency_id:
        cost += ' ' + record.currency.currency
    return {
        'id': record.id,
        'valid_from': record.valid_from.isoformat(),
        'valid_to': record.valid_to.isoformat(),
        'line': record.line.lines,
        'city': record.city.name,
        'container': _container_label(record),
        'drop_off_cost': cost,
        'line_id': record.line_id,
    }


def _serialize_pickup(record):
    cost = str(record.pick_up_cost)
    if record.currency_id:
        cost += ' ' + record.currency.currency
    return {
        'id': record.id,
        'valid_from': record.valid_from.isoformat(),
        'valid_to': record.valid_to.isoformat(),
        'line': record.line.lines,
        'city': record.city.name,
        'container': _container_label(record),
        'pick_up_cost': cost,
        'line_id': record.line_id,
    }


def _serialize_exchange(record):
    return {
        'id': record.id,
        'effective_date': record.effective_date.isoformat(),
        'from_currency': record.from_currency.currency,
        'to_currency': record.to_currency.currency,
        'rate': str(record.rate),
    }


def _serialize_linecharge(record):
    local = record.local_cost
    amount = str(record.charge_amount)
    if record.currency_id:
        amount += ' ' + record.currency.currency
    return {
        'id': record.id,
        'valid_from': local.valid_from.isoformat(),
        'valid_to': local.valid_to.isoformat(),
        'local_cost': '#%s' % local.id,
        'line': local.line.lines if local.line_id else None,
        'agent': local.agent.agents if local.agent_id else None,
        'port': local.port.sea_ports if local.port_id else None,
        'terminal': local.terminal.terminal if local.terminal_id else None,
        'container': _container_label(local),
        'charge_name': record.charge_name,
        'charge_amount': amount,
        'direction': record.direction or None,
        'line_id': local.line_id,
        'terminal_id': local.terminal_id,
    }


def _serialize_storage(record):
    target = record.target
    return {
        'id': record.id,
        'kind': record.kind,
        'target': str(target) if target else None,
        'container_size': str(record.container_size) if record.container_size_id else None,
        'direction': record.direction or None,
        'days_from': record.days_from,
        'days_to': record.days_to,
        'rate_per_day': str(record.rate_per_day),
        'currency': record.currency.currency if record.currency_id else None,
        'comments': record.comments,
        'target_type': ('line' if record.line_id else
                        'terminal' if record.terminal_id else
                        'station' if record.station_id else None),
        'target_id': (record.line_id or record.terminal_id or record.station_id),
    }


def api_localcosts(request):
    """Локальные сборы — раздел без флага «глаз»: отдаётся целиком."""
    return _serve(
        request,
        lambda: LocalCosts.objects.select_related(
            'port', 'terminal', 'line', 'agent', 'container_size', 'container_type',
            'currency_thc', 'currency_thc_3d_cat').prefetch_related('line_charges__currency'),
        _serialize_localcost,
        ('valid_from__lte', 'valid_to__gte'),
    )


def api_dropoff(request):
    return _serve(
        request,
        lambda: DropOff.objects.select_related(
            'line', 'city', 'container_size', 'container_type', 'currency'),
        _serialize_dropoff,
        ('valid_from__lte', 'valid_to__gte'),
    )


def api_pickup(request):
    return _serve(
        request,
        lambda: PickUp.objects.select_related(
            'line', 'city', 'container_size', 'container_type', 'currency'),
        _serialize_pickup,
        ('valid_from__lte', 'valid_to__gte'),
    )


def api_exchange_rates(request):
    """Курсы валют: ?on= — курсы на дату (effective_date <= on)."""
    return _serve(
        request,
        lambda: ExchangeRate.objects.select_related('from_currency', 'to_currency'),
        _serialize_exchange,
        ('effective_date__lte',),
    )


def api_linecharges(request):
    return _serve(
        request,
        lambda: LocalCostLineCharge.objects.select_related(
            'local_cost', 'local_cost__line', 'local_cost__agent', 'local_cost__port',
            'local_cost__terminal', 'local_cost__container_size',
            'local_cost__container_type', 'currency'),
        _serialize_linecharge,
        ('local_cost__valid_from__lte', 'local_cost__valid_to__gte'),
    )


def api_storage(request):
    """Хранение и demurrage — без дат и без флага «глаз»: отдаётся целиком."""
    return _serve(
        request,
        lambda: StorageDemurrage.objects.select_related(
            'line', 'terminal', 'station', 'container_size', 'currency'),
        _serialize_storage,
        None,
    )


def _serve_object(request, loader):
    """Карточка справочника: та же аутентификация, что у списочного API (v47)."""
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
    payload = loader()
    if payload is None:
        return _json(request, 404, {'detail': 'Not found.'})
    return _json(request, 200, {'count': 1, 'rates': [payload]})


def _storage_rows(target, **lookups):
    return [_serialize_storage(row) for row in
            StorageDemurrage.objects.filter(**lookups).select_related(
                'container_size', 'currency')]


def _serialize_freight_brief(rate):
    return _serialize_freight(rate, brief=True)


def _calculator_options(on_date):
    """Варианты полей формы калькулятора — в глазу API (только «В API»)."""
    places_qs = AutoDelivery.objects.exclude(unloading_place='').filter(
        valid_from__lte=on_date, valid_to__gte=on_date, api_shared=True,
    )
    places = list(places_qs.values_list('unloading_place', flat=True)
                  .distinct().order_by('unloading_place'))
    return {
        'date': on_date.isoformat(),
        'ports': [{'id': port.pk, 'label': str(port)}
                  for port in Ports.objects.order_by('sea_ports', 'country')],
        'cities': [{'id': city.pk, 'label': str(city)}
                   for city in Cities.objects.order_by('name')],
        'containers': [{'id': c.pk, 'label': str(c)} for c in
                       ContainerSizesTypes.objects.exclude(type__iexact='COC')
                       .exclude(type__iexact='SOC').order_by('size', 'type', 'pk')],
        'final_address': places,
    }


def _calc_row_json(row, on_date):
    """Строка калькулятора — ячейки один в один с таблицей на сайте."""
    freight = row['freight']
    opts = row['opts']
    rail = row['rail']
    auto_final = row['auto_final']
    pick = row['pick']
    soc = row['soc']
    return {
        'key': row['key'],
        'mode': row['mode'],
        'is_best': bool(row['is_best']),
        'warnings': list(row['warnings']),
        'freight': {
            'id': freight.pk,
            'pol': freight.pol.sea_ports,
            'pod': freight.pod.sea_ports,
            'ownership': freight.container_ownership or '',
            'line': freight.shipping_line.lines,
            'container': f'{freight.container_size.size}/{freight.container_type.type}'
                         + (f'/{freight.container_ownership}' if freight.container_ownership else ''),
            'currency': freight.currency.currency,
            'total': f"{row['calculation']['total']:.2f}",
            'special_rate_note': freight.special_rate_note or '',
            'drop_off_included': bool(freight.drop_off_included),
        },
        'city': row['city'].name if row['city'] else None,
        'final_address': row['final_address'] or None,
        'arrival': row['arrival'].terminal if row['arrival'] else None,
        'sailings': [{
            'etd': sailing.etd.strftime('%d.%m.%Y'),
            'vessel': sailing.vessel or '',
            'space': sailing.get_space_available_display(),
            'space_value': sailing.space_available,
            'containers': sailing.get_containers_available_display(),
            'containers_value': sailing.containers_available,
            'cut_off': sailing.cut_off.strftime('%d.%m.%Y'),
            'cut_off_passed': bool(sailing.cut_off < on_date),
        } for sailing in row['sailings']],
        'rail': None if rail is None else {
            'id': rail.pk,
            'rate': str(rail.rate),
            'currency': rail.rate_currency.currency,
            'operator': rail.operator.name,
            'station': rail.station.station,
            'weight': rail.get_weight_choice_display(),
            'security_cost': ('' if rail.security_cost is None else str(rail.security_cost)),
            'security_currency': (rail.security_currency.currency
                                  if rail.security_currency_id else ''),
            'is_export': bool(row['rail_is_export']),
        },
        'opts': {
            'drop': bool(opts['drop']),
            'security': bool(opts['security']),
            'auto': opts['auto'],
            'auto_currency': opts['auto_currency'],
            'manual': bool(opts.get('manual')),
            'auto_port': bool(opts.get('auto_port')),
            'errors': list(opts['errors']),
        },
        'auto_final': None if auto_final is None else {
            'delivery_cost': str(auto_final.delivery_cost),
            'currency': auto_final.currency.currency,
            'loading': str(auto_final.loading_port or auto_final.loading_city
                           or auto_final.loading_station or ''),
        },
        'pick': None if pick is None else {
            'cost': str(pick.pick_up_cost),
            'currency': pick.currency.currency,
            'city': pick.city.name,
        },
        'soc': None if soc is None else {
            'amount': str(soc['amount']),
            'currency': soc['currency'].currency,
            'release': (f"{soc['release'].owner} · "
                        f"{soc['release'].issue_port or soc['release'].issue_city} → "
                        f"{soc['release'].return_port or soc['release'].return_city}"),
        },
        'total_usd': None if row['total_usd'] is None else f"{row['total_usd']:.2f}",
        'total_rub': None if row['total_rub'] is None else f"{row['total_rub']:.2f}",
    }


@csrf_exempt
def api_calculator(request):
    """Калькулятор маршрутов: та же форма и расчёт, что на сайте (v50).

    GET — поиск (поля в querystring, как GET-форма сайта), POST — пересчёт
    по строкам (ключи drop_/security_/auto_/manual_/autoport_ в теле, как у
    POST-формы сайта) и выгрузка action=export. Работает только на записях
    с api_shared=True — глаз внешнего API.
    """
    if request.method == 'OPTIONS':
        return _with_cors(request, HttpResponse(status=204))
    if request.method not in ('GET', 'POST'):
        return _with_cors(request, HttpResponseNotAllowed(['GET', 'POST', 'OPTIONS']))
    state = _token_state(request)
    if state is None:
        return _json(request, 404, {'detail': 'API access is not configured.'})
    if not state:
        response = _json(request, 401, {'detail': 'Invalid or missing bearer token.'})
        response['WWW-Authenticate'] = 'Bearer realm="rates-api"'
        return response

    from .route_calculator import RouteSearchForm, build_routes

    raw = request.POST if request.method == 'POST' else request.GET
    data = {key: values[-1] for key, values in raw.lists()
            if key not in ('options', 'action')}
    want_options = request.method == 'GET' and raw.get('options') == '1'
    searched = any(data.get(key) for key in ('pol', 'pod', 'city', 'origin_city'))
    date_value = data.get('date') or ''
    try:
        on_date = (datetime.strptime(date_value, '%Y-%m-%d').date()
                   if date_value else timezone.localdate())
    except ValueError:
        on_date = timezone.localdate()

    form = RouteSearchForm(data if searched else None, exclude_hidden=False)
    rows_json, truncated, errors = None, False, None
    if searched and form.is_valid():
        rows, truncated = build_routes(
            form.cleaned_data,
            request.POST if request.method == 'POST' else None,
            exclude_hidden=False, api_shared_only=True)
        on_date = form.cleaned_data['date']
        if request.method == 'POST' and raw.get('action') == 'export':
            if any(row['opts']['errors'] for row in rows):
                return _json(request, 400, {
                    'detail': 'Исправьте ошибки стоимости авто перед выгрузкой.'})
            if truncated:
                return _json(request, 400, {
                    'detail': 'Уточните маршрут: количество вариантов превышает '
                              'допустимый предел для экспорта.'})
            from .views import route_calculator_excel
            return _with_cors(request, route_calculator_excel(form.cleaned_data, rows))
        rows_json = [_calc_row_json(row, on_date) for row in rows]
    elif searched:
        errors = {name: [str(message) for message in messages]
                  for name, messages in form.errors.items()}

    payload = {
        'count': len(rows_json) if rows_json is not None else 0,
        'truncated': truncated,
        'rows': rows_json,
    }
    if errors is not None:
        payload['errors'] = errors
    if want_options or not searched:
        payload['options'] = _calculator_options(on_date)
    return _json(request, 400 if errors is not None else 200, payload)


def api_freight_detail(request, pk):
    """Карточка ставки: полный расчёт «В ставку входит» и THC 3-й категории (v49)."""
    def loader():
        try:
            rate = _freight_queryset().get(pk=pk)
        except FreightRates.DoesNotExist:
            return None
        return _serialize_freight(rate)
    return _serve_object(request, loader)


def api_line_detail(request, pk):
    """Карточка морской линии: договор, комментарии и demurrage-строки."""
    def loader():
        try:
            line = ShippingLines.objects.get(pk=pk)
        except ShippingLines.DoesNotExist:
            return None
        return {
            'id': line.id,
            'lines': line.lines,
            'contract_number': line.contract_number,
            'comments': line.comments,
            'storage': _storage_rows(line, line=line),
        }
    return _serve_object(request, loader)


def api_terminal_detail(request, pk):
    """Карточка терминала: порт и строки хранения."""
    def loader():
        try:
            terminal = Terminals.objects.get(pk=pk)
        except Terminals.DoesNotExist:
            return None
        return {
            'id': terminal.id,
            'port': str(terminal.port),
            'terminal': terminal.terminal,
            'storage': _storage_rows(terminal, terminal=terminal),
        }
    return _serve_object(request, loader)


def api_station_detail(request, pk):
    """Карточка станции: город, раскредитация, комментарии и строки хранения."""
    def loader():
        try:
            station = RailStations.objects.get(pk=pk)
        except RailStations.DoesNotExist:
            return None
        return {
            'id': station.id,
            'city': str(station.city),
            'station': station.station,
            'raskreditaciya': (str(station.raskreditaciya)
                               if station.raskreditaciya else None),
            'raskreditaciya_currency': (station.raskreditaciya_currency.currency
                                        if station.raskreditaciya_currency_id else None),
            'comments': station.comments,
            'storage': _storage_rows(station, station=station),
        }
    return _serve_object(request, loader)
