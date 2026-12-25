"""Подбор маршрутов и расчёт без сохранения в базе."""
from copy import copy
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django import forms
from django.db.models import Q
from django.utils import timezone

from .calculations import calculate_freight
from .models import (AutoDelivery, Cities, ContainerRelease, ContainerSizesTypes, Currencies,
                     ExchangeRate, FreightRates, PickUp, Ports, RailTariffExport,
                     RailTariffImport, VesselSchedule)

CENT = Decimal('0.01')
MAX_ROWS = 300

COMBO_ERROR = ('Укажите одно из сочетаний: порт отправления + город назначения; '
               'порт отправления + порт назначения (только морская часть); '
               'город отправления + порт назначения (экспорт).')


def search_mode(pol, pod, city, origin_city):
    """Одна из трёх допустимых комбинаций калькулятора."""
    if pol and city:
        return 'city'
    if pol and pod:
        return 'sea'
    if origin_city and pod:
        return 'export'
    return None


class RouteSearchForm(forms.Form):
    """Три комбинации поиска: POL+город, POL+POD (море) и город отправления+POD (экспорт)."""
    pol = forms.ModelChoiceField(label='Порт отправления (POL)', queryset=Ports.objects.order_by('sea_ports', 'country'), required=False, empty_label='—', widget=forms.Select(attrs={'class': 'form-select'}))
    pod = forms.ModelChoiceField(label='Порт назначения (POD)', queryset=Ports.objects.order_by('sea_ports', 'country'), required=False, empty_label='Все порты', widget=forms.Select(attrs={'class': 'form-select'}))
    city = forms.ModelChoiceField(label='Город назначения', queryset=Cities.objects.order_by('name'), required=False, empty_label='—', widget=forms.Select(attrs={'class': 'form-select'}))
    final_address = forms.ChoiceField(label='Финальный адрес', choices=[('', '—')], required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    origin_city = forms.ModelChoiceField(label='Город отправления', queryset=Cities.objects.order_by('name'), required=False, empty_label='—', widget=forms.Select(attrs={'class': 'form-select'}))
    origin_address = forms.CharField(label='Адрес отправления', required=False, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Не указано'}))
    date = forms.DateField(label='Дата расчёта', initial=timezone.localdate, widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}, format='%Y-%m-%d'))
    container = forms.ModelChoiceField(label='Размер и тип контейнера', queryset=ContainerSizesTypes.objects.exclude(Q(type__iexact='COC') | Q(type__iexact='SOC')).order_by('size', 'type', 'pk'), required=False, empty_label='Все размеры и типы', widget=forms.Select(attrs={'class': 'form-select'}))
    include_special = forms.BooleanField(label='Учитывать спец.ставки', required=False, initial=True, widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))
    only_space = forms.BooleanField(label='Только с местами на судах', required=False, widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))

    def __init__(self, *args, **kwargs):
        self.exclude_hidden = kwargs.pop('exclude_hidden', False)
        super().__init__(*args, **kwargs)
        # «Финальный адрес» — только записи, действующие на дату расчёта.
        on = timezone.localdate()
        raw_date = (self.data or {}).get('date')
        if raw_date:
            try:
                parsed = date.fromisoformat(str(raw_date))
            except ValueError:
                parsed = None
            if parsed:
                on = parsed
        places_qs = AutoDelivery.objects.exclude(unloading_place='').filter(
            valid_from__lte=on, valid_to__gte=on,
        )
        if self.exclude_hidden:
            places_qs = places_qs.exclude(commerce_hidden=True)
        places = list(places_qs.values_list('unloading_place', flat=True).distinct().order_by('unloading_place'))
        self.has_final_addresses = bool(places)
        self.fields['final_address'].choices = [('', '—')] + [(place, place) for place in places]

    def clean(self):
        cleaned = super().clean()
        pol, pod = cleaned.get('pol'), cleaned.get('pod')
        city, origin_city = cleaned.get('city'), cleaned.get('origin_city')
        if city and not pol:
            raise forms.ValidationError('Город назначения выбирается только вместе с портом отправления (POL).')
        if search_mode(pol, pod, city, origin_city) is None:
            raise forms.ValidationError(COMBO_ERROR)
        return cleaned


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
              'manual': data.get(f'manual_{key}') == '1',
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


