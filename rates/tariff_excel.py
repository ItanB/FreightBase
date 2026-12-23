"""Excel templates and all-or-nothing import for tariffs and vessel schedules."""
from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import models, transaction

from .excel_import import Directory, normal, read_amount, read_bool, read_date, text
from .models import (AutoDelivery, ContainerOwner, ContainerRelease, Currencies, DropOff,
                     LocalCostLineCharge, LocalCosts, Operator, PickUp, RailStations,
                     RailTariffExport, RailTariffImport, VesselSchedule)


@dataclass(frozen=True)
class ImportSpec:
    model: type[models.Model]
    title: str
    fields: tuple[str, ...]
    hint: str

    @property
    def columns(self):
        labels = {'pol': 'POL', 'pod': 'POD', 'local_cost': 'ID локальных сборов',
                  'charge_amount': 'Сумма сбора', 'api_shared': 'В API',
                  'commerce_hidden': 'Скрыт от commerce'}
        fields = (self.model._meta.get_field(key) for key in self.fields)
        return [(field.name, labels.get(field.name, field.verbose_name), not field.blank) for field in fields]


PERIOD = ('valid_from', 'valid_to')
CONTAINER = ('container_size', 'container_type', 'container_ownership')
RAIL_COSTS = ('weight_choice', 'rate', 'rate_currency', 'security_cost', 'security_currency')
RAIL_HINT = ('Станция должна относиться к указанному городу. Вес: «до 24 т» или «свыше 24 т». '
             'Если охраны нет, укажите 0 и валюту.')
SPECS = {
    'localcosts': ImportSpec(
        LocalCosts, 'Локальные сборы', PERIOD + ('line', 'agent', 'port', 'terminal') + CONTAINER +
        ('conversion', 'thc', 'currency_thc', 'thc_3d_cat', 'currency_thc_3d_cat', 'direction'),
        'Агент должен относиться к линии, терминал — к порту. Конвертация — число от 0 до 100 (5 означает 5%). '
        'Направление: «Импорт», «Экспорт» или пусто (оба направления).',
    ),
    'linecharge': ImportSpec(
        LocalCostLineCharge, 'Дополнительные сборы линий',
        ('local_cost', 'charge_name', 'charge_amount', 'currency', 'direction'),
        'Возьмите ID из первого столбца раздела «Локальные сборы». Для каждого сбора заполните отдельную '
        'строку. Сумму укажите без валюты. Другая сумма или валюта создаст новый сбор, а не заменит старый. '
        'Направление: «Импорт», «Экспорт» или пусто (оба направления).',
    ),
    'dropoff': ImportSpec(
        DropOff, 'Drop-off', PERIOD + ('line', 'city') + CONTAINER + ('drop_off_cost', 'currency'),
        'Укажите линию и город доставки. Стоимость и валюту внесите отдельно.',
    ),
    'pickup': ImportSpec(
        PickUp, 'Pick-up', PERIOD + ('line', 'city') + CONTAINER + ('pick_up_cost', 'currency'),
        'Укажите линию и город забора. Стоимость и валюту внесите отдельно.',
    ),
    'railimport': ImportSpec(
        RailTariffImport, 'Ж/Д тарифы — импорт', PERIOD + ('operator', 'port', 'terminal', 'city', 'station') +
        CONTAINER + RAIL_COSTS + ('api_shared', 'commerce_hidden', 'comments'),
        'Терминал отправления обязателен и должен относиться к порту. ' + RAIL_HINT,
    ),
    'railexport': ImportSpec(
        RailTariffExport, 'Ж/Д тарифы — экспорт', PERIOD + ('operator', 'city', 'station', 'port') +
        CONTAINER + RAIL_COSTS + ('api_shared', 'commerce_hidden', 'comments'), RAIL_HINT,
    ),
    'containerrelease': ImportSpec(
        ContainerRelease, 'Контейнеры — выдача',
        ('owner', 'issue_port', 'issue_city', 'container_size', 'container_type',
         'issue_rate', 'currency', 'free_days', 'cnp_daily_cost', 'return_port', 'return_city',
         'valid_from', 'valid_to') + ('api_shared', 'commerce_hidden'),
        'Владелец берётся из справочника владельцев контейнеров. Для места выдачи и места сдачи заполните '
        'порт или город — ровно одно из двух. Свободный период — целое число суток. '
        'Даты действия — в конце; если пусто, берутся значения по умолчанию.',
    ),
    'autodelivery': ImportSpec(
        AutoDelivery, 'Авто доставка',
        ('loading_port', 'loading_city', 'loading_station', 'container_size', 'container_type',
         'weight', 'unloading_place', 'comments', 'delivery_cost', 'currency',
         'valid_from', 'valid_to') + ('api_shared', 'commerce_hidden'),
        'Место погрузки: порт, город или станция — ровно одно. Вес в кг больше нуля. '
        'Место выгрузки — произвольный адрес. Ставка и валюта — для расчёта в калькуляторе. '
        'Комментарии необязательны. Даты действия — в конце; если пусто, берутся значения по умолчанию.',
    ),
    'schedule': ImportSpec(
        VesselSchedule, 'Расписание судозаходов',
        ('line', 'vessel', 'space_available', 'containers_available', 'pol', 'cut_off', 'etd', 'pod', 'eta',
         'departure_terminal', 'arrival_terminal', 'comments') + ('api_shared', 'commerce_hidden'),
        'Наличие мест и контейнеров: «Да», «Нет», «Меньше 100», «Меньше 50» или «Меньше 20». '
        'Даты: Cut-off ≤ ETD ≤ ETA. Терминалы должны относиться к POL и POD соответственно.',
    ),
}


