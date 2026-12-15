"""Подбор маршрутов и расчёт без сохранения в базе."""
from copy import copy
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django import forms
from django.db.models import Q
from django.utils import timezone

from .calculations import calculate_freight
from .models import Cities, ContainerSizesTypes, Currencies, ExchangeRate, FreightRates, Ports, RailTariffImport, VesselSchedule

CENT = Decimal('0.01')
MAX_ROWS = 300


class RouteSearchForm(forms.Form):
    pol = forms.ModelChoiceField(label='Порт отправления (POL)', queryset=Ports.objects.order_by('sea_ports', 'country'), widget=forms.Select(attrs={'class': 'form-select'}))
    pod = forms.ModelChoiceField(label='Порт назначения (POD)', queryset=Ports.objects.order_by('sea_ports', 'country'), required=False, empty_label='Все порты', widget=forms.Select(attrs={'class': 'form-select'}))
    city = forms.ModelChoiceField(label='Город назначения', queryset=Cities.objects.order_by('name'), widget=forms.Select(attrs={'class': 'form-select'}))
    date = forms.DateField(label='Дата расчёта', initial=timezone.localdate, widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}, format='%Y-%m-%d'))
    container = forms.ModelChoiceField(label='Размер и тип контейнера', queryset=ContainerSizesTypes.objects.exclude(Q(type__iexact='COC') | Q(type__iexact='SOC')).order_by('size', 'type', 'pk'), required=False, empty_label='Все размеры и типы', widget=forms.Select(attrs={'class': 'form-select'}))


def factor(source, target, on_date, cache):
    """Прямой/обратный курс, наиболее свежий на дату; без неявных кросс-курсов."""
    if source.pk == target.pk:
        return Decimal('1')
    key = (source.pk, target.pk)
    if key not in cache:
        rates = list(ExchangeRate.objects.filter(
            Q(from_currency=source, to_currency=target) | Q(from_currency=target, to_currency=source),
            effective_date__lte=on_date,
        ).order_by('-effective_date', '-pk'))
        if not rates:
            cache[key] = None
        else:
            latest = rates[0].effective_date
            same_day = [rate for rate in rates if rate.effective_date == latest]
            chosen = next((rate for rate in same_day if rate.from_currency_id == source.pk), same_day[0])
            cache[key] = chosen.rate if chosen.from_currency_id == source.pk else Decimal('1') / chosen.rate
    return cache[key]


def money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def row_options(data, key, default_drop, already_included, default_auto_port=False):
    # GET = defaults; POST contains the current user's choices.
    if data is None:
        return {'drop': default_drop or already_included, 'security': False,
                'auto': '', 'auto_currency': 'RUB', 'auto_port': default_auto_port, 'errors': []}
    result = {'drop': already_included or data.get(f'drop_{key}') == '1',
              'security': data.get(f'security_{key}') == '1',
              'auto': data.get(f'auto_{key}', '').strip(),
              'auto_currency': data.get(f'auto_currency_{key}', 'RUB'),
              'auto_port': data.get(f'autoport_{key}') == '1', 'errors': []}
    if result['auto_currency'] not in ('USD', 'RUB'):
        result['errors'].append('Некорректная валюта авто.')
    raw = result['auto'].replace(' ', '').replace(',', '.')
    if raw:
        try:
            amount = Decimal(raw)
            if not amount.is_finite() or amount < 0 or amount > Decimal('9999999999.99') or amount.as_tuple().exponent < -2:
                raise InvalidOperation
            result['auto_amount'] = amount
        except InvalidOperation:
            result['errors'].append('Стоимость авто должна быть неотрицательным числом с максимум двумя знаками после запятой.')
    else:
        result['auto_amount'] = None
    return result


def container_key(rate):
    return tuple(value.strip().casefold() for value in (
        rate.container_size.size, rate.container_type.type, rate.container_ownership,
    ))


def terminals_match(freight, sailing):
    """Only reject explicit conflicts on the same leg; legacy schedules lack terminals."""
    if not freight.terminal_id:
        return True
    if freight.terminal.port_id == freight.pod_id:
        return sailing.arrival_terminal_id in (None, freight.terminal_id)
    if freight.terminal.port_id == freight.pol_id:
        return sailing.departure_terminal_id in (None, freight.terminal_id)
    return False


