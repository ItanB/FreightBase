"""Групповые операции над тарифными таблицами: удаление и массовое изменение полей.

Спецификация per-таблица: список полей (ключ, тип, подпись). Типы:
text — строка, date — дата ГГГГ-ММ-ДД, amount — неотрицательное число,
currency — валюта из справочника, flag — да/нет, lookup — справочник (город, тариф).
"""
from datetime import date

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.decorators.http import require_POST

from .excel_import import read_amount
from .models import (AutoDelivery, Cities, ContainerRelease, Currencies, DropOff,
                     FreightRates, LocalCosts, PickUp, RailTariffExport,
                     RailTariffImport, VesselSchedule)

# Общие имена входов (fallback): исторически во фрахте поле ввода одно на тип.
SHARED_INPUTS = {
    'text': 'value_text', 'date': 'value_date', 'flag': 'value_flag',
    'amount': 'value_amount', 'currency': 'value_currency',
}

BULK_SPECS = {
    'freight': {
        'model': FreightRates,
        'fields': [
            ('from_forwarder', 'text', 'От агента/экспедитора'),
            ('special_rate_note', 'text', 'Спец.ставка'),
            ('comments', 'text', 'Комментарий'),
            ('valid_from', 'date', 'Дата начала действия'),
            ('valid_to', 'date', 'Дата окончания действия'),
            ('city', 'lookup', 'Город drop off'),
            ('pick_up', 'lookup', 'Pick-up'),
            ('drop_off_included', 'flag', 'Ставка уже включает drop-off'),
            ('pick_up_included', 'flag', 'Ставка уже включает pick up'),
            ('thc_3d_included', 'flag', 'Включить THC 3-й категории'),
        ],
        'lookups': {'city': Cities, 'pick_up': PickUp},
    },
    'railimport': {
        'model': RailTariffImport,
        'fields': [
            ('valid_from', 'date', 'Дата начала действия'),
            ('valid_to', 'date', 'Дата окончания действия'),
            ('rate', 'amount', 'Ставка'),
            ('rate_currency', 'currency', 'Валюта ставки'),
            ('security_cost', 'amount', 'Стоимость охраны'),
            ('security_currency', 'currency', 'Валюта охраны'),
        ],
    },
    'railexport': {
        'model': RailTariffExport,
        'fields': [
            ('valid_from', 'date', 'Дата начала действия'),
            ('valid_to', 'date', 'Дата окончания действия'),
            ('rate', 'amount', 'Ставка'),
            ('rate_currency', 'currency', 'Валюта ставки'),
            ('security_cost', 'amount', 'Стоимость охраны'),
            ('security_currency', 'currency', 'Валюта охраны'),
        ],
    },
    'schedule': {
        'model': VesselSchedule,
        'fields': [
            ('comments', 'text', 'Комментарий'),
        ],
    },
    'localcosts': {
        'model': LocalCosts,
        'fields': [
            ('valid_from', 'date', 'Дата начала действия'),
            ('valid_to', 'date', 'Дата окончания действия'),
            ('conversion', 'amount', 'Конвертация, %'),
            ('thc', 'amount', 'THC'),
            ('currency_thc', 'currency', 'Валюта THC'),
            ('thc_3d_cat', 'amount', 'THC 3-й категории'),
            ('currency_thc_3d_cat', 'currency', 'Валюта THC 3-й категории'),
        ],
    },
    'dropoff': {
        'model': DropOff,
        'fields': [
            ('valid_from', 'date', 'Дата начала действия'),
            ('valid_to', 'date', 'Дата окончания действия'),
            ('drop_off_cost', 'amount', 'Стоимость Drop-off'),
            ('currency', 'currency', 'Валюта'),
        ],
    },
    'pickup': {
        'model': PickUp,
        'fields': [
            ('valid_from', 'date', 'Дата начала действия'),
            ('valid_to', 'date', 'Дата окончания действия'),
            ('pick_up_cost', 'amount', 'Стоимость Pick-up'),
            ('currency', 'currency', 'Валюта'),
        ],
    },
    'containerrelease': {
        'model': ContainerRelease,
        'fields': [
            ('valid_from', 'date', 'Дата начала действия'),
            ('valid_to', 'date', 'Дата окончания действия'),
            ('issue_rate', 'amount', 'Ставка выдачи'),
            ('currency', 'currency', 'Валюта'),
            ('cnp_daily_cost', 'amount', 'СНП в сутки'),
        ],
    },
    'autodelivery': {
        'model': AutoDelivery,
        'fields': [
            ('valid_from', 'date', 'Дата начала действия'),
            ('valid_to', 'date', 'Дата окончания действия'),
            ('delivery_cost', 'amount', 'Ставка'),
            ('currency', 'currency', 'Валюта'),
            ('comments', 'text', 'Комментарий'),
        ],
    },
}