def read_availability(value, label):
    raw = normal(text(value)).replace(' ', '')
    for code, title in VesselSchedule.Availability.choices:
        if raw == normal(title).replace(' ', '') or (code > 1 and raw == f'<{code}'):
            return code
    try:
        return int(read_bool(value, label))  # Also accept legacy boolean/0/1 cells.
    except ValueError:
        options = ', '.join(VesselSchedule.Availability.labels)
        raise ValueError(f'{label}: допустимые значения: {options}.') from None


def read_weight(value):
    for code, label in RailTariffImport.WEIGHT_CHOICES:
        if normal(value).replace(' ', '') in (code, normal(label).replace(' ', '')):
            return code
    raise ValueError('Вес: укажите «до 24 т» или «свыше 24 т».')


class TariffDirectory(Directory):
    def __init__(self, spec):
        super().__init__()
        self.local_costs = {}
        if 'operator' in spec.fields:
            self.operators = list(Operator.objects.all())
        if 'operator' in spec.fields or 'loading_station' in spec.fields:
            self.stations = list(RailStations.objects.all())
        if 'owner' in spec.fields:
            self.owners = list(ContainerOwner.objects.all())

    def local_cost(self, value):
        raw = text(value)
        if not (raw.isascii() and raw.isdecimal() and len(raw) <= 19 and 0 < int(raw) < 2**63):
            raise ValueError('ID локальных сборов: укажите целое положительное число.')
        pk = int(raw)
        if pk not in self.local_costs:
            self.local_costs[pk] = LocalCosts.objects.only('pk').filter(pk=pk).first()
        if self.local_costs[pk] is None:
            raise ValueError(f'Запись локальных сборов с ID {pk} не найдена.')
        return self.local_costs[pk]

    def prepare(self, spec, columns, row):
        # Resolve dependent references (agent, terminal, station) in template order,
        # regardless of the physical column order in the workbook.
        data = {}
        for key, label, required in columns:
            value = row.get(key)
            field = spec.model._meta.get_field(key)
            # Новые даты в «Авто»/«Контейнерах»: пустая ячейка → значение по умолчанию.
            if (key in ('valid_from', 'valid_to') and not text(value)
                    and field.has_default()
                    and spec.model in (AutoDelivery, ContainerRelease)):
                data[key] = field.get_default()
                continue
            if required and not text(value):
                raise ValueError(f'{label}: значение обязательно.')
            if field.many_to_one and field.blank and not text(value):
                data[key] = None  # Optional directory reference left empty.
                continue
            if isinstance(field, models.DateField):
                data[key] = read_date(value, label)
            elif key in ('space_available', 'containers_available'):
                data[key] = read_availability(value, label)
            elif isinstance(field, models.DecimalField):
                # Необязательная сумма (например, ставка авто) может быть пустой.
                if not text(value) and field.null:
                    data[key] = None
                else:
                    # Drop-off/Pick-up могут быть отрицательными (возврат/зачёт).
                    data[key] = read_amount(value, label,
                                            allow_negative=key in ('drop_off_cost', 'pick_up_cost'))
            elif field.related_model is Currencies:
                data[key] = self.find(self.currencies, value, 'currency', label)
            elif key == 'owner':
                data[key] = self.find(self.owners, value, 'name', label)
            elif key == 'local_cost':
                data[key] = self.local_cost(value)
            elif key == 'line':
                data[key] = self.find(self.lines, value, 'lines', label)
            elif key == 'agent':
                agents = [a for a in self.agents if a.line_id == data['line'].pk]
                data[key] = self.find(agents, value, 'agents', 'Агент выбранной линии')
            elif key in ('port', 'pol', 'pod', 'issue_port', 'return_port', 'loading_port'):
                data[key] = self.port(value, label)
            elif key in ('departure_terminal', 'arrival_terminal'):
                port = data['pol' if key == 'departure_terminal' else 'pod']
                data[key] = self.terminal(value, port)
            elif key == 'terminal':
                data[key] = self.terminal(value, data['port'])
            elif key in ('city', 'issue_city', 'return_city', 'loading_city'):
                data[key] = self.find(self.cities, value, 'name', label)
            elif key == 'operator':
                data[key] = self.find(self.operators, value, 'name', label)
            elif key == 'loading_station':
                data[key] = self.find(self.stations, value, 'station', label)
            elif key == 'station':
                stations = [s for s in self.stations if s.city_id == data['city'].pk]
                data[key] = self.find(stations, value, 'station', 'Станция выбранного города')
            elif key == 'container_size':
                data[key] = self.container(value, row.get('container_type'))
            elif key == 'container_type':
                data[key] = data['container_size']
            elif key == 'container_ownership':
                data[key] = text(value).upper()
            elif key == 'free_days':
                raw = text(value)
                if not (raw.isascii() and raw.isdigit()):
                    raise ValueError(f'{label}: укажите целое число суток.')
                data[key] = int(raw)
            elif key == 'weight_choice':
                data[key] = read_weight(value)
            elif isinstance(field, models.BooleanField):
                data[key] = read_bool(value, label)
            elif key == 'direction':
                raw = text(value).strip().capitalize()
                if not raw:
                    data[key] = ''
                elif raw in ('Импорт', 'Экспорт'):
                    data[key] = raw
                else:
                    raise ValueError(f'{label}: укажите «Импорт», «Экспорт» или пусто (оба направления).')
            else:
                data[key] = text(value)
        if 'valid_from' in data and data['valid_from'] > data['valid_to']:
            raise ValueError('Дата начала не может быть позже даты окончания.')
        obj = spec.model(**data)
        # All foreign keys are already resolved against the existing directories.
        related = [f.name for f in obj._meta.fields if f.many_to_one]
        obj.full_clean(exclude=related, validate_unique=False, validate_constraints=False)
        return obj