def build_routes(search, options=None, exclude_hidden=False, api_shared_only=False):
    """api_shared_only=True — глаз внешнего API: только записи с флагом «В API»
    (для партнёрского калькулятора); сайт этот флаг не использует."""
    pol, pod, city, on_date = search.get('pol'), search.get('pod'), search.get('city'), search['date']
    origin_city = search.get('origin_city')
    origin_address = (search.get('origin_address') or '').strip()
    final_address = (search.get('final_address') or '').strip()
    include_special = search.get('include_special', True)
    only_space = search.get('only_space', False)
    container = search.get('container')
    mode = search_mode(pol, pod, city, origin_city)
    if mode is None:
        raise ValueError('Неполная комбинация поиска: ' + COMBO_ERROR)
    if mode != 'city':
        city = None  # Морская часть и экспорт считаются до порта назначения.
    freight_qs = FreightRates.objects.filter(valid_from__lte=on_date, valid_to__gte=on_date).select_related(
        'pol', 'pod', 'shipping_line', 'agent', 'terminal', 'city', 'container_size',
        'container_type', 'currency', 'freight_terms_in_pol', 'freight_terms_in_pod', 'pick_up'
    ).order_by('pod__sea_ports', 'shipping_line__lines', 'pk')
    if mode == 'export':
        freight_qs = freight_qs.filter(pod=pod)
    else:
        freight_qs = freight_qs.filter(pol=pol)
        if mode == 'city':
            freight_qs = freight_qs.filter(Q(city__isnull=True) | Q(city=city))
        if pod:
            freight_qs = freight_qs.filter(pod=pod)
    if container:
        freight_qs = freight_qs.filter(container_size__size__iexact=container.size, container_type__type__iexact=container.type)
    if not include_special:
        freight_qs = freight_qs.filter(Q(special_rate_note__isnull=True) | Q(special_rate_note=''))
    if exclude_hidden:
        freight_qs = freight_qs.exclude(commerce_hidden=True)
    if api_shared_only:
        freight_qs = freight_qs.filter(api_shared=True)
    rail_qs = None
    if mode == 'city':
        rail_qs = RailTariffImport.objects.filter(
            city=city, valid_from__lte=on_date, valid_to__gte=on_date
        ).select_related(
            'port', 'operator', 'station', 'container_size', 'container_type', 'rate_currency', 'security_currency'
        ).order_by('operator__name', 'station__station', 'pk')
        if pod:
            rail_qs = rail_qs.filter(port=pod)
    elif mode == 'export':
        # Экспортный Ж/Д: тариф из раздела «ЖД Экспорт», город отправления — из калькулятора.
        rail_qs = RailTariffExport.objects.filter(
            city=origin_city, valid_from__lte=on_date, valid_to__gte=on_date
        ).select_related(
            'port', 'operator', 'station', 'container_size', 'container_type', 'rate_currency', 'security_currency'
        ).order_by('operator__name', 'station__station', 'pk')
    if rail_qs is not None and container:
        rail_qs = rail_qs.filter(container_size__size__iexact=container.size, container_type__type__iexact=container.type)
    if rail_qs is not None and exclude_hidden:
        rail_qs = rail_qs.exclude(commerce_hidden=True)
    if rail_qs is not None and api_shared_only:
        rail_qs = rail_qs.filter(api_shared=True)
    departures = VesselSchedule.objects.filter(etd__gte=on_date)
    if pol:
        departures = departures.filter(pol=pol)
    if pod:
        departures = departures.filter(pod=pod)
    if exclude_hidden:
        departures = departures.exclude(commerce_hidden=True)
    if api_shared_only:
        departures = departures.filter(api_shared=True)
    schedules = {}
    for departure in departures:
        schedules.setdefault((departure.line_id, departure.pod_id), []).append(departure)

    rails = {}
    if mode == 'export':
        for rail in rail_qs:
            rails.setdefault((rail.port_id, container_key(rail)), []).append(rail)
    elif rail_qs is not None:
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
                    if s.etd <= freight.valid_to and s.pol_id == freight.pol_id and terminals_match(freight, s)]
        if only_space and sailings:
            kept = [s for s in sailings if s.space_available != 0]
            if not kept:
                continue  # Все суда без мест — маршрут убирается по флажку.
            sailings = kept
        if mode == 'export':
            matches = rails.get((freight.pol_id, container_key(freight)), []) or [None]
        elif mode == 'city':
            matches = rails.get(key, []) or [None]
        else:
            matches = [None]

        # SOC-контейнер: самая дешёвая ставка выдачи по местам отправления и назначения.
        soc_info = None
        soc_issue = None
        if (freight.container_ownership or '').strip().upper() == 'SOC':
            place_q, dest_q = Q(), Q()
            if pol:
                place_q |= Q(issue_port_id=pol.pk)
            if origin_city:
                place_q |= Q(issue_city_id=origin_city.pk)
            if pod:
                dest_q |= Q(return_port_id=pod.pk)
            if city:
                dest_q |= Q(return_city_id=city.pk)
            releases = []
            if place_q and dest_q:
                release_qs = ContainerRelease.objects.filter(
                    place_q & dest_q,
                    container_size=freight.container_size,
                    container_type=freight.container_type,
                    valid_from__lte=on_date, valid_to__gte=on_date,
                )
                if exclude_hidden:
                    release_qs = release_qs.exclude(commerce_hidden=True)
                if api_shared_only:
                    release_qs = release_qs.filter(api_shared=True)
                releases = list(release_qs.select_related('currency', 'owner', 'issue_port', 'issue_city', 'return_port', 'return_city'))
            if not releases:
                soc_issue = 'not_found'
            else:
                convertible = []
                for release in releases:
                    multiplier = factor(release.currency, freight.currency, on_date, cache)
                    if multiplier is not None:
                        convertible.append((release.issue_rate * multiplier, release))
                if convertible:
                    _, best = min(convertible, key=lambda item: (item[0], item[1].pk))
                    soc_info = {'release': best, 'amount': best.issue_rate, 'currency': best.currency}
                else:
                    soc_issue = 'no_course'

        # Pick-up для экспорта: из раздела «Pick-up», аналогично drop-off при импорте.
        pick = None
        pick_issue = None
        if mode == 'export' and origin_city and not freight.pick_up_included:
            if freight.pick_up_id:
                record = freight.pick_up
                if (record.currency_id
                        and record.city_id == origin_city.pk
                        and record.valid_from <= on_date <= record.valid_to
                        and record.container_size_id == freight.container_size_id
                        and record.container_type_id == freight.container_type_id
                        and (record.container_ownership or '').strip().upper()
                            == (freight.container_ownership or '').strip().upper()):
                    pick = record
            if pick is None:
                candidates = PickUp.objects.filter(
                    line=freight.shipping_line_id, city=origin_city,
                    container_size=freight.container_size,
                    container_type=freight.container_type,
                    valid_from__lte=on_date, valid_to__gte=on_date,
                    container_ownership__iexact=freight.container_ownership or '',
                    currency__isnull=False,
                ).select_related('currency')
                best = None
                for candidate in candidates:
                    multiplier = factor(candidate.currency, freight.currency, on_date, cache)
                    if multiplier is None:
                        continue
                    normalized = candidate.pick_up_cost * multiplier
                    if best is None or normalized < best[0]:
                        best = (normalized, candidate)
                if best is not None:
                    pick = best[1]
            if pick is None:
                pick_issue = 'not_found'

        # Записи авто-доставки до финального адреса: выбор — по точке прибытия в строке.
        final_records = []
        if final_address:
            final_qs = AutoDelivery.objects.filter(
                unloading_place=final_address,
                container_size=freight.container_size,
                container_type=freight.container_type,
                valid_from__lte=on_date, valid_to__gte=on_date,
            )
            if api_shared_only:
                final_qs = final_qs.filter(api_shared=True)
            final_records = list(final_qs.exclude(delivery_cost__isnull=True).exclude(
                currency__isnull=True).select_related(
                'currency', 'loading_port', 'loading_city', 'loading_station'))

        for rail in matches:
            if len(rows) >= MAX_ROWS:
                truncated = True
                break
            row_key = f'{freight.pk}_{rail.pk if rail else 0}'
            opts = row_options(options, row_key, bool(rail), freight.drop_off_included,
                               default_auto_port=(rail is None and mode == 'city'))
            # «Доставка от порта на авто» в этой строке исключает Ж/Д из итога.
            effective_rail = None if opts['auto_port'] else rail
            # Точка прибытия груза в строке: станция Ж/Д → порт POD → город → любая.
            auto_final = None
            auto_issue = None
            if final_records:
                def load_tier(record):
                    if effective_rail and record.loading_station_id == effective_rail.station_id:
                        return 0
                    if record.loading_port_id == freight.pod_id:
                        return 1
                    if record.loading_city_id and freight.city_id and record.loading_city_id == freight.city_id:
                        return 2
                    return 3
                best = None
                for record in final_records:
                    multiplier = factor(record.currency, freight.currency, on_date, cache)
                    if multiplier is None:
                        continue
                    key = (load_tier(record), record.delivery_cost * multiplier)
                    if best is None or key < best[0]:
                        best = (key, record)
                if best is not None:
                    auto_final = best[1]
                else:
                    auto_issue = 'no_course'
            elif final_address:
                auto_issue = 'not_found'
            # «Ввести вручную» отключает подобранную ставку для этой строки.
            picked_auto = None if opts.get('manual') else auto_final
            # Work with an in-memory copy; never change/save the underlying rate.
            calc_freight = copy(freight)
            if not freight.drop_off_included:
                calc_freight.city = city if opts['drop'] else None
            # Калькулятор всегда прибавляет THC 3-й категории к общей ставке маршрута.
            calculation = calculate_freight(calc_freight, calculation_date=on_date, include_thc_3d=True)
            warnings = list(opts['errors']) + list(calculation['warnings'])
            if not effective_rail and not opts['auto_port']:
                if mode == 'export':
                    warnings.append(f'Экспортный Ж/Д тариф не найден: {origin_city.name} → {freight.pol.sea_ports}; итог без Ж/Д.')
                elif mode == 'city':
                    reason = f'для терминала {arrival.terminal}' if arrival else 'не указан терминал прихода в POD'
                    warnings.append(f'Ж/Д тариф не найден: {reason}; итог без Ж/Д.')
            if mode == 'city' and not picked_auto and not opts.get('auto_amount') and not opts.get('auto'):
                warnings.append('Стоимость авто не указана; итог без авто.')
            if soc_issue == 'not_found':
                warnings.append('Ставка контейнера SOC не найдена (место выдачи/сдачи, размер/тип); стоимость контейнера не включена.')
            elif soc_issue == 'no_course':
                warnings.append('Нет курса для ставок выдачи контейнера SOC; стоимость контейнера не включена.')
            if pick_issue == 'not_found':
                warnings.append(f'Не найдена ставка pick-up для города {origin_city.name}; добавьте её в раздел Pick-up.')
            if auto_issue == 'not_found':
                warnings.append(f'Не найдена ставка авто для финального адреса «{final_address}»; добавьте её в раздел «Авто доставка».')
            elif auto_issue == 'no_course':
                warnings.append('Нет курса для ставок авто доставки; стоимость не включена.')
            parts = [(calculation['total'], freight.currency, 'Фрахт')]
            if effective_rail:
                parts.append((effective_rail.rate, effective_rail.rate_currency, 'Ж/Д'))
                if opts['security']:
                    parts.append((effective_rail.security_cost, effective_rail.security_currency, 'Охрана'))
            if picked_auto is None and opts.get('auto_amount') is not None and opts['auto_currency'] in currencies:
                parts.append((opts['auto_amount'], currencies[opts['auto_currency']], 'Авто'))
            elif picked_auto is None and opts.get('auto_amount') is not None and opts['auto_currency'] in ('USD', 'RUB'):
                warnings.append(f"В справочнике нет валюты {opts['auto_currency']} для авто.")
            if soc_info:
                parts.append((soc_info['amount'], soc_info['currency'], 'Контейнер (SOC)'))
            if pick:
                parts.append((pick.pick_up_cost, pick.currency, 'Pick-up'))
            if picked_auto:
                parts.append((picked_auto.delivery_cost, picked_auto.currency, 'Авто'))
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
                         'total_usd': totals['USD'], 'total_rub': totals['RUB'],
                         'mode': mode, 'soc': soc_info, 'final_address': final_address,
                         'origin_address': origin_address,
                         'rail_is_export': bool(effective_rail) and mode == 'export',
                         'pick': pick, 'auto_final': auto_final})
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
