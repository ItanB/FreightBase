from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import (
    Agents, Cities, ContainerSizesTypes, Currencies, DropOff, LocalCostLineCharge,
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


    def test_dropoff_create_list_edit_delete_and_validation(self):
        base = reverse('rates:dropoff_list')
        create = reverse('rates:dropoff_create')
        data = {'line': self.line.pk, 'city': self.city.pk,
                'container_size': self.container.pk, 'container_type': self.container.pk,
                'drop_off_cost': '450.50', 'valid_from': '2026-02-01', 'valid_to': '2026-10-31'}
        self.assertEqual(self.client.get(create).status_code, 200)
        bad = dict(data, valid_from='2026-11-01')
        response = self.client.post(create, bad)
        self.assertContains(response, 'Дата начала не может быть позже даты окончания.')
        self.assertFalse(DropOff.objects.exists())
        self.assertRedirects(self.client.post(create, data), base)
        obj = DropOff.objects.get()
        response = self.client.get(base, {'line': self.line.pk, 'city': self.city.pk})
        self.assertContains(response, 'Тестовый город')
        self.assertContains(response, '450.50')
        self.assertContains(self.client.get(base, {'q': 'нет совпадений'}), 'Нет записей')
        self.assertContains(self.client.get(base, {'date_from': '2027-01-01'}), 'Нет записей')
        update = reverse('rates:dropoff_update', args=[obj.pk])
        data['drop_off_cost'] = '99.99'
        self.assertEqual(self.client.get(update).status_code, 200)
        self.assertRedirects(self.client.post(update, data), base)
        obj.refresh_from_db()
        self.assertEqual(obj.drop_off_cost, Decimal('99.99'))
        delete = reverse('rates:dropoff_delete', args=[obj.pk])
        self.assertEqual(self.client.get(delete).status_code, 200)
        self.assertTrue(DropOff.objects.filter(pk=obj.pk).exists())
        self.assertRedirects(self.client.post(delete), base)
        self.assertFalse(DropOff.objects.filter(pk=obj.pk).exists())

    def test_charges_create_list_edit_delete_and_parent_selection(self):
        base = reverse('rates:linecharge_list')
        create = reverse('rates:linecharge_create')
        data = {'local_cost': self.local.pk, 'charge_name': 'Дополнительная плата',
                'charge_amount': '42.50', 'currency': self.rub.pk}
        response = self.client.get(create, {'local_cost': self.local.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['form'].initial['local_cost'], str(self.local.pk))
        self.assertContains(response, 'Терминал А')
        self.assertContains(response, 'Агент А')
        self.assertContains(self.client.get(reverse('rates:localcosts_list')),
                            create + '?local_cost=' + str(self.local.pk))
        self.assertRedirects(self.client.post(create, data), base)
        obj = LocalCostLineCharge.objects.get(charge_name='Дополнительная плата')
        response = self.client.get(base, {'local_cost': self.local.pk, 'line': self.line.pk, 'port': self.port.pk})
        self.assertContains(response, 'Дополнительная плата')
        self.assertContains(response, '42.50 RUB')
        self.assertContains(response, 'Терминал А')
        self.assertContains(response, '01.01.2026')
        self.assertContains(self.client.get(base, {'q': 'не найдено'}), 'Нет записей')
        self.assertContains(self.client.get(base, {'date_from': '2027-01-01'}), 'Нет записей')
        update = reverse('rates:linecharge_update', args=[obj.pk])
        self.assertEqual(self.client.get(update).status_code, 200)
        data['charge_amount'] = '55.00'
        self.assertRedirects(self.client.post(update, data), base)
        obj.refresh_from_db()
        self.assertEqual(obj.charge_amount, Decimal('55.00'))
        delete = reverse('rates:linecharge_delete', args=[obj.pk])
        self.assertEqual(self.client.get(delete).status_code, 200)
        self.assertRedirects(self.client.post(delete), base)
        self.assertTrue(LocalCosts.objects.filter(pk=self.local.pk).exists())
        self.assertFalse(LocalCostLineCharge.objects.filter(pk=obj.pk).exists())

    def test_linecharge_rejects_invalid_parent_and_empty_fields(self):
        url = reverse('rates:linecharge_create')
        data = {'local_cost': 999, 'charge_name': 'Тест', 'charge_amount': '1.00', 'currency': self.usd.pk}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertIn('local_cost', response.context['form'].errors)
        self.assertFalse(LocalCostLineCharge.objects.filter(charge_name='Тест').exists())
        response = self.client.get(url, {'local_cost': '99999999999999999999'})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('local_cost', response.context['form'].initial)

    def test_linecharge_filter_pagination_and_preserved_filters(self):
        for i in range(26):
            LocalCostLineCharge.objects.create(local_cost=self.local, charge_name=f'Документ {i}',
                                               charge_amount=5, currency=self.usd)
        url = reverse('rates:linecharge_list')
        response = self.client.get(url, {'local_cost': self.local.pk, 'q': 'Документ'})
        self.assertEqual(len(response.context['rates']), 25)
        self.assertContains(response, 'page=2')
        self.assertContains(response, f'local_cost={self.local.pk}')
        response = self.client.get(url, {'local_cost': self.local.pk, 'q': 'Документ', 'page': 2})
        self.assertEqual(len(response.context['rates']), 2)

    def test_new_filters_handle_malformed_values(self):
        for kind in ('dropoff', 'linecharge'):
            response = self.client.get(reverse('rates:' + kind + '_list'),
                                       {'line': '99999999999999999999', 'date_from': '2026-99-99'})
            self.assertEqual(response.status_code, 200)
