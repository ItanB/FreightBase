from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from .models import (Agents, AutoDelivery, Cities, ContainerOwner, ContainerRelease, ContainerSizesTypes,
                     Currencies, DropOff, LocalCostLineCharge, LocalCosts,
                     Operator, Ports, RailStations, RailTariffExport, RailTariffImport,
                     ShippingLines, Terminals, VesselSchedule)


class TariffExcelTests(TestCase):
    period = [date(2026, 3, 1), '31.03.2026']
    container = [40, 'hc', 'coc']
    rail = container + ['до 24 т', '35 000,25', 'rub', 0, 'RUB']
    examples = {
        'localcosts': (LocalCosts, period + ['Линия', 'Агент', 'Порт', 'Причал'] + container +
                       [5, '125,50', 'USD', 0, 'RUB']),
        'dropoff': (DropOff, period + ['Линия', 'Город'] + container + [150, 'USD']),
        'railimport': (RailTariffImport, period + ['ЖД', 'Порт', 'Причал', 'Город', 'Станция'] + rail),
        'railexport': (RailTariffExport, period + ['ЖД', 'Город', 'Станция', 'Порт'] + rail),
        'containerrelease': (ContainerRelease,
                             ['Владелец', 'Порт', '', 40, 'HC', '150,50', 'USD', 7, '25', '', 'Город']),
        'autodelivery': (AutoDelivery,
                         ['', '', 'Станция', 40, 'HC', '1200,50', 'ул. Ленина, 10', 'Позвонить заранее']),
        'schedule': (VesselSchedule, ['Линия', 'Океан', 'да', 0, 'Порт', '2026-03-02',
                                      '03.03.2026', 'Прибытие', date(2026, 3, 20)]),
    }

    @classmethod
    def setUpTestData(cls):
        for role in ('commerce', 'logist'):
            user = User.objects.create_user(role)
            user.groups.add(Group.objects.get(name=role))
        line = ShippingLines.objects.create(lines='Линия')
        Agents.objects.create(line=line, agents='Агент')
        port = Ports.objects.create(sea_ports='Порт', country='Россия')
        cls.terminal = Terminals.objects.create(port=port, terminal='Причал')
        other = Ports.objects.create(sea_ports='Прибытие', country='Китай')
        Terminals.objects.create(port=other, terminal='Другой')
        city = Cities.objects.create(name='Город')
        RailStations.objects.create(city=city, station='Станция')
        RailStations.objects.create(city=Cities.objects.create(name='Другой'), station='Чужая')
        Operator.objects.create(name='ЖД')
        ContainerOwner.objects.create(name='Владелец')
        ContainerSizesTypes.objects.create(size='40', type='HC')
        Currencies.objects.create(currency='RUB')
        Currencies.objects.create(currency='USD')

    def setUp(self):
        self.client.force_login(User.objects.get(username='logist'))

    def upload(self, kind, rows, omit_ownership=False):
        template = self.client.get(reverse(f'rates:{kind}_excel_template'))
        self.assertEqual(template.status_code, 200)
        book = load_workbook(BytesIO(template.content))
        for row in rows:
            book.active.append(row)
        if omit_ownership:
            book.active.delete_cols(7)
        stream = BytesIO()
        book.save(stream)
        upload = SimpleUploadedFile('data.xlsx', stream.getvalue())
        return self.client.post(reverse(f'rates:{kind}_excel_import'), {'excel_file': upload})

    def test_templates_import_and_skip_exact_duplicates(self):
        for kind, (model, row) in self.examples.items():
            with self.subTest(kind=kind):
                url = reverse(f'rates:{kind}_excel_import')
                self.assertContains(self.client.get(reverse(f'rates:{kind}_list')), url)
                self.assertContains(self.client.get(url), reverse(f'rates:{kind}_excel_template'))
                result = self.upload(kind, [row, row]).context['result']
                self.assertEqual(result, {'created': 1, 'duplicates': [3], 'errors': []})
                result = self.upload(kind, [row]).context['result']
                self.assertEqual(result, {'created': 0, 'duplicates': [2], 'errors': []})
                self.assertEqual(model.objects.count(), 1)
        self.assertEqual(LocalCosts.objects.get().thc, Decimal('125.50'))
        self.assertEqual(DropOff.objects.get().container_ownership, 'COC')
        self.assertEqual(RailTariffImport.objects.get().terminal, self.terminal)
        self.assertEqual(RailTariffExport.objects.get().rate, Decimal('35000.25'))
        self.assertTrue(VesselSchedule.objects.get().space_available)
        self.assertFalse(VesselSchedule.objects.get().containers_available)

    def test_exports_use_upload_templates_and_round_trip(self):
        for kind, (_, row) in self.examples.items():
            self.upload(kind, [row])
        self.upload('linecharge', [[LocalCosts.objects.get().pk, 'Оформление', '125,50', 'USD']])
        response = self.client.get(reverse('rates:all_excel_export'))
        with ZipFile(BytesIO(b''.join(response.streaming_content))) as archive:
            self.assertEqual(len(archive.namelist()), 10)
            for kind in ('freight', *self.examples, 'linecharge'):
                with self.subTest(kind=kind):
                    name = 'freightrate' if kind == 'freight' else kind
                    url = reverse(f'rates:{kind}_excel_export')
                    self.assertContains(self.client.get(reverse(f'rates:{name}_list')), url)
                    template = self.client.get(reverse(f'rates:{kind}_excel_template'))
                    headers = next(load_workbook(BytesIO(template.content)).active.values)
                    data = self.client.get(url).content
                    rows = list(load_workbook(BytesIO(data)).active.values)
                    self.assertEqual(rows[0], headers)
                    archived = archive.read(f'{kind}.xlsx')
                    self.assertEqual(list(load_workbook(BytesIO(archived)).active.values), rows)
                    if kind == 'freight':
                        self.assertEqual(len(rows), 1)  # Empty section retains the headers.
                        continue
                    upload = SimpleUploadedFile('export.xlsx', data)
                    result = self.client.post(reverse(f'rates:{kind}_excel_import'), {'excel_file': upload})
                    self.assertEqual(result.context['result'], {'created': 0, 'duplicates': [2], 'errors': []})

    def test_schedule_optional_fields_and_legacy_columns(self):
        row = self.examples['schedule'][1]
        template = self.client.get(reverse('rates:schedule_excel_template'))
        book = load_workbook(BytesIO(template.content))
        book.active.delete_cols(10, 3)
        book.active.append(row)
        stream = BytesIO()
        book.save(stream)
        url = reverse('rates:schedule_excel_import')
        result = self.client.post(url, {'excel_file': SimpleUploadedFile('legacy.xlsx', stream.getvalue())})
        self.assertEqual(result.context['result']['created'], 1)
        old = VesselSchedule.objects.get()
        self.assertIsNone(old.arrival_terminal_id)
        self.assertIsNone(old.departure_terminal_id)
        self.assertEqual(old.comments, '')
        new = [row[0], 'Судно 2', 'меньше 50', '<20', *row[4:]]
        invalid = self.upload('schedule', [new + ['Другой', 'Причал']])
        self.assertEqual(invalid.context['result']['created'], 0)
        imported = self.upload('schedule', [new + ['Причал', 'Другой', 'Подтвердить заранее']])
        self.assertEqual(imported.context['result']['created'], 1)
        data = self.client.get(reverse('rates:schedule_excel_export')).content
        sheet = load_workbook(BytesIO(data)).active
        values = dict(zip((c.value for c in sheet[1]), (c.value for c in sheet[3])))
        self.assertEqual(values['Наличие мест'], 'Меньше 50')
        self.assertEqual(values['Наличие контейнеров'], 'Меньше 20')
        self.assertEqual(values['Терминал отправления'], 'Причал (Порт)')
        self.assertEqual(values['Терминал прибытия'], 'Другой (Прибытие)')
        self.assertEqual(values['Комментарии'], 'Подтвердить заранее')
        duplicate = self.client.post(url, {'excel_file': SimpleUploadedFile('roundtrip.xlsx', data)})
        self.assertEqual(duplicate.context['result'], {'created': 0, 'duplicates': [2, 3], 'errors': []})

    def test_large_export_splits_at_import_limit_without_losing_rows(self):
        row = self.examples['schedule'][1]
        self.upload('schedule', [[row[0], name, *row[2:]] for name in ['A', 'B', 'C']])
        with patch('rates.excel_export.MAX_ROWS', 2):
            response = self.client.get(reverse('rates:schedule_excel_export'))
        with ZipFile(BytesIO(b''.join(response.streaming_content))) as archive:
            self.assertEqual(len(archive.namelist()), 2)
            vessels = []
            for filename in archive.namelist():
                sheet = load_workbook(BytesIO(archive.read(filename))).active
                vessels.extend(row[1] for row in list(sheet.values)[1:])
            self.assertEqual(vessels, ['A', 'B', 'C'])

    def test_bulk_exports_require_logist(self):
        self.client.force_login(User.objects.get(username='commerce'))
        self.assertNotContains(self.client.get(reverse('rates:freightrate_list')), 'Выгрузить Excel')
        for kind in ('all', 'freight', *self.examples, 'linecharge'):
            self.assertEqual(self.client.get(reverse(f'rates:{kind}_excel_export')).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('rates:all_excel_export')).status_code, 302)

    def test_invalid_rows_abort_entire_workbook(self):
        invalid = {
            'localcosts': [(3, 'Неизвестный'), (5, 'Другой'), (9, 101)],
            'dropoff': [(1, '2025-01-01'), (5, 'SOC'), (7, 'abc'), (8, 'XYZ')],
            'railimport': [(4, None), (4, 'Другой'), (6, 'Чужая'), (10, '25')],
            'railexport': [(2, 'Нет оператора'), (4, 'Чужая'), (10, '=2+2')],
            'schedule': [(2, None), (3, 'иногда'), (5, '2026-04-01'), (8, '2026-01-01')],
            'containerrelease': [(1, ''), (4, 'TANK'), (7, 'abc')],
            'autodelivery': [(2, ''), (5, 0), (6, '')],
        }
        for kind, changes in invalid.items():
            with self.subTest(kind=kind):
                model, row = self.examples[kind]
                rows = [row]
                for index, value in changes:
                    changed = row.copy()
                    changed[index] = value
                    rows.append(changed)
                result = self.upload(kind, rows).context['result']
                self.assertEqual([n for n, _ in result['errors']], list(range(3, 3 + len(changes))))
                self.assertEqual(result['created'], 0)
                self.assertFalse(model.objects.exists())
        self.assertEqual(Currencies.objects.count(), 2)

    def test_conflict_cannot_overwrite_cost_in_workbook_or_database(self):
        model, row = self.examples['dropoff']
        changed = row[:-2] + [200, 'USD']
        self.assertContains(self.upload('dropoff', [row, changed]), 'Конфликт со строкой 2')
        self.assertFalse(model.objects.exists())
        self.upload('dropoff', [row], omit_ownership=True)
        self.assertContains(self.upload('dropoff', [changed], omit_ownership=True), 'уже есть в базе')
        self.assertEqual(model.objects.get().drop_off_cost, 150)

    def test_linecharge_template_and_multiple_charges_for_one_tariff(self):
        url = reverse('rates:linecharge_excel_import')
        self.assertContains(self.client.get(reverse('rates:linecharge_list')), url)
        self.assertContains(self.client.get(url), reverse('rates:linecharge_excel_template'))
        self.upload('localcosts', [self.examples['localcosts'][1]])
        local = LocalCosts.objects.get()
        row = [local.pk, 'Оформление', '125,50', 'usd']
        rows = [row, [str(local.pk), 'Доставка', 700, 'RUB'], row]
        result = self.upload('linecharge', rows).context['result']
        self.assertEqual(result, {'created': 2, 'duplicates': [4], 'errors': []})
        result = self.upload('linecharge', rows).context['result']
        self.assertEqual(result, {'created': 0, 'duplicates': [2, 3, 4], 'errors': []})
        self.assertEqual(local.line_charges.count(), 2)
        charge = local.line_charges.get(charge_name='Оформление')
        self.assertEqual(charge.charge_amount, Decimal('125.50'))
        self.assertEqual(charge.currency.currency, 'USD')

    def test_bad_linecharge_rows_abort_import(self):
        self.upload('localcosts', [self.examples['localcosts'][1]])
        pk = LocalCosts.objects.get().pk
        rows = [[pk, 'Сбор', 10, 'USD'], [pk + 1, 'Сбор', 10, 'USD'],
                ['9' * 25, 'Сбор', 1, 'USD'], [1.25, 'Сбор', 10, 'USD'],
                [pk, ' ', 10, 'USD'], [pk, 'Сбор', -1, 'USD'],
                [pk, 'Сбор', 1, 'XYZ'], [pk, 'Сбор', '=2+2', 'USD']]
        result = self.upload('linecharge', rows).context['result']
        self.assertEqual([n for n, _ in result['errors']], list(range(3, 10)))
        self.assertEqual(result['created'], 0)
        self.assertFalse(LocalCostLineCharge.objects.exists())

    def test_commerce_cannot_import_or_download_templates(self):
        self.client.force_login(User.objects.get(username='commerce'))
        for kind in (*self.examples, 'linecharge'):
            with self.subTest(kind=kind):
                url = reverse(f'rates:{kind}_excel_import')
                self.assertNotContains(self.client.get(reverse(f'rates:{kind}_list')), url)
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url).status_code, 403)
                self.assertEqual(self.client.get(reverse(f'rates:{kind}_excel_template')).status_code, 403)