def build_bulk_context(kind):
    """Контекст для шаблона bulk-панели: поля и значения справочников."""
    spec = BULK_SPECS.get(kind)
    if spec is None:
        raise Http404
    defs = []
    for key, ftype, label in spec['fields']:
        entry = {'key': key, 'type': ftype, 'label': label, 'choices': ()}
        if ftype == 'currency':
            entry['choices'] = list(Currencies.objects.order_by('currency').values_list('pk', 'currency'))
        elif ftype == 'lookup':
            model = spec['lookups'][key]
            queryset = model.objects.all()
            if model is Cities:
                queryset = queryset.order_by('name')
            elif model is PickUp:
                queryset = queryset.order_by('line__lines', 'city__name', 'valid_from')
            entry['choices'] = [(obj.pk, str(obj)) for obj in queryset]
        defs.append(entry)
    return {'bulk_kind': kind, 'bulk_field_defs': defs}


def _posted_value(post, key, ftype):
    value = post.get(f'value_{key}')
    if value is None:
        value = post.get(SHARED_INPUTS.get(ftype, ''), None)
    return value


def _parse_value(spec, key, ftype, label, post):
    value = _posted_value(post, key, ftype)
    if ftype == 'date':
        try:
            return date.fromisoformat((value or '').strip())
        except ValueError:
            raise ValueError('Укажите дату в формате ГГГГ-ММ-ДД.')
    if ftype == 'amount':
        if value is None or not str(value).strip():
            raise ValueError(f'{label}: укажите число.')
        return read_amount(value, label,
                           allow_negative=key in ('drop_off_cost', 'pick_up_cost'))
    if ftype == 'flag':
        if value not in ('0', '1'):
            raise ValueError('Выберите значение флага.')
        return value == '1'
    if ftype in ('currency', 'lookup'):
        raw = (value or '').strip()
        if not raw:
            return None
        try:
            pk = int(raw)
        except ValueError:
            raise ValueError('Некорректное значение.')
        model = Currencies if ftype == 'currency' else spec['lookups'][key]
        if not model.objects.filter(pk=pk).exists():
            raise ValueError('Выбранное значение не найдено.')
        return pk
    return value or ''


@require_POST
def tariff_bulk(request, kind):
    """Групповые операции: удаление отмеченных строк и массовое изменение поля."""
    spec = BULK_SPECS.get(kind)
    if spec is None:
        raise Http404
    redirect_url = reverse_lazy({
        'freight': 'rates:freightrate_list',
        'railimport': 'rates:railimport_list',
        'railexport': 'rates:railexport_list',
        'schedule': 'rates:schedule_list',
        'localcosts': 'rates:localcosts_list',
        'dropoff': 'rates:dropoff_list',
        'pickup': 'rates:pickup_list',
        'containerrelease': 'rates:containerrelease_list',
        'autodelivery': 'rates:autodelivery_list',
    }[kind])
    pks = request.POST.getlist('selected')
    action = request.POST.get('action')
    if not pks:
        messages.error(request, 'Отметьте хотя бы одну запись.')
        return redirect(redirect_url)
    queryset = spec['model'].objects.filter(pk__in=pks)
    if action == 'delete':
        count = queryset.count()
        queryset.delete()
        messages.success(request, f'Удалено записей: {count}.')
        return redirect(redirect_url)
    if action != 'update':
        messages.error(request, 'Неизвестная операция.')
        return redirect(redirect_url)
    field = request.POST.get('field')
    entry = next((f for f in spec['fields'] if f[0] == field), None)
    if entry is None:
        messages.error(request, 'Выберите поле для изменения.')
        return redirect(redirect_url)
    key, ftype, label = entry
    try:
        value = _parse_value(spec, key, ftype, label, request.POST)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect(redirect_url)
    count = queryset.update(**{key: value})
    messages.success(request, f'Обновлено записей: {count}.')
    return redirect(redirect_url)
