"""Выгрузка полных разделов в формате шаблонов загрузки."""
from io import BytesIO
from itertools import chain, islice
from tempfile import SpooledTemporaryFile
from zipfile import ZipFile

from django.db.models import Model
from django.http import FileResponse, HttpResponse
from django.views.decorators.http import require_GET

from .excel_import import COLUMNS, MAX_EXPANDED_BYTES, MAX_FILE_BYTES, MAX_ROWS, template_bytes
from .models import FreightRates
from .tariff_excel import SPECS


def export_value(obj, key):
    # Import expects directory names, not database keys or UI labels.
    if key in ('container_size_text', 'container_size'):
        return obj.container_size.size
    if key in ('container_type_text', 'container_type'):
        return obj.container_type.type
    if key == 'local_cost':
        return obj.local_cost_id
    if key in ('weight_choice', 'space_available', 'containers_available'):
        return getattr(obj, f'get_{key}_display')()
    value = getattr(obj, key)
    if value is None:
        return None
    if key == 'agent':
        return value.agents
    if key == 'pick_up':
        # Импорт ищет тариф по городу, линии, контейнеру и дате ставки.
        return value.city.name
    if key in ('station', 'loading_station'):
        return value.station
    if isinstance(value, bool):
        return 'Да' if value else 'Нет'
    # Ports and terminals include their country/port qualifier for unambiguous lookup.
    return str(value) if isinstance(value, Model) else value


def workbooks(columns, title, rows):
    """Split oversized files so the importer's size limits still hold."""
    data = template_bytes(columns, title, rows)
    with ZipFile(BytesIO(data)) as book:
        expanded = sum(item.file_size for item in book.infolist())
    if len(rows) > 1 and (len(data) > MAX_FILE_BYTES or expanded > MAX_EXPANDED_BYTES):
        middle = len(rows) // 2
        yield from workbooks(columns, title, rows[:middle])
        yield from workbooks(columns, title, rows[middle:])
    else:
        yield data


def section_files(kind):
    if kind == 'freight':
        model, columns, title = FreightRates, COLUMNS, 'Ставки'
    else:
        spec = SPECS[kind]
        model, columns, title = spec.model, spec.columns, spec.title
    related = [field.name for field in model._meta.fields if field.many_to_one and field.name != 'local_cost']
    related.extend([f'{name}__port' for name in related if name.endswith('terminal')])
    records = model.objects.select_related(*related).order_by('pk').iterator(chunk_size=500)
    rows = (tuple(export_value(obj, key) for key, _, _ in columns) for obj in records)
    part = 0
    while True:
        batch = list(islice(rows, MAX_ROWS))
        if not batch and part:
            return
        for data in workbooks(columns, title, batch):
            part += 1
            filename = f'{kind}.xlsx' if part == 1 else f'{kind}_{part}.xlsx'
            yield filename, data
        if len(batch) < MAX_ROWS:
            return


@require_GET
def excel_export(request, kind=None):
    """Only logist/superusers pass RatesAccessMiddleware for these endpoints."""
    if kind:
        parts = section_files(kind)
        first = next(parts)
        second = next(parts, None)
        if second is None:
            return HttpResponse(first[1], content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                                headers={'Content-Disposition': f'attachment; filename="{first[0]}"'})
        files = chain((first, second), parts)
    else:
        files = chain.from_iterable(section_files(name) for name in ('freight', *SPECS))

    output = SpooledTemporaryFile(max_size=8 * 1024 * 1024)
    try:
        with ZipFile(output, 'w') as archive:
            for name, content in files:
                archive.writestr(name, content)
        output.seek(0)
        return FileResponse(output, as_attachment=True, filename=f'{kind or "all_rates"}.zip')
    except Exception:
        output.close()
        raise
