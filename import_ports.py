#!/usr/bin/env python
"""Загрузка справочника портов. Запускайте рядом с manage.py.

python import_ports.py --template ports.xlsx
python import_ports.py ports.xlsx            # только проверка
python import_ports.py ports.xlsx --apply    # добавить новые порты
"""
import argparse
from contextlib import closing
import csv
import os
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from django.db import DatabaseError, transaction
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

HEADERS = ('Страна', 'Морской порт')
ALIASES = (
    {'страна', 'country', 'country / region'},
    {'морской порт', 'порт', 'название порта', 'port', 'port name', 'sea_ports', 'port (as in file)'},
)


def create_template(path):
    if path.suffix.lower() != '.xlsx':
        raise ValueError('Для шаблона укажите имя с расширением .xlsx.')
    book = Workbook()
    sheet = book.active
    sheet.title = 'Порты'
    sheet.append(HEADERS)
    sheet.freeze_panes = 'A2'
    for cell in sheet[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='1F4E78')
        sheet.column_dimensions[cell.column_letter].width = 36
    with path.open('xb') as output:  # Не перезаписывать уже заполненный файл.
        book.save(output)


def read_rows(path, encoding):
    if path.suffix.lower() == '.csv':
        with path.open(encoding=encoding, newline='') as stream:
            header = stream.readline()
            stream.seek(0)
            try:
                dialect = csv.Sniffer().sniff(header, delimiters=',;\t')
            except csv.Error as exc:
                raise ValueError('CSV: нужны заголовки и разделитель «;», запятая или табуляция.') from exc
            yield from csv.reader(stream, dialect, strict=True)
        return
    if path.suffix.lower() != '.xlsx':
        raise ValueError('Поддерживаются только .xlsx и .csv.')
    try:
        with ZipFile(path) as archive:
            if sum(item.file_size for item in archive.infolist()) > 256 * 1024 * 1024:
                raise ValueError('Содержимое Excel превышает 256 МБ. Сохраните список в CSV.')
        book = load_workbook(path, read_only=True, data_only=False, keep_links=False)
        try:
            sheet = book.worksheets[0]
            sheet.reset_dimensions()  # Некоторые генераторы .xlsx занижают число строк.
            for row in sheet.iter_rows():
                # Keep formula/error cells distinguishable from empty values.
                yield [cell if cell.data_type in ('f', 'e') else cell.value for cell in row]
        finally:
            book.close()
    except (BadZipFile, KeyError, IndexError, ParseError, RuntimeError) as exc:
        raise ValueError('Не удалось прочитать книгу Excel. Проверьте файл .xlsx.') from exc


def clean(value):
    return ' '.join(value.split()) if isinstance(value, str) else ''


def parse_rows(rows):
    header = [clean(v).casefold() for v in next(rows, [])]
    indexes = []
    for title, aliases in zip(HEADERS, ALIASES):
        matches = [i for i, label in enumerate(header) if label in aliases]
        if len(matches) != 1:
            raise ValueError(f'В первой строке нужен ровно один столбец «{title}».')
        indexes.append(matches[0])

    grouped = header[indexes[1]] == 'port (as in file)'
    ports = {}
    repeats = errors = 0
    examples = []
    for number, row in enumerate(rows, 2):
        if all(v is None or isinstance(v, str) and not v.strip() for v in row):
            continue
        country, port = (row[i] if i < len(row) else None for i in indexes)
        # Only the grouped format uses commas inside the port cell as separators.
        parts = port.split(',') if grouped and isinstance(port, str) else [port]
        issues = []
        for part in parts:
            names = (clean(country), clean(part))
            for title, value, name in zip(HEADERS, (country, part), names):
                if getattr(value, 'data_type', '') in ('f', 'e') or name.startswith('='):
                    issues.append(f'{title}: замените формулу или ошибку значением')
                elif not name or len(name) > 255 or '\x00' in name:
                    issues.append(f'{title}: нужен текст длиной от 1 до 255 символов')
            if issues:
                break
            key = tuple(v.casefold() for v in names)
            if key in ports:
                repeats += 1
            else:
                ports[key] = names
        if issues:
            errors += 1
            if len(examples) < 20:
                examples.append(f'Строка {number}: ' + '; '.join(issues))
    if errors:
        raise ValueError('\n'.join(examples) + f'\nСтрок с ошибками: {errors}. Ничего не записано.')
    if not ports:
        raise ValueError('В файле нет данных о портах.')
    return ports, repeats


@transaction.atomic
def save_ports(ports, apply):
    from rates.models import Ports

    existing = {(clean(country).casefold(), clean(port).casefold()) for country, port in
                Ports.objects.values_list('country', 'sea_ports').iterator()}
    new = [names for key, names in ports.items() if key not in existing]
    if apply:
        for start in range(0, len(new), 500):
            Ports.objects.bulk_create([
                Ports(country=country, sea_ports=port) for country, port in new[start:start + 500]
            ])
    return len(new)


def main():
    parser = argparse.ArgumentParser(description='Импорт портов: страна + морской порт. Без --apply только проверка.')
    parser.add_argument('file', nargs='?', type=Path, help='Excel (.xlsx) или CSV с заголовками')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--template', type=Path, help='Создать пустой шаблон .xlsx')
    mode.add_argument('--apply', action='store_true', help='Добавить проверенные записи в базу')
    parser.add_argument('--encoding', choices=('utf-8-sig', 'cp1251'), default='utf-8-sig', help='Кодировка CSV')
    args = parser.parse_args()
    if bool(args.template) == bool(args.file):
        parser.error('Укажите файл для загрузки или --template ports.xlsx.')
    try:
        if args.template:
            create_template(args.template)
            print('Шаблон создан:', args.template)
            return
        with closing(read_rows(args.file, args.encoding)) as rows:
            ports, repeats = parse_rows(rows)
        import django
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'FreightDBase.settings')
        django.setup()
        new = save_ports(ports, args.apply)
        print(f'Портов в файле: {len(ports) + repeats}. Повторов в файле: {repeats}. Уже в базе: {len(ports) - new}.')
        print(f'Добавлено портов: {new}.' if args.apply else f'Новых портов: {new}. Проверка без записи. Для загрузки добавьте --apply.')
    except FileExistsError:
        parser.exit(1, 'Файл уже существует. Укажите другое имя шаблона.\n')
    except UnicodeDecodeError:
        parser.exit(1, 'Не удалось прочитать CSV. Проверьте кодировку или укажите --encoding cp1251.\n')
    except (ValueError, OSError, csv.Error, DatabaseError) as exc:
        parser.exit(1, f'Ошибка: {exc}\n')


if __name__ == '__main__':
    main()