def split_values(obj):
    """Separate the business key from amounts/availability that must not be overwritten."""
    if isinstance(obj, LocalCostLineCharge):
        # A local tariff may contain multiple components with the same name.
        keys = ('local_cost', 'charge_name', 'charge_amount', 'currency', 'direction')
    elif isinstance(obj, VesselSchedule):
        keys = ('line', 'vessel', 'pol', 'pod', 'etd')
    else:
        unique = obj._meta.unique_together or ()
        keys = unique[0] if unique else tuple(
            field.name for field in obj._meta.fields if not field.primary_key)
    lookup, values = {}, {}
    for field in obj._meta.fields:
        if field.primary_key:
            continue
        if field.name in ('api_shared', 'commerce_hidden'):
            continue  # Флаги видимости задаются только при создании записи.
        if field.name == 'container_size':
            lookup['container_size__size__iexact'] = obj.container_size.size
        elif field.name == 'container_type':
            lookup['container_type__type__iexact'] = obj.container_type.type
        elif field.name == 'container_ownership':
            lookup['container_ownership__iexact'] = obj.container_ownership
        else:
            target = lookup if field.name in keys else values
            target[field.attname] = getattr(obj, field.attname)
    return lookup, values


@transaction.atomic
def import_tariffs(rows, spec):
    directory = TariffDirectory(spec)
    columns = spec.columns
    seen = {}
    errors, duplicates, pending = [], [], []
    for number, row, error in rows:
        if error:
            errors.append((number, error))
            continue
        try:
            obj = directory.prepare(spec, columns, row)
            lookup, values = split_values(obj)
            key = tuple(lookup.items())
            if key in seen:
                previous, first_row = seen[key]
                if previous != values:
                    raise ValueError(f'Конфликт со строкой {first_row}: у одной записи разные значения.')
                duplicates.append(number)
                continue
            seen[key] = values, number
            existing = list(spec.model.objects.filter(**lookup).order_by().values(*values))
            if not existing:
                pending.append(obj)
            elif not values or values in existing:
                duplicates.append(number)
            else:
                raise ValueError('Запись с другими значениями уже есть в базе. Измените её вручную.')
        except ValidationError as exc:
            labels = {key: label for key, label, _ in columns}
            messages = [f"{labels.get(field, 'Запись')}: {message}"
                        for field, problems in exc.message_dict.items() for message in problems]
            errors.append((number, '; '.join(messages)))
        except ValueError as exc:
            errors.append((number, str(exc)))
    if not errors:
        spec.model.objects.bulk_create(pending)
    return {'errors': errors, 'duplicates': duplicates, 'created': 0 if errors else len(pending)}
