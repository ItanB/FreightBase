"""Чтение шаблонов и импорт фрахтовых ставок из .xlsx без изменения справочников."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .forms import FreightRatesForm
from .models import (Agents, Cities, ContainerSizesTypes, Currencies, FreightRates, FreightTerm,
                     PickUp, Ports, ShippingLines, Terminals)

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_EXPANDED_BYTES = 40 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLUMNS = 40

# Ключи являются именами полей формы или вспомогательными именами справочников.
COLUMNS = [
    ('valid_from', 'Дата начала действия', True),
    ('valid_to', 'Дата окончания действия', True),
    ('shipping_line', 'Линия', True),
    ('agent', 'Агент линии', False),
    ('pol', 'POL', True),
    ('pod', 'POD', True),
    ('terminal', 'Терминал', False),
    ('container_size_text', 'Размер контейнера', True),
    ('container_type_text', 'Тип контейнера', True),
    ('freight_rate', 'Ставка фрахта', True),
    ('currency', 'Валюта', True),
    ('freight_terms_in_pol', 'Условие в POL', True),
    ('freight_terms_in_pod', 'Условие в POD', True),
    ('special_rate_note', 'Специальная ставка', False),
    ('container_ownership', 'Принадлежность контейнера', False),
    ('comments', 'Комментарий', False),
    ('drop_off_included', 'Drop off включён', False),
    ('city', 'Город drop off', False),
    ('from_forwarder', 'От агента/экспедитора', False),
    ('pick_up', 'Pick-up', False),
    ('pick_up_included', 'Ставка уже включает pick up', False),
    ('thc_3d_included', 'Включить THC 3-й категории', False),
    ('api_shared', 'В API', False),
    ('commerce_hidden', 'Скрыт от commerce', False),
]


def normal(value):
    return ' '.join(str(value or '').strip().split()).casefold().replace('ё', 'е')


def text(value):
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def template_bytes(columns=COLUMNS, title='Ставки', rows=()):
    """Use the same sheet layout for empty templates and populated exports."""
    book = Workbook(write_only=True)
    sheet = book.create_sheet(title.replace('/', ''))
    sheet.freeze_panes = 'A2'
    headers = []
    for i, (_, label, required) in enumerate(columns, 1):
        cell = WriteOnlyCell(sheet, value=label)
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='1F4E78' if required else '54708F')
        sheet.column_dimensions[get_column_letter(i)].width = max(16, min(32, len(label) + 3))
        headers.append(cell)
    sheet.append(headers)
    for row in rows:
        cells = []
        for value in row:
            cell = WriteOnlyCell(sheet, value=value)
            if isinstance(value, str):
                # Keep text (including leading '=' and Excel error literals) verbatim, never as formulas.
                cell.data_type = 's'
            elif isinstance(value, date):
                cell.number_format = 'DD.MM.YYYY'
            cells.append(cell)
        sheet.append(cells)
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def read_date(value, title):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = text(value)
    for fmt in ('%d.%m.%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass
    raise ValueError(f'{title}: укажите дату в формате ДД.ММ.ГГГГ или ГГГГ-ММ-ДД.')


def read_bool(value, title='Drop off включён'):
    if value is None or text(value) == '':
        return False
    if isinstance(value, bool):
        return value
    v = normal(text(value))
    if v in ('да', 'yes', 'true', '1', '1.0'):
        return True
    if v in ('нет', 'no', 'false', '0', '0.0'):
        return False
    raise ValueError(f'{title}: укажите «да» или «нет».')


def read_amount(value, title='Ставка фрахта', allow_negative=False):
    """Сумма из ячейки: только число; валюта всегда указывается отдельным столбцом шаблона."""
    try:
        amount = Decimal(text(value).replace(' ', '').replace('\u00a0', '').replace(',', '.'))
    except (InvalidOperation, ValueError):
        amount = None
    if amount is None or not amount.is_finite():
        raise ValueError(f'{title}: укажите число без валюты — сумма вводится числом, '
                         f'валюта берётся из отдельного столбца.')
    if amount < 0 and not allow_negative:
        raise ValueError(f'{title}: укажите неотрицательное число.')
    return amount


class ImportFreightForm(FreightRatesForm):
    # Сравниваем все поля импорта явно. Старое ограничение unique_together
    # не включает цену и прочие поля и пропускает NULL — оно не подходит для дедупликации.
    def validate_unique(self):
        pass


class Directory:
    def __init__(self):
        self.lines = list(ShippingLines.objects.all())
        self.agents = list(Agents.objects.all())
        self.ports = list(Ports.objects.all())
        self.terminals = list(Terminals.objects.select_related('port'))
        self.currencies = list(Currencies.objects.all())
        self.terms = list(FreightTerm.objects.all())
        self.cities = list(Cities.objects.all())
        self.containers = list(ContainerSizesTypes.objects.all())

    def find(self, objects, value, field, title, optional=False):
        value = text(value)
        if not value and optional:
            return None
        if not value:
            raise ValueError(f'{title}: значение обязательно.')
        matches = [obj for obj in objects if normal(getattr(obj, field)) == normal(value)]
        if not matches:
            raise ValueError(f'{title}: «{value}» не найдено в справочнике.')
        if len(matches) > 1:
            raise ValueError(f'{title}: «{value}» неоднозначно; уточните справочник.')
        return matches[0]

    def port(self, value, title):
        raw = text(value)
        if not raw:
            raise ValueError(f'{title}: значение обязательно.')
        matches = [p for p in self.ports if normal(p.sea_ports) == normal(raw) or normal(str(p)) == normal(raw)]
        if not matches:
            raise ValueError(f'{title}: «{raw}» не найден в справочнике портов.')
        if len(matches) > 1:
            raise ValueError(f'{title}: «{raw}» неоднозначен; укажите «порт (страна)».')
        return matches[0]

    def terminal(self, value, pol, pod=None):
        raw = text(value)
        if not raw:
            return None
        ports = (pol.pk, pod.pk) if pod else (pol.pk,)
        matches = [t for t in self.terminals if t.port_id in ports
                   and (normal(t.terminal) == normal(raw) or normal(str(t)) == normal(raw))]
        if not matches:
            where = 'POL или POD' if pod else f'порта {pol}'
            raise ValueError(f'Терминал «{raw}» не найден для {where}.')
        if len(matches) > 1:
            raise ValueError(f'Терминал «{raw}» неоднозначен; укажите «терминал (порт)».')
        return matches[0]

    def container(self, size, kind):
        size, kind = text(size), text(kind)
        if not size or not kind:
            raise ValueError('Размер и тип контейнера обязательны.')
        if normal(kind) in ('coc', 'soc'):
            raise ValueError('COC/SOC указывается в принадлежности, а не в типе контейнера.')
        matches = [o for o in self.containers if normal(o.size) == normal(size) and normal(o.type) == normal(kind)]
        if len(matches) != 1:
            raise ValueError(f'Контейнер {size}/{kind}: пара размера и типа не найдена или неоднозначна в справочнике.')
        return matches[0]


def workbook_rows(upload, schema=None):
    if not upload.name.lower().endswith('.xlsx'):
        raise ValueError('Допускаются только файлы Excel .xlsx.')
    if upload.size > MAX_FILE_BYTES:
        raise ValueError('Размер файла превышает 5 МБ.')
    payload = upload.read(MAX_FILE_BYTES + 1)
    if len(payload) > MAX_FILE_BYTES:
        raise ValueError('Размер файла превышает 5 МБ.')
    try:
        with ZipFile(BytesIO(payload)) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_EXPANDED_BYTES:
                raise ValueError('Содержимое файла Excel превышает допустимый размер.')
        book = load_workbook(BytesIO(payload), read_only=True, data_only=False, keep_links=False)
    except Exception as exc:
        if isinstance(exc, ValueError) and str(exc).startswith('Содержимое файла'):
            raise
        raise ValueError('Не удалось прочитать файл .xlsx. Проверьте формат файла.') from exc
    try:
        sheet = book.worksheets[0]
        if sheet.max_column and sheet.max_column > MAX_COLUMNS:
            raise ValueError(f'В таблице не должно быть более {MAX_COLUMNS} столбцов.')
        iterator = sheet.iter_rows(max_col=MAX_COLUMNS, values_only=False)
        try:
            header = next(iterator)
        except StopIteration:
            raise ValueError('Файл пуст.')
        columns = {}
        definitions = schema if schema is not None else COLUMNS
        labels = {normal(label): key for key, label, _ in definitions}
        # Допускаем обычные варианты без дефиса/с дефисом, но не угадываем смысл.
        if schema is None:
            labels.update({'drop-off включен': 'drop_off_included', 'город drop-off': 'city'})
        for index, cell in enumerate(header):
            key = labels.get(normal(cell.value))
            if key:
                if key in columns:
                    raise ValueError(f'Заголовок «{text(cell.value)}» указан несколько раз.')
                columns[key] = index
        # Freight historically requires headers even for optional values except terminal.
        missing = [label for key, label, required in definitions if key not in columns
                   and (key != 'terminal' if schema is None else required)]
        if missing:
            raise ValueError('Отсутствуют обязательные столбцы: ' + ', '.join(missing))
        result = []
        for row_number, row in enumerate(iterator, 2):
            if row_number > MAX_ROWS + 1:
                raise ValueError(f'Допускается не более {MAX_ROWS} строк данных.')
            if not any(cell.value is not None and text(cell.value) for cell in row):
                continue
            if any(row[i].data_type == 'e' for i in columns.values()):
                result.append((row_number, None, 'Исправьте ошибку Excel в ячейке.'))
                continue
            formulas = [key for key, i in columns.items() if row[i].data_type == 'f']
            if formulas:
                result.append((row_number, None, 'Формулы в импортируемых ячейках не поддерживаются; укажите значения.'))
            else:
                result.append((row_number, {key: row[i].value for key, i in columns.items()}, None))
        if not result:
            raise ValueError('В файле нет строк с данными.')
        return result
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('Ошибка чтения содержимого Excel.') from exc
    finally:
        book.close()


def prepare_row(row, directories):
    d = directories
    line = d.find(d.lines, row.get('shipping_line'), 'lines', 'Линия')
    agent = d.find([a for a in d.agents if a.line_id == line.pk], row.get('agent'), 'agents', 'Агент линии', optional=True)
    pol = d.port(row.get('pol'), 'POL')
    pod = d.port(row.get('pod'), 'POD')
    terminal = d.terminal(row.get('terminal'), pol, pod)
    container = d.container(row.get('container_size_text'), row.get('container_type_text'))
    currency = d.find(d.currencies, row.get('currency'), 'currency', 'Валюта')
    pol_term = d.find(d.terms, row.get('freight_terms_in_pol'), 'code', 'Условие в POL')
    pod_term = d.find(d.terms, row.get('freight_terms_in_pod'), 'code', 'Условие в POD')
    if normal(pol_term.code) not in ('fi', 'li') or normal(pod_term.code) not in ('fo', 'lo'):
        raise ValueError('Условие в POL должно быть FI или LI, а в POD — FO или LO.')
    city = d.find(d.cities, row.get('city'), 'name', 'Город drop off', optional=True)
    included = read_bool(row.get('drop_off_included'))
    rate_from = read_date(row.get('valid_from'), 'Дата начала действия')
    ownership = text(row.get('container_ownership')).upper()
    # Pick-up: по городу из ячейки, линии, контейнеру и дате действия ставки.
    pick_city = d.find(d.cities, row.get('pick_up'), 'name', 'Pick-up', optional=True)
    pick_up = None
    if pick_city:
        pick_up = PickUp.objects.filter(
            line=line, city=pick_city,
            container_size=container, container_type=container,
            container_ownership__iexact=ownership,
            valid_from__lte=rate_from, valid_to__gte=rate_from,
        ).order_by('-valid_from').first()
        if pick_up is None:
            raise ValueError(f'Тариф Pick-up для города «{pick_city.name}» не найден '
                             '(проверьте линию, контейнер, принадлежность и даты).')
    form_data = {
        'valid_from': rate_from.isoformat(),
        'valid_to': read_date(row.get('valid_to'), 'Дата окончания действия').isoformat(),
        'shipping_line': line.pk, 'agent': agent.pk if agent else '', 'pol': pol.pk, 'pod': pod.pk,
        'container_size': container.pk, 'container_type': container.pk,
        'container_ownership': ownership,
        'freight_rate': str(read_amount(row.get('freight_rate'))), 'currency': currency.pk,
        'freight_terms_in_pol': pol_term.pk, 'freight_terms_in_pod': pod_term.pk,
        'special_rate_note': text(row.get('special_rate_note')), 'comments': text(row.get('comments')),
        'city': city.pk if city else '', 'drop_off_included': included, 'terminal': terminal.pk if terminal else '',
        'from_forwarder': text(row.get('from_forwarder')),
        'pick_up': pick_up.pk if pick_up else '',
        'pick_up_included': read_bool(row.get('pick_up_included'), 'Ставка уже включает pick up'),
        'thc_3d_included': read_bool(row.get('thc_3d_included'), 'Включить THC 3-й категории'),
        'api_shared': read_bool(row.get('api_shared'), 'В API'),
        'commerce_hidden': read_bool(row.get('commerce_hidden'), 'Скрыт от commerce'),
    }
    form = ImportFreightForm(data=form_data)
    if not form.is_valid():
        errors = []
        for field, messages in form.errors.items():
            label = form.fields[field].label if field in form.fields else 'Запись'
            errors.extend(f'{label}: {message}' for message in messages)
        raise ValueError('; '.join(errors))
    return form.save(commit=False)


def duplicate_key(obj):
    # Сопоставляем фактические значения размера/типа, не произвольные ID справочника.
    return (obj.valid_from, obj.valid_to, obj.shipping_line_id, obj.agent_id, obj.pol_id, obj.pod_id,
            normal(obj.container_size.size), normal(obj.container_type.type), normal(obj.container_ownership),
            obj.freight_rate, obj.currency_id, obj.freight_terms_in_pol_id, obj.freight_terms_in_pod_id,
            text(obj.special_rate_note), text(obj.comments), obj.drop_off_included, obj.city_id, obj.terminal_id,
            text(obj.from_forwarder), obj.pick_up_id, obj.pick_up_included, obj.thc_3d_included)


def existing_duplicate(obj):
    qs = FreightRates.objects.filter(
        valid_from=obj.valid_from, valid_to=obj.valid_to, shipping_line_id=obj.shipping_line_id,
        agent_id=obj.agent_id, pol_id=obj.pol_id, pod_id=obj.pod_id,
        container_size__size__iexact=obj.container_size.size,
        container_type__type__iexact=obj.container_type.type,
        container_ownership__iexact=obj.container_ownership,
        freight_rate=obj.freight_rate, currency_id=obj.currency_id,
        freight_terms_in_pol_id=obj.freight_terms_in_pol_id, freight_terms_in_pod_id=obj.freight_terms_in_pod_id,
        drop_off_included=obj.drop_off_included, city_id=obj.city_id, terminal_id=obj.terminal_id,
        from_forwarder=text(obj.from_forwarder), pick_up_id=obj.pick_up_id,
        pick_up_included=obj.pick_up_included, thc_3d_included=obj.thc_3d_included,
    )
    for field in ('special_rate_note', 'comments'):
        value = getattr(obj, field) or ''
        qs = qs.filter(Q(**{field: value}) | Q(**{field + '__isnull': True})) if not value else qs.filter(**{field: value})
    return qs.exists()


def import_rows(rows):
    directories = Directory()
    errors, duplicates, prepared = [], [], []
    seen = set()
    with transaction.atomic():
        for number, row, row_error in rows:
            if row_error:
                errors.append((number, row_error))
                continue
            try:
                obj = prepare_row(row, directories)
                key = duplicate_key(obj)
                if key in seen or existing_duplicate(obj):
                    duplicates.append(number)
                else:
                    seen.add(key)
                    prepared.append((number, obj))
            except (ValueError, ValidationError) as exc:
                errors.append((number, str(exc)))
        if errors:
            return {'errors': errors, 'duplicates': duplicates, 'created': 0}
        for _, obj in prepared:
            obj.save()
    return {'errors': [], 'duplicates': duplicates, 'created': len(prepared)}
