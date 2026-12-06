from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import (
    Agents, Cities, ContainerSizesTypes, Currencies, LocalCostLineCharge,
    LocalCosts, Operator, Ports, RailStations, RailTariffExport,
    RailTariffImport, ShippingLines, Terminals,
)


class TariffPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.line = ShippingLines.objects.create(lines='Тестовая линия')
        cls.agent = Agents.objects.create(line=cls.line, agents='Агент А')
        cls.port = Ports.objects.create(country='Россия', sea_ports='Тестовый порт')
        cls.terminal = Terminals.objects.create(port=cls.port, terminal='Терминал А')
        cls.container = ContainerSizesTypes.objects.create(size='40', type='HC')
        cls.usd = Currencies.objects.create(currency='USD')
        cls.rub = Currencies.objects.create(currency='RUB')
        cls.city = Cities.objects.create(name='Тестовый город')
        cls.station = RailStations.objects.create(city=cls.city, station='Станция А')
        cls.operator = Operator.objects.create(name='Оператор А')
        cls.local = LocalCosts.objects.create(
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
            line=cls.line, agent=cls.agent, port=cls.port, terminal=cls.terminal,
            container_size=cls.container, container_type=cls.container,
            conversion=5, thc=100, currency_thc=cls.usd,
            thc_3d_cat=200, currency_thc_3d_cat=cls.rub,
        )
        LocalCostLineCharge.objects.create(local_cost=cls.local, charge_name='Документы', charge_amount=12, currency=cls.usd)
        data = dict(operator=cls.operator, port=cls.port, city=cls.city, station=cls.station,
                    container_size=cls.container, container_type=cls.container,
                    weight_choice='up_to_24t', rate=Decimal('500.00'), rate_currency=cls.usd,
                    security_cost=Decimal('25.00'), security_currency=cls.rub,
                    valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        cls.rail_import = RailTariffImport.objects.create(**data)
        cls.rail_export = RailTariffExport.objects.create(**data)

    def test_lists_display_correct_models_and_related_data(self):
        local = self.client.get(reverse('rates:localcosts_list'))
        self.assertContains(local, 'Тестовая линия')
        self.assertContains(local, 'Документы: 12.00 USD')
        self.assertContains(local, 'Терминал А')
        self.assertContains(local, '200.00 RUB')
        for kind in ('railimport', 'railexport'):
            response = self.client.get(reverse('rates:' + kind + '_list'))
            self.assertContains(response, 'Оператор А')
            self.assertContains(response, 'Станция А')
            self.assertContains(response, 'до 24 т')
            self.assertContains(response, '500.00 USD')
            self.assertContains(response, '25.00 RUB')
        self.assertContains(self.client.get(reverse('rates:railimport_list')), 'Порт отправления')
        self.assertContains(self.client.get(reverse('rates:railexport_list')), 'Порт назначения')

    def test_filters_and_invalid_input(self):
        for kind, owner, pk in [('localcosts', 'line', self.line.pk), ('railimport', 'operator', self.operator.pk), ('railexport', 'operator', self.operator.pk)]:
            url = reverse('rates:' + kind + '_list')
            with self.subTest(kind=kind):
                self.assertContains(self.client.get(url, {owner: pk, 'port': self.port.pk}), 'Тестовый порт')
                self.assertContains(self.client.get(url, {'q': 'несуществующее'}), 'Нет записей')
                self.assertContains(self.client.get(url, {'date_from': '2027-01-01'}), 'Нет записей')
                self.assertEqual(self.client.get(url, {'date_to': '2026-99-99', owner: 'abc'}).status_code, 200)

    def test_create_edit_delete_all_three(self):
        for kind, obj in [('localcosts', self.local), ('railimport', self.rail_import), ('railexport', self.rail_export)]:
            with self.subTest(kind=kind):
                create_url = reverse('rates:' + kind + '_create')
                edit_url = reverse('rates:' + kind + '_update', args=[obj.pk])
                delete_url = reverse('rates:' + kind + '_delete', args=[obj.pk])
                self.assertEqual(self.client.get(create_url).status_code, 200)
                self.assertEqual(self.client.get(edit_url).status_code, 200)
                self.assertEqual(self.client.get(delete_url).status_code, 200)
                data = {f.name: getattr(obj, f.attname) for f in obj._meta.fields if f.name != 'id'}
                data['valid_from'] = '2025-01-01'
                data['valid_to'] = '2025-12-31'
                self.assertRedirects(self.client.post(create_url, data), reverse('rates:' + kind + '_list'))
                data['valid_from'] = '2024-01-01'
                data['valid_to'] = '2024-12-31'
                self.assertRedirects(self.client.post(edit_url, data), reverse('rates:' + kind + '_list'))
                obj.refresh_from_db()
                self.assertEqual(obj.valid_from, date(2024, 1, 1))
                self.assertRedirects(self.client.post(delete_url), reverse('rates:' + kind + '_list'))
                self.assertFalse(type(obj).objects.filter(pk=obj.pk).exists())

    def test_rejects_inconsistent_relations_and_dates(self):
        other_city = Cities.objects.create(name='Другой город')
        data = {f.name: getattr(self.rail_import, f.attname) for f in self.rail_import._meta.fields if f.name != 'id'}
        data.update(city=other_city.pk, valid_from='2026-12-31', valid_to='2026-01-01')
        response = self.client.post(reverse('rates:railimport_create'), data)
        self.assertContains(response, 'Станция не относится к выбранному городу.')
        self.assertContains(response, 'Дата начала не может быть позже даты окончания.')

    def test_pagination_keeps_filters(self):
        for day in range(1, 27):
            LocalCosts.objects.create(
                valid_from=date(2025, 1, day), valid_to=date(2025, 12, 31),
                line=self.line, agent=self.agent, port=self.port, terminal=self.terminal,
                container_size=self.container, container_type=self.container,
                conversion=0, thc=1, currency_thc=self.usd, thc_3d_cat=2, currency_thc_3d_cat=self.rub,
            )
        response = self.client.get(reverse('rates:localcosts_list'), {'line': self.line.pk})
        self.assertContains(response, f'line={self.line.pk}&amp;page=2')
        self.assertEqual(len(response.context['rates']), 25)
        response = self.client.get(reverse('rates:localcosts_list'), {'line': self.line.pk, 'page': 2})
        self.assertEqual(len(response.context['rates']), 2)
