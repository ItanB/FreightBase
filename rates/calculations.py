"""Расчёт фрахта. Никогда не складываем суммы разных валют без курса."""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Q

from .models import DropOff, ExchangeRate, LocalCosts


ZERO = Decimal('0')
CENT = Decimal('0.01')


def calculate_freight(freight, calculation_date=None, include_thc_3d=None):
    """Возвращает компоненты и предупреждения; итог с предупреждениями частичный.

    Курсы: прямой или обратный курс пары на дату начала ставки, либо последний
    предшествующий; промежуточная валюта для кросс-курса не используется.
    """
    result = {'items': [], 'warnings': [], 'total': ZERO, 'partial': False, 'conversion_percent': ZERO}
    warnings = result['warnings']
    items = result['items']
    date = calculation_date or freight.valid_from
    currency = freight.currency
    rates_cache = {}

    def warn(message):
        if message not in warnings:
            warnings.append(message)

    def convert(amount, source, description):
        if source is None:
            warn(f'{description}: валюта не указана; сумма не включена.')
            return None
        if source.pk == currency.pk:
            return amount
        key = (source.pk, currency.pk)
        if key not in rates_cache:
            candidates = ExchangeRate.objects.filter(
                Q(from_currency=source, to_currency=currency) |
                Q(from_currency=currency, to_currency=source), effective_date__lte=date
            ).order_by('-effective_date', '-pk')
            choices = list(candidates)
            if choices:
                newest = choices[0].effective_date
                same_day = [r for r in choices if r.effective_date == newest]
                selected = next((r for r in same_day if r.from_currency_id == source.pk), same_day[0])
                rates_cache[key] = selected.rate if selected.from_currency_id == source.pk else Decimal('1') / selected.rate
            else:
                rates_cache[key] = None
        factor = rates_cache[key]
        if factor is None:
            warn(f'{description}: нет курса {source.currency}/{currency.currency} на {date:%d.%m.%Y} или ранее; сумма не включена.')
            return None
        return amount * factor

    def add(name, amount, source_note='', kind='other'):
        items.append({'name': name, 'amount': amount, 'source': source_note, 'kind': kind})

    add('Фрахт', freight.freight_rate, currency.currency)
    terminal_port_id = freight.terminal.port_id if freight.terminal_id else freight.pol_id
    if terminal_port_id not in (freight.pol_id, freight.pod_id):
        warn('Выбранный терминал не относится к POL или POD; локальные сборы не включены.')
    # Направление сборов: сторона POL — экспорт, сторона POD — импорт
    # (пустое направление записи участвует в обоих).
    charge_side = 'Экспорт' if terminal_port_id == freight.pol_id else 'Импорт'
    qs = LocalCosts.objects.filter(
        line_id=freight.shipping_line_id, port_id=terminal_port_id,
        container_size__size__iexact=freight.container_size.size,
        container_type__type__iexact=freight.container_type.type,
        container_ownership__iexact=freight.container_ownership,
        valid_from__lte=date, valid_to__gte=date,
    ).filter(
        Q(direction__isnull=True) | Q(direction='') | Q(direction=charge_side)
    ).select_related('currency_thc', 'currency_thc_3d_cat', 'agent', 'terminal').prefetch_related('line_charges__currency').order_by('pk')
    if terminal_port_id not in (freight.pol_id, freight.pod_id):
        qs = qs.none()
    if freight.agent_id:
        qs = qs.filter(agent_id=freight.agent_id)
    if freight.terminal_id:
        qs = qs.filter(terminal_id=freight.terminal_id)
    locals_ = list(qs)

    # Существующая процентная надбавка: при неоднозначности не применяем.
    percentages = {local.conversion for local in locals_}
    if len(percentages) == 1:
        percentage = percentages.pop()
        result['conversion_percent'] = percentage
        if percentage:
            add(f'Конвертация ({percentage}%)', freight.freight_rate * percentage / Decimal('100'), 'локальные сборы')
    elif len(percentages) > 1:
        warn('У подходящих локальных сборов разные проценты конвертации; процент не включён. Уточните агента и терминал или значения конвертации.')

    pol = freight.freight_terms_in_pol.code.strip().upper()
    pod = freight.freight_terms_in_pod.code.strip().upper()
    fifo = pol == 'FI' and pod == 'FO'
    recognized = pol in ('FI', 'LI') and pod in ('FO', 'LO')
    if not recognized:
        warn('Условия фрахта не распознаны; THC и дополнительные сборы не включены.')
    # FIFO — сборы прибавляются всегда; LIFO/FILO — только по флагу ставки
    # («прибавлять сборы поверх ставки», спрашиваем при сохранении).
    if fifo or (recognized and getattr(freight, 'charges_over_rate', None) is True):
        if not locals_:
            warn('Не найдены подходящие локальные сборы для FIFO; THC и дополнительные сборы не включены.'
                 if fifo else
                 'Не найдены подходящие локальные сборы; THC и дополнительные сборы не включены.')
        thc_candidates = []
        charges_by_name = defaultdict(list)
        for local in locals_:
            origin = f'локальные сборы #{local.pk}, {local.agent.agents}, {local.terminal.terminal}'
            thc = convert(local.thc, local.currency_thc, f'THC (локальные сборы #{local.pk})')
            if thc is not None:
                thc_candidates.append((thc, origin))
            # Несколько сборов одного названия внутри одной записи суммируются до сравнения.
            grouped = defaultdict(list)
            for charge in local.line_charges.all():
                if charge.direction not in (None, '', charge_side):
                    continue  # Сборы другого направления не участвуют.
                key = ' '.join(charge.charge_name.split()).casefold()
                grouped[key].append(charge)
            for key, group in grouped.items():
                amounts = [convert(c.charge_amount, c.currency,
                                   f'{c.charge_name} (сбор #{c.pk})') for c in group]
                if all(amount is not None for amount in amounts):
                    charges_by_name[key].append((sum(amounts, ZERO), group[0].charge_name, origin))
        if thc_candidates:
            amount, origin = max(thc_candidates, key=lambda item: item[0])
            add('THC', amount, origin, kind='thc')
        for key in sorted(charges_by_name):
            amount, name, origin = max(charges_by_name[key], key=lambda item: item[0])
            add(name, amount, origin, kind='line_charge')

    # THC 3-й категории: в итог попадает по флагу ставки «включить в общую
    # ставку» либо по явному запросу калькулятора (include_thc_3d=True).
    thc_3d_wanted = freight.thc_3d_included if include_thc_3d is None else include_thc_3d
    if thc_3d_wanted:
        thc_3d_candidates = []
        for local in locals_:
            if not local.thc_3d_cat:
                continue
            origin = f'локальные сборы #{local.pk}, {local.agent.agents}, {local.terminal.terminal}'
            amount = convert(local.thc_3d_cat, local.currency_thc_3d_cat,
                             f'THC 3-й категории (локальные сборы #{local.pk})')
            if amount is not None:
                thc_3d_candidates.append((amount, origin))
        if thc_3d_candidates:
            amount, origin = max(thc_3d_candidates, key=lambda item: item[0])
            if amount:
                add('THC 3-й категории', amount, origin, kind='thc_3d')

    # Для SOC drop-off не бывает: место сдачи контейнера — это их «drop-off».
    if (freight.city_id and not freight.drop_off_included
            and (freight.container_ownership or '').strip().upper() != 'SOC'):
        dropoffs = list(DropOff.objects.filter(
            line_id=freight.shipping_line_id, city_id=freight.city_id,
            container_size__size__iexact=freight.container_size.size,
            container_type__type__iexact=freight.container_type.type,
            container_ownership__iexact=freight.container_ownership,
            valid_from__lte=date, valid_to__gte=date,
        ).select_related('currency').order_by('pk')[:2])
        if not dropoffs:
            warn('Не найдена стоимость Drop-off; она не включена.')
        elif len(dropoffs) > 1:
            warn('Найдено несколько подходящих записей Drop-off; стоимость не включена до устранения неоднозначности.')
        else:
            drop = dropoffs[0]
            amount = convert(drop.drop_off_cost, drop.currency, f'Drop-off #{drop.pk}')
            if amount is not None:
                add('Drop-off', amount, f'запись #{drop.pk}: {drop.drop_off_cost} {drop.currency.currency}', kind='drop_off')

    result['total'] = sum((i['amount'] for i in items), ZERO).quantize(CENT, rounding=ROUND_HALF_UP)
    result['partial'] = bool(warnings)
    return result