def build_routes(search, options=None):
    pol, pod, city, on_date = search['pol'], search['pod'], search['city'], search['date']
    container = search.get('container')
    freight_qs = FreightRates.objects.filter(
        pol=pol, valid_from__lte=on_date, valid_to__gte=on_date,
    ).filter(Q(city__isnull=True) | Q(city=city)).select_related(
        'pol', 'pod', 'shipping_line', 'agent', 'terminal', 'city', 'container_size',
        'container_type', 'currency', 'freight_terms_in_pol', 'freight_terms_in_pod'
    ).order_by('pod__sea_ports', 'shipping_line__lines', 'pk')
    if pod:
        freight_qs = freight_qs.filter(pod=pod)
    if container:
        freight_qs = freight_qs.filter(container_size__size__iexact=container.size, container_type__type__iexact=container.type)
    rail_qs = RailTariffImport.objects.filter(
        city=city, valid_from__lte=on_date, valid_to__gte=on_date
    ).select_related(
        'port', 'operator', 'station', 'container_size', 'container_type', 'rate_currency', 'security_currency'
    ).order_by('operator__name', 'station__station', 'pk')
    if pod:
        rail_qs = rail_qs.filter(port=pod)
    if container:
        rail_qs = rail_qs.filter(container_size__size__iexact=container.size, container_type__type__iexact=container.type)
    departures = VesselSchedule.objects.filter(pol=pol, etd__gte=on_date)
    if pod:
        departures = departures.filter(pod=pod)
    schedules = {}
    for departure in departures:
        schedules.setdefault((departure.line_id, departure.pod_id), []).append(departure)

    rails = {}
    for rail in rail_qs.filter(terminal__isnull=False):
        key = (rail.port_id, rail.terminal_id, container_key(rail))
        rails.setdefault(key, []).append(rail)
    currencies = {c.currency.upper(): c for c in Currencies.objects.filter(currency__in=['USD', 'RUB'])}
    cache = {}
    rows = []
    truncated = False
    for freight in freight_qs:
        # A terminal at POL only affects local charges, not the rail connection at POD.
        arrival = freight.terminal if freight.terminal_id and freight.terminal.port_id == freight.pod_id else None
        key = (freight.pod_id, arrival.pk if arrival else None, container_key(freight))
        sailings = [s for s in schedules.get((freight.shipping_line_id, freight.pod_id), ())
                    if s.etd <= freight.valid_to and terminals_match(freight, s)]
        matches = rails.get(key, []) or [None]
        for rail in matches:
            if len(rows) >= MAX_ROWS:
                truncated = True
                break
            row_key = f'{freight.pk}_{rail.pk if rail else 0}'
            opts = row_options(options, row_key, bool(rail), freight.drop_off_included,
                               default_auto_port=rail is None)
            # «Доставка от порта на авто» в этой строке исключает Ж/Д из итога.
            effective_rail = None if opts['auto_port'] else rail
            # Work with an in-memory copy; never change/save the underlying rate.
            calc_freight = copy(freight)
            if not freight.drop_off_included:
                calc_freight.city = city if opts['drop'] else None
            calculation = calculate_freight(calc_freight, calculation_date=on_date)
            warnings = list(opts['errors']) + list(calculation['warnings'])
            if not effective_rail and not opts['auto_port']:
                reason = f'для терминала {arrival.terminal}' if arrival else 'не указан терминал прихода в POD'
                warnings.append(f'Ж/Д тариф не найден: {reason}; итог без Ж/Д.')
            if not opts.get('auto_amount') and not opts.get('auto'):
                warnings.append('Стоимость авто не указана; итог без авто.')
            parts = [(calculation['total'], freight.currency, 'Фрахт')]
            if effective_rail:
                parts.append((effective_rail.rate, effective_rail.rate_currency, 'Ж/Д'))
                if opts['security']:
                    parts.append((effective_rail.security_cost, effective_rail.security_currency, 'Охрана'))
            if opts.get('auto_amount') is not None and opts['auto_currency'] in currencies:
                parts.append((opts['auto_amount'], currencies[opts['auto_currency']], 'Авто'))
            elif opts.get('auto_amount') is not None and opts['auto_currency'] in ('USD', 'RUB'):
                warnings.append(f"В справочнике нет валюты {opts['auto_currency']} для авто.")
            totals = {}
            for code in ('USD', 'RUB'):
                target = currencies.get(code)
                if not target:
                    totals[code] = None
                    warnings.append(f'В справочнике нет валюты {code}.')
                    continue
                total = Decimal('0')
                for amount, source, description in parts:
                    multiplier = factor(source, target, on_date, cache)
                    if multiplier is None:
                        warnings.append(f'{description}: нет курса {source.currency}/{code} на дату расчёта или ранее; сумма не включена в итог {code}.')
                    else:
                        total += amount * multiplier
                totals[code] = money(total)
            rows.append({'key': row_key, 'freight': freight, 'rail': effective_rail, 'city': city,
                         'arrival': arrival, 'sailings': sailings,
                         'opts': opts, 'calculation': calculation, 'warnings': list(dict.fromkeys(warnings)),
                         'total_usd': totals['USD'], 'total_rub': totals['RUB']})
        if truncated:
            break
    # Частичные итоги не конкурируют с полными: отсутствующие расходы могут
    # исказить минимум. При усечении выборка не полная — минимум не выделяем.
    rows.sort(key=lambda row: (bool(row['warnings']), row['total_usd'] is None,
                               row['total_usd'] if row['total_usd'] is not None else Decimal('0'),
                               row['freight'].pk, row['rail'].pk if row['rail'] else 0))
    eligible = [row for row in rows if not row['warnings'] and row['total_usd'] is not None]
    best = eligible[0]['total_usd'] if eligible and not truncated else None
    for row in rows:
        row['is_best'] = best is not None and not row['warnings'] and row['total_usd'] == best
    return rows, truncated
