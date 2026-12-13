from datetime import date
from decimal import Decimal
from io import BytesIO

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from .models import (Agents, Cities, ContainerSizesTypes, Currencies, DropOff, LocalCostLineCharge, LocalCosts,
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

    def test_invalid_rows_abort_entire_workbook(self):
        invalid = {
            'localcosts': [(3, 'Неизвестный'), (5, 'Другой'), (9, 101)],
            'dropoff': [(1, '2025-01-01'), (5, 'SOC'), (7, -1), (8, 'XYZ')],
            'railimport': [(4, None), (4, 'Другой'), (6, 'Чужая'), (10, '25')],
            'railexport': [(2, 'Нет оператора'), (4, 'Чужая'), (10, '=2+2')],
            'schedule': [(2, None), (3, 'иногда'), (5, '2026-04-01'), (8, '2026-01-01')],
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
