from datetime import date
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from .models import (
    Agents, Cities, ContainerSizesTypes, Currencies, DropOff, LocalCostLineCharge,
    LocalCosts, Operator, Ports, RailStations, RailTariffExport,
    RailTariffImport, ShippingLines, Terminals, VesselSchedule,
    ContainerOwner, ContainerRelease, AutoDelivery,
)


class AccessTests(TestCase):
    def test_login_next_and_logout(self):
        target = reverse('rates:railimport_list') + '?page=1'
        login = reverse('rates:login')
        response = self.client.get(target)
        self.assertRedirects(response, login + '?next=/freight/railimport_list%3Fpage%3D1')
        reader = User.objects.create_user('reader', password='test-password')
        reader.groups.add(Group.objects.get(name='commerce'))
        response = self.client.post(login, {'username': 'reader', 'password': 'test-password', 'next': target})
        self.assertRedirects(response, target)
        self.assertRedirects(self.client.post(reverse('rates:logout')), login)
        self.assertEqual(self.client.get(reverse('rates:route_calculator')).status_code, 302)

    def test_role_required_and_superuser_allowed(self):
        user = User.objects.create_user('new')
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('rates:freightrate_list')).status_code, 403)
        user.is_superuser = True
        user.save()
        self.assertEqual(self.client.get(reverse('rates:freightrate_create')).status_code, 200)

    def test_commerce_cannot_access_write_endpoints(self):
        reader = User.objects.create_user('reader', is_staff=True)
        reader.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(reader)
        urls = [reverse('rates:freight_excel_import'), reverse('rates:freight_excel_template'),
                reverse('admin:rates_freightrates_add')]
        for kind in ('freightrate', 'railimport', 'railexport', 'localcosts', 'linecharge', 'exchange_rate',
                     'dropoff', 'pickup', 'schedule', 'containerrelease', 'autodelivery', 'containerowner',
                     'ports', 'terminals', 'cities', 'lines', 'agents', 'railoperators', 'railstations'):
            urls.append(reverse(f'rates:{kind}_create'))
            for action in ('update', 'delete'):
                urls.append(reverse(f'rates:{kind}_{action}', args=[1]))
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url).status_code, 403)


class LogistTestCase(TestCase):
    def setUp(self):
        user = User.objects.create_user('editor')
        user.groups.add(Group.objects.get(name='logist'))
        self.client.force_login(user)


class TariffPagesTests(LogistTestCase):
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
        cls.rail_import = RailTariffImport.objects.create(terminal=cls.terminal, **data)
        cls.rail_export = RailTariffExport.objects.create(**data)

    def test_commerce_reads_tariffs_without_edit_links(self):
        reader = User.objects.create_user('reader')
        reader.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(reader)
        for kind, rate in [('railimport', self.rail_import), ('railexport', self.rail_export),
                           ('localcosts', self.local), ('linecharge', self.local.line_charges.get())]:
            with self.subTest(kind=kind):
                listing = self.client.get(reverse(f'rates:{kind}_list'))
                detail = reverse(f'rates:{kind}_detail', args=[rate.pk])
                self.assertContains(listing, detail)
                for path in ('/create/', '/edit/', '/delete/'):
                    self.assertNotContains(listing, path)
                self.assertContains(self.client.get(detail), 'К списку')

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

    def test_container_release_crud_and_owner_directory(self):
        owner_url = reverse('rates:containerowner_list')
        create_owner = reverse('rates:containerowner_create')
        self.assertRedirects(self.client.post(create_owner, {'name': 'Владелец А'}), owner_url)
        self.assertContains(self.client.get(owner_url), 'Владелец А')
        owner = ContainerOwner.objects.get()
        listing = reverse('rates:containerrelease_list')
        create = reverse('rates:containerrelease_create')
        data = dict(owner=owner.pk, issue_port=self.port.pk, container_size=self.container.pk,
                    container_type=self.container.pk, issue_rate='150.00', currency=self.usd.pk,
                    free_days='7', cnp_daily_cost='25.00', return_city=self.city.pk)
        self.assertContains(self.client.post(create, dict(data, issue_port='')), 'Место выдачи')
        self.assertContains(self.client.post(create, dict(data, return_port=self.port.pk)), 'Место сдачи')
        self.assertFalse(ContainerRelease.objects.exists())
        self.assertRedirects(self.client.post(create, data), listing)
        release = ContainerRelease.objects.get()
        self.assertContains(self.client.get(listing), 'Владелец А')
        self.assertContains(self.client.get(listing), '150.00 USD')
        self.assertContains(self.client.get(reverse('rates:containerrelease_detail', args=[release.pk])), 'Ставка выдачи')
        update = reverse('rates:containerrelease_update', args=[release.pk])
        self.assertRedirects(self.client.post(update, dict(data, free_days='10')), listing)
        self.assertEqual(ContainerRelease.objects.get().free_days, 10)
        reader = User.objects.create_user('reader')
        reader.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(reader)
        listing_response = self.client.get(listing)
        self.assertContains(listing_response, reverse('rates:containerrelease_detail', args=[release.pk]))
        self.assertNotContains(listing_response, '/create/')
        self.assertEqual(self.client.post(create, data).status_code, 403)
        self.assertEqual(self.client.post(create_owner, {'name': 'Владелец Б'}).status_code, 403)
        self.assertEqual(self.client.get(reverse('rates:containerowner_list')).status_code, 200)
        self.client.force_login(User.objects.get(username='editor'))
        self.assertRedirects(
            self.client.post(reverse('rates:containerrelease_delete', args=[release.pk])), listing)
        self.assertFalse(ContainerRelease.objects.exists())

    def test_auto_delivery_crud_validation_and_permissions(self):
        listing = reverse('rates:autodelivery_list')
        create = reverse('rates:autodelivery_create')
        data = dict(loading_station=self.station.pk, container_size=self.container.pk,
                    container_type=self.container.pk, weight='1200.50',
                    unloading_place='ул. Ленина, 10', comments='Позвонить заранее')
        self.assertContains(self.client.post(create, dict(data, loading_city=self.city.pk)), 'Место погрузки')
        self.assertContains(self.client.post(create, dict(data, weight='0')), 'Вес должен быть больше нуля')
        self.assertFalse(AutoDelivery.objects.exists())
        self.assertRedirects(self.client.post(create, data), listing)
        delivery = AutoDelivery.objects.get()
        self.assertContains(self.client.get(listing), 'Станция А')
        self.assertContains(self.client.get(listing), 'Позвонить заранее')
        self.assertContains(self.client.get(listing, {'q': 'Ленина'}), '1200.50')
        detail = self.client.get(reverse('rates:autodelivery_detail', args=[delivery.pk]))
        self.assertContains(detail, 'ул. Ленина, 10')
        update = reverse('rates:autodelivery_update', args=[delivery.pk])
        self.assertRedirects(self.client.post(update, dict(data, weight='1500')), listing)
        self.assertEqual(AutoDelivery.objects.get().weight, Decimal('1500.00'))
        reader = User.objects.create_user('reader')
        reader.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(reader)
        self.assertEqual(self.client.get(listing).status_code, 200)
        self.assertNotContains(self.client.get(listing), '/create/')
        self.assertEqual(self.client.post(create, data).status_code, 403)
        self.assertEqual(self.client.post(update, data).status_code, 403)
        self.client.force_login(User.objects.get(username='editor'))
        self.assertRedirects(self.client.post(reverse('rates:autodelivery_delete', args=[delivery.pk])), listing)
        self.assertFalse(AutoDelivery.objects.exists())

    def test_reference_directory_pages(self):
        from .models import Agents, Cities, Operator, Ports, RailStations, ShippingLines
        cases = [
            ('ports', Ports, {'country': 'Китай', 'sea_ports': 'Косидо'}, 'Косидо'),
            ('terminals', Terminals, {'port': self.port.pk, 'terminal': 'Новый терминал'}, 'Новый терминал'),
            ('cities', Cities, {'name': 'Новый город'}, 'Новый город'),
            ('lines', ShippingLines, {'lines': 'Новая линия'}, 'Новая линия'),
            ('agents', Agents, {'line': self.line.pk, 'agents': 'Новый агент'}, 'Новый агент'),
            ('railoperators', Operator, {'name': 'Новый оператор'}, 'Новый оператор'),
            ('railstations', RailStations, {'city': self.city.pk, 'station': 'Новая станция'}, 'Новая станция'),
        ]
        reader = User.objects.create_user('reader')
        reader.groups.add(Group.objects.get(name='commerce'))
        for kind, model, data, shown in cases:
            with self.subTest(kind=kind):
                listing = reverse(f'rates:{kind}_list')
                create = reverse(f'rates:{kind}_create')
                response = self.client.get(listing)
                self.assertContains(response, create)
                self.assertContains(response, 'Добавить')
                before = model.objects.count()
                self.assertRedirects(self.client.post(create, data), listing)
                self.assertContains(self.client.get(listing), shown)
                again = self.client.post(create, data)
                self.assertEqual(again.status_code, 200)
                self.assertTrue(again.context['form'].errors)
                self.assertEqual(model.objects.count(), before + 1)
                obj = model.objects.get(sea_ports='Косидо') if kind == 'ports' else model.objects.order_by('-pk').first()
                update = reverse(f'rates:{kind}_update', args=[obj.pk])
                rename = {
                    'ports': {'sea_ports': 'Косидо 2'},
                    'terminals': {'terminal': 'Терминал 2'},
                    'cities': {'name': 'Новый город 2'},
                    'lines': {'lines': 'Новая линия 2'},
                    'agents': {'agents': 'Новый агент 2'},
                    'railoperators': {'name': 'Новый оператор 2'},
                    'railstations': {'station': 'Новая станция 2'},
                }[kind]
                self.assertRedirects(self.client.post(update, dict(data, **rename)), listing)
                self.assertEqual(model.objects.count(), before + 1)
                final = next(iter(rename.values()))
                self.client.force_login(reader)
                listing_response = self.client.get(listing)
                self.assertContains(listing_response, final)
                self.assertNotContains(listing_response, '/create/')
                self.assertEqual(self.client.post(create, data).status_code, 403)
                self.client.force_login(User.objects.get(username='editor'))

    def test_sections_link_to_reference_directories(self):
        expected = {
            'freightrate': ['ports_list', 'terminals_list'],
            'dropoff': ['cities_list'],
            'pickup': ['cities_list'],
            'localcosts': ['lines_list', 'agents_list'],
            'railimport': ['railoperators_list', 'railstations_list'],
            'railexport': ['railoperators_list', 'railstations_list'],
        }
        for kind, names in expected.items():
            with self.subTest(kind=kind):
                response = self.client.get(reverse(f'rates:{kind}_list'))
                for name in names:
                    self.assertContains(response, reverse(f'rates:{name}'))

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
                'drop_off_cost': '450.50', 'currency': self.usd.pk, 'valid_from': '2026-02-01', 'valid_to': '2026-10-31'}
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


class FreightCalculationTests(LogistTestCase):
    @classmethod
    def setUpTestData(cls):
        from .models import ExchangeRate, FreightRates, FreightTerm
        cls.usd = Currencies.objects.create(currency='USD')
        cls.rub = Currencies.objects.create(currency='RUB')
        cls.line = ShippingLines.objects.create(lines='Линия')
        cls.agent1 = Agents.objects.create(line=cls.line, agents='Первый агент')
        cls.agent2 = Agents.objects.create(line=cls.line, agents='Второй агент')
        cls.port = Ports.objects.create(country='Россия', sea_ports='POL')
        cls.pod = Ports.objects.create(country='Россия', sea_ports='POD')
        cls.terminal1 = Terminals.objects.create(port=cls.port, terminal='Первый терминал')
        cls.terminal2 = Terminals.objects.create(port=cls.port, terminal='Второй терминал')
        cls.container = ContainerSizesTypes.objects.create(size='40', type='HC')
        cls.city = Cities.objects.create(name='Город')
        cls.terms = {code: FreightTerm.objects.create(code=code) for code in ('FI', 'FO', 'LI', 'LO')}
        local_data = dict(line=cls.line, port=cls.port, container_size=cls.container,
                          container_type=cls.container, valid_from=date(2026, 1, 1),
                          valid_to=date(2026, 12, 31), conversion=5,
                          thc_3d_cat=0, currency_thc_3d_cat=cls.usd)
        cls.local1 = LocalCosts.objects.create(agent=cls.agent1, terminal=cls.terminal1,
                                                thc=200, currency_thc=cls.usd, **local_data)
        cls.local2 = LocalCosts.objects.create(agent=cls.agent2, terminal=cls.terminal2,
                                                thc=9000, currency_thc=cls.rub, **local_data)
        for local, name, amount, currency in (
            (cls.local1, 'Документы', 20, cls.usd),
            (cls.local2, 'документы', 50, cls.usd),
            (cls.local1, 'Подача', 1800, cls.rub),
            (cls.local2, 'Подача', 900, cls.rub),
        ):
            LocalCostLineCharge.objects.create(local_cost=local, charge_name=name,
                                                charge_amount=amount, currency=currency)
        cls.exchange = ExchangeRate.objects.create(from_currency=cls.usd, to_currency=cls.rub,
                                                   effective_date=date(2025, 12, 1), rate=90)
        cls.drop = DropOff.objects.create(line=cls.line, city=cls.city, container_size=cls.container,
                                          container_type=cls.container, drop_off_cost=450,
                                          currency=cls.rub, valid_from=date(2026, 1, 1),
                                          valid_to=date(2026, 12, 31))
        cls.freight = FreightRates.objects.create(
            shipping_line=cls.line, container_size=cls.container, container_type=cls.container,
            valid_from=date(2026, 3, 1), valid_to=date(2026, 6, 30), freight_rate=1000,
            currency=cls.usd, pol=cls.port, pod=cls.pod, city=cls.city,
            freight_terms_in_pol=cls.terms['FI'], freight_terms_in_pod=cls.terms['FO'])

    def test_read_only_freight_card_for_both_roles(self):
        self.freight.comments = 'Особые условия перевозки'
        self.freight.save()
        url = reverse('rates:freightrate_detail', args=[self.freight.pk])
        for role in ('logist', 'commerce'):
            with self.subTest(role=role):
                user = User.objects.create_user(role)
                user.groups.add(Group.objects.get(name=role))
                self.client.force_login(user)
                listing = self.client.get(reverse('rates:freightrate_list'))
                self.assertContains(listing, url)
                if role == 'commerce':
                    self.assertNotContains(listing, 'Загрузить Excel')
                    self.assertNotContains(listing, '/edit/')
                detail = self.client.get(url, {'page': 2})
                self.assertContains(detail, 'Особые условия перевозки')
                self.assertContains(detail, '1325.00')
                self.assertContains(detail, '/freight/?page=2')
                self.assertNotContains(detail, 'Сохранить')
                self.assertEqual(self.client.post(url).status_code, 405 if role == 'logist' else 403)
        response = self.client.post(reverse('rates:route_calculator'), self.route_params(action='recalculate'))
        self.assertContains(response, url)

    def fresh(self):
        from .models import FreightRates
        return FreightRates.objects.get(pk=self.freight.pk)

    def test_fifo_maxima_each_and_currency_conversion(self):
        calc = self.fresh().calculation
        self.assertFalse(calc['partial'], calc['warnings'])
        self.assertEqual(calc['total'], Decimal('1325.00'))
        parts = {item['name'].lower(): item['amount'] for item in calc['items']}
        self.assertEqual(parts['thc'], Decimal('200'))
        self.assertEqual(parts['документы'], Decimal('50'))
        self.assertEqual(parts['подача'], Decimal('20'))
        self.assertEqual(parts['drop-off'], Decimal('5'))
        self.assertIn('Первый агент', next(x['source'] for x in calc['items'] if x['name'] == 'THC'))

    def test_other_terms_exclude_thc_and_all_charges(self):
        for pol, pod in [('FI', 'LO'), ('LI', 'FO'), ('LI', 'LO')]:
            with self.subTest(pol=pol, pod=pod):
                obj = self.fresh()
                obj.freight_terms_in_pol = self.terms[pol]
                obj.freight_terms_in_pod = self.terms[pod]
                calc = obj.calculation
                self.assertEqual(calc['total'], Decimal('1055.00'))
                self.assertFalse(calc['partial'])
                self.assertEqual({x['name'] for x in calc['items']}, {'Фрахт', 'Конвертация (5.00%)', 'Drop-off'})

    def test_agent_terminal_narrow_the_matching_records(self):
        obj = self.fresh()
        obj.agent = self.agent2
        obj.terminal = self.terminal2
        self.assertEqual(obj.calculation['total'], Decimal('1215.00'))
        self.assertFalse(obj.calculation['partial'])

    def test_missing_currency_rate_and_ambiguous_percentage_warn_partial(self):
        self.drop.currency = None
        self.drop.save()
        self.exchange.delete()
        self.local2.conversion = Decimal('10')
        self.local2.save()
        calc = self.fresh().calculation
        self.assertTrue(calc['partial'])
        self.assertEqual(calc['total'], Decimal('1250.00'))
        text = ' '.join(calc['warnings'])
        self.assertIn('разные проценты', text)
        self.assertIn('валюта не указана', text)
        self.assertIn('нет курса', text)
        response = self.client.get(reverse('rates:freightrate_list'))
        self.assertContains(response, 'Частичный итог')

    def test_latest_rate_before_freight_start_and_inverse(self):
        from .models import ExchangeRate
        ExchangeRate.objects.create(from_currency=self.usd, to_currency=self.rub,
                                    effective_date=date(2026, 2, 1), rate=100)
        ExchangeRate.objects.create(from_currency=self.usd, to_currency=self.rub,
                                    effective_date=date(2026, 4, 1), rate=200)
        calc = self.fresh().calculation
        self.assertEqual(calc['total'], Decimal('1322.50'))  # RUB 1800 = 18, drop-off = 4.5
        self.exchange.delete()
        ExchangeRate.objects.filter(effective_date=date(2026, 2, 1)).delete()
        ExchangeRate.objects.create(from_currency=self.rub, to_currency=self.usd,
                                    effective_date=date(2026, 2, 1), rate=Decimal('0.01'))
        self.assertEqual(self.fresh().calculation['total'], Decimal('1322.50'))

    def test_multiple_dropoffs_are_not_silently_summed(self):
        DropOff.objects.create(line=self.line, city=self.city, container_size=self.container,
                               container_type=self.container, drop_off_cost=100, currency=self.usd,
                               valid_from=date(2026, 2, 1), valid_to=date(2026, 8, 1))
        calc = self.fresh().calculation
        self.assertTrue(calc['partial'])
        self.assertEqual(calc['total'], Decimal('1320.00'))
        self.assertTrue(any('несколько подходящих записей Drop-off' in w for w in calc['warnings']))

    def test_freight_form_preview_without_saving(self):
        url = reverse('rates:freightrate_update', args=[self.freight.pk])
        response = self.client.get(url)
        self.assertContains(response, 'Первый агент')
        self.assertContains(response, '1325.00')
        data = {
            'valid_from': '2026-03-01', 'valid_to': '2026-06-30', 'shipping_line': self.line.pk,
            'agent': self.agent2.pk, 'terminal': self.terminal2.pk, 'container_size': self.container.pk,
            'container_type': self.container.pk, 'freight_rate': '1000.00', 'currency': self.usd.pk,
            'pol': self.port.pk, 'pod': self.pod.pk, 'freight_terms_in_pol': self.terms['FI'].pk,
            'freight_terms_in_pod': self.terms['FO'].pk, 'city': self.city.pk, 'preview': '1',
        }
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['calculation']['total'], Decimal('1215.00'))
        self.assertIsNone(self.fresh().agent_id)
        del data['preview']
        self.assertRedirects(self.client.post(url, data), reverse('rates:freightrate_list'))
        self.assertEqual(self.fresh().agent_id, self.agent2.pk)

    def test_exchange_rate_form_and_dropoff_currency_required(self):
        url = reverse('rates:exchange_rate_create')
        bad = {'from_currency': self.usd.pk, 'to_currency': self.usd.pk,
               'effective_date': '2026-01-01', 'rate': '0'}
        response = self.client.post(url, bad)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        data = {'line': self.line.pk, 'city': self.city.pk, 'container_size': self.container.pk,
                'container_type': self.container.pk, 'drop_off_cost': '1',
                'valid_from': '2027-01-01', 'valid_to': '2027-12-31'}
        response = self.client.post(reverse('rates:dropoff_create'), data)
        self.assertIn('currency', response.context['form'].errors)

    def test_same_named_charges_within_record_are_summed_before_maximum(self):
        LocalCostLineCharge.objects.create(local_cost=self.local1, charge_name='  ДОКУМЕНТЫ  ',
                                           charge_amount=45, currency=self.usd)
        calc = self.fresh().calculation
        self.assertEqual(calc['total'], Decimal('1340.00'))
        self.assertEqual(next(x['amount'] for x in calc['items'] if x['name'].strip().lower() == 'документы'), Decimal('65'))

    def test_no_local_record_and_included_dropoff(self):
        self.local1.delete()
        self.local2.delete()
        obj = self.fresh()
        obj.drop_off_included = True
        calc = obj.calculation
        self.assertEqual(calc['total'], Decimal('1000.00'))
        self.assertTrue(calc['partial'])
        self.assertIn('Не найдены подходящие локальные сборы', ' '.join(calc['warnings']))

    def test_invalid_agent_terminal_not_saved(self):
        other = ShippingLines.objects.create(lines='Другая линия')
        wrong_agent = Agents.objects.create(line=other, agents='Чужой агент')
        other_port = Ports.objects.create(country='Россия', sea_ports='Другой порт')
        wrong_terminal = Terminals.objects.create(port=other_port, terminal='Чужой терминал')
        data = {
            'valid_from': '2026-03-01', 'valid_to': '2026-06-30', 'shipping_line': self.line.pk,
            'agent': wrong_agent.pk, 'terminal': wrong_terminal.pk, 'container_size': self.container.pk,
            'container_type': self.container.pk, 'freight_rate': '1000', 'currency': self.usd.pk,
            'pol': self.port.pk, 'pod': self.pod.pk, 'freight_terms_in_pol': self.terms['FI'].pk,
            'freight_terms_in_pod': self.terms['FO'].pk, 'city': self.city.pk,
        }
        response = self.client.post(reverse('rates:freightrate_update', args=[self.freight.pk]), data)
        self.assertContains(response, 'Агент не относится к выбранной линии.')
        self.assertContains(response, 'Терминал не относится ни к порту POL, ни к порту POD.')
        self.assertIsNone(self.fresh().agent_id)

    def test_exchange_rate_crud_and_validation(self):
        from .models import ExchangeRate
        create = reverse('rates:exchange_rate_create')
        data = {'from_currency': self.rub.pk, 'to_currency': self.usd.pk,
                'effective_date': '2026-01-01', 'rate': '0.01234567'}
        self.assertRedirects(self.client.post(create, data), reverse('rates:exchange_rate_list'))
        rate = ExchangeRate.objects.get(from_currency=self.rub, to_currency=self.usd)
        response = self.client.get(reverse('rates:exchange_rate_list'))
        self.assertContains(response, '0.01234567')
        data['rate'] = '0.01000000'
        self.assertRedirects(self.client.post(reverse('rates:exchange_rate_update', args=[rate.pk]), data),
                             reverse('rates:exchange_rate_list'))
        rate.refresh_from_db()
        self.assertEqual(rate.rate, Decimal('0.01'))
        self.assertRedirects(self.client.post(reverse('rates:exchange_rate_delete', args=[rate.pk])),
                             reverse('rates:exchange_rate_list'))
        self.assertFalse(ExchangeRate.objects.filter(pk=rate.pk).exists())


    def test_pod_terminal_selects_pod_local_costs_and_allows_preview_and_save(self):
        self.port.sea_ports = 'NANSHA'
        self.port.save()
        self.pod.sea_ports = 'SAINT-PETERSBURG'
        self.pod.save()
        plp = Terminals.objects.create(port=self.pod, terminal='ПЛП')
        pod_local = LocalCosts.objects.create(
            line=self.line, port=self.pod, terminal=plp, agent=self.agent1,
            container_size=self.container, container_type=self.container,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31), conversion=5,
            thc=300, currency_thc=self.usd, thc_3d_cat=0, currency_thc_3d_cat=self.usd,
        )
        LocalCostLineCharge.objects.create(local_cost=pod_local, charge_name='Сбор ПЛП',
                                           charge_amount=75, currency=self.usd)
        # Без терминала остаётся прежний поиск по POL.
        self.assertEqual(self.fresh().calculation['total'], Decimal('1325.00'))
        obj = self.fresh()
        obj.terminal = plp
        self.assertEqual(obj.calculation['total'], Decimal('1430.00'))
        self.assertEqual(obj._get_local_costs().pk, pod_local.pk)
        self.assertEqual(obj.thc, Decimal('300'))
        self.assertTrue(any(item['name'] == 'Сбор ПЛП' for item in obj.calculation['items']))
        data = {
            'valid_from': '2026-03-01', 'valid_to': '2026-06-30', 'shipping_line': self.line.pk,
            'terminal': plp.pk, 'container_size': self.container.pk, 'container_type': self.container.pk,
            'freight_rate': '1000.00', 'currency': self.usd.pk, 'pol': self.port.pk, 'pod': self.pod.pk,
            'freight_terms_in_pol': self.terms['FI'].pk, 'freight_terms_in_pod': self.terms['FO'].pk,
            'city': self.city.pk, 'preview': '1',
        }
        url = reverse('rates:freightrate_update', args=[self.freight.pk])
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['calculation']['total'], Decimal('1430.00'))
        self.assertContains(response, 'Сбор ПЛП')
        self.assertIsNone(self.fresh().terminal_id)
        del data['preview']
        self.assertRedirects(self.client.post(url, data), reverse('rates:freightrate_list'))
        self.assertEqual(self.fresh().terminal_id, plp.pk)
        self.assertEqual(self.fresh().calculation['total'], Decimal('1430.00'))

    def test_terminal_outside_route_produces_partial_warning_in_calculation(self):
        other_port = Ports.objects.create(country='Россия', sea_ports='Вне маршрута')
        terminal = Terminals.objects.create(port=other_port, terminal='Терминал вне маршрута')
        obj = self.fresh()
        obj.terminal = terminal
        calc = obj.calculation
        self.assertTrue(calc['partial'])
        self.assertIn('не относится к POL или POD', ' '.join(calc['warnings']))
        self.assertFalse(any(item['kind'] in ('thc', 'line_charge') for item in calc['items']))

    def excel_upload(self, rows, headers=None):
        from io import BytesIO
        from openpyxl import Workbook
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .excel_import import COLUMNS
        book = Workbook()
        sheet = book.active
        sheet.append(headers or [label for _, label, _ in COLUMNS])
        for row in rows:
            sheet.append(row)
        stream = BytesIO()
        book.save(stream)
        return SimpleUploadedFile('rates.xlsx', stream.getvalue(),
                                  content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    def excel_row(self, **overrides):
        from .excel_import import COLUMNS
        values = {'valid_from': '01.03.2026', 'valid_to': '30.06.2026', 'shipping_line': 'Линия',
                  'agent': '', 'pol': 'POL', 'pod': 'POD', 'container_size_text': '40',
                  'container_type_text': 'HC', 'freight_rate': '1000.00', 'currency': 'USD',
                  'freight_terms_in_pol': 'FI', 'freight_terms_in_pod': 'FO',
                  'special_rate_note': 'Специальная', 'container_ownership': 'COC', 'comments': 'Импорт',
                  'drop_off_included': 'нет', 'city': 'Город'}
        values.update(overrides)
        return [values.get(key) for key, _, _ in COLUMNS]

    def test_freight_pagination_preserves_filters_and_exports_all_pages(self):
        from io import BytesIO
        from openpyxl import load_workbook
        from .models import FreightRates

        for day in range(1, 26):
            rate = self.fresh()
            rate.pk = None
            rate.valid_to = date(2026, 6, day)
            rate.save()
        url = reverse('rates:freightrate_list')
        filters = {'line': self.line.pk, 'pol': self.port.pk, 'q': 'POL'}
        listing = self.client.get(url, filters)
        self.assertContains(listing, 'Страница 1 из 2')
        self.assertContains(listing, f'line={self.line.pk}&amp;pol={self.port.pk}&amp;q=POL&amp;page=2')
        second = self.client.get(url, dict(filters, page=2))
        self.assertContains(second, 'Страница 2 из 2')
        self.assertContains(second, 'q=POL&amp;page=1')
        self.assertEqual([rate.pk for rate in second.context['rates']], [self.freight.pk])
        export = self.client.get(reverse('rates:freight_excel_export'), {'page': 2, 'q': 'missing'})
        sheet = load_workbook(BytesIO(export.content)).active
        self.assertEqual(len(list(sheet.values)), 27)
        self.assertEqual(FreightRates.objects.count(), 26)

    def test_freight_export_text_is_not_a_formula_and_reimports(self):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import load_workbook
        self.freight.agent = self.agent1
        self.freight.terminal = self.terminal1
        self.freight.comments = '=1+2'
        self.freight.save()
        data = self.client.get(reverse('rates:freight_excel_export')).content
        sheet = load_workbook(BytesIO(data)).active
        cells = dict(zip((cell.value for cell in sheet[1]), sheet[2]))
        self.assertEqual(cells['Комментарий'].data_type, 's')
        self.assertEqual(cells['Комментарий'].value, '=1+2')
        self.assertEqual(cells['Ставка фрахта'].value, 1000)
        response = self.client.post(reverse('rates:freight_excel_import'), {
            'excel_file': SimpleUploadedFile('freight.xlsx', data),
        })
        self.assertEqual(response.context['result'], {'created': 0, 'errors': [], 'duplicates': [2]})

    def test_excel_import_and_duplicate_skip_with_calculation(self):
        from .models import FreightRates
        LocalCosts.objects.update(container_ownership='COC')
        DropOff.objects.update(container_ownership='COC')
        url = reverse('rates:freight_excel_import')
        row = self.excel_row()
        response = self.client.post(url, {'excel_file': self.excel_upload([row, row])})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['result']['created'], 1)
        self.assertEqual(response.context['result']['duplicates'], [3])
        obj = FreightRates.objects.get(comments='Импорт')
        self.assertEqual(obj.container_ownership, 'COC')
        self.assertEqual(obj.calculation['total'], Decimal('1325.00'))
        response = self.client.post(url, {'excel_file': self.excel_upload([row])})
        self.assertEqual(response.context['result']['created'], 0)
        self.assertEqual(response.context['result']['duplicates'], [2])
        self.assertEqual(FreightRates.objects.filter(comments='Импорт').count(), 1)

    def test_excel_any_invalid_row_means_no_rows_saved(self):
        from .models import FreightRates
        count = FreightRates.objects.count()
        rows = [self.excel_row(), self.excel_row(shipping_line='НЕСУЩЕСТВУЮЩАЯ'),
                self.excel_row(container_type_text='COC'), self.excel_row(drop_off_included='да', city='')]
        response = self.client.post(reverse('rates:freight_excel_import'), {'excel_file': self.excel_upload(rows)})
        result = response.context['result']
        self.assertEqual(result['created'], 0)
        self.assertEqual([number for number, _ in result['errors']], [3, 4, 5])
        self.assertEqual(FreightRates.objects.count(), count)
        self.assertContains(response, 'Импорт отменён')

    def test_excel_boolean_true_requires_city_and_false_with_city_works(self):
        from .models import FreightRates
        rows = [self.excel_row(comments='С городом', drop_off_included='да', city='Город'),
                self.excel_row(comments='Без города', drop_off_included='', city='')]
        response = self.client.post(reverse('rates:freight_excel_import'), {'excel_file': self.excel_upload(rows)})
        self.assertEqual(response.context['result']['created'], 2)
        self.assertTrue(FreightRates.objects.get(comments='С городом').drop_off_included)
        self.assertIsNone(FreightRates.objects.get(comments='Без города').city)

    def test_excel_different_imported_field_is_not_duplicate(self):
        from .models import FreightRates
        rows = [self.excel_row(comments='Первый'), self.excel_row(comments='Второй')]
        response = self.client.post(reverse('rates:freight_excel_import'), {'excel_file': self.excel_upload(rows)})
        self.assertEqual(response.context['result']['created'], 2)
        self.assertEqual(FreightRates.objects.filter(comments__in=['Первый', 'Второй']).count(), 2)

    def test_excel_invalid_headers_file_and_formulas(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import FreightRates
        url = reverse('rates:freight_excel_import')
        count = FreightRates.objects.count()
        response = self.client.post(url, {'excel_file': self.excel_upload([['x']], headers=['Линия'])})
        self.assertContains(response, 'Отсутствуют обязательные столбцы')
        response = self.client.post(url, {'excel_file': SimpleUploadedFile('bad.xlsx', b'garbage')})
        self.assertContains(response, 'Не удалось прочитать')
        response = self.client.post(url, {'excel_file': self.excel_upload([self.excel_row(freight_rate='=2+2')])})
        self.assertIn('Формулы', response.context['result']['errors'][0][1])
        self.assertEqual(FreightRates.objects.count(), count)

    def test_excel_template_is_downloadable(self):
        from io import BytesIO
        from openpyxl import load_workbook
        response = self.client.get(reverse('rates:freight_excel_template'))
        self.assertEqual(response.status_code, 200)
        book = load_workbook(BytesIO(response.content), read_only=True)
        headers = [c.value for c in next(book.active.iter_rows())]
        self.assertIn('POL', headers)
        self.assertIn('POD', headers)
        self.assertIn('Принадлежность контейнера', headers)
        book.close()

    def test_matching_uses_logical_container_values_and_ownership(self):
        another = ContainerSizesTypes.objects.create(size='40', type='DC')
        LocalCosts.objects.filter(pk=self.local1.pk).update(container_size=another, container_ownership='COC')
        LocalCosts.objects.filter(pk=self.local2.pk).delete()
        DropOff.objects.update(container_ownership='COC')
        obj = self.fresh()
        obj.container_ownership = 'COC'
        calc = obj.calculation
        self.assertEqual(calc['total'], Decimal('1295.00'))
        self.assertFalse(calc['partial'])
        obj = self.fresh()
        obj.container_ownership = 'SOC'
        self.assertTrue(obj.calculation['partial'])
        self.assertFalse(any(item['kind'] == 'thc' for item in obj.calculation['items']))

    def test_excel_can_import_terminal_at_pod(self):
        from .models import FreightRates
        port_terminal = Terminals.objects.create(port=self.pod, terminal='ПЛП')
        response = self.client.post(reverse('rates:freight_excel_import'),
            {'excel_file': self.excel_upload([self.excel_row(terminal='ПЛП (POD)')])})
        self.assertEqual(response.context['result']['created'], 1)
        self.assertEqual(FreightRates.objects.get(comments='Импорт').terminal_id, port_terminal.pk)

    def test_excel_20_dc_coc_and_optional_terminal_header(self):
        from .excel_import import COLUMNS
        from .models import FreightRates
        ContainerSizesTypes.objects.create(size='20', type='DC')
        row = self.excel_row(container_size_text='20', container_type_text='DC', container_ownership='COC')
        headers = [label for key, label, _ in COLUMNS if key != 'terminal']
        terminal_index = [key for key, _, _ in COLUMNS].index('terminal')
        del row[terminal_index]
        response = self.client.post(reverse('rates:freight_excel_import'),
                                    {'excel_file': self.excel_upload([row], headers=headers)})
        self.assertEqual(response.context['result']['created'], 1)
        obj = FreightRates.objects.get(comments='Импорт')
        self.assertEqual((obj.container_size.size, obj.container_type.type, obj.container_ownership), ('20', 'DC', 'COC'))

    def make_rail(self, port=None, **kwargs):
        terminal, _ = Terminals.objects.get_or_create(port=self.pod, terminal='Причал А')
        if not self.freight.terminal_id:
            self.freight.terminal = terminal
            self.freight.save()
            for cost in (self.local1, self.local2):
                cost.port = self.pod
                cost.terminal = terminal
                cost.save()
        operator, _ = Operator.objects.get_or_create(name='ЖД оператор')
        station, _ = RailStations.objects.get_or_create(city=self.city, station='Москва-Товарная')
        data = dict(operator=operator, port=port or self.pod, terminal=terminal, city=self.city, station=station,
                    container_size=self.container, container_type=self.container, weight_choice='up_to_24t',
                    rate=Decimal('9000.00'), rate_currency=self.rub,
                    security_cost=Decimal('900.00'), security_currency=self.rub,
                    valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        data.update(kwargs)
        return RailTariffImport.objects.create(**data)

    def route_params(self, **extra):
        params = dict(pol=self.port.pk, city=self.city.pk, date='2026-03-01')
        params.update(extra)
        return params

    def test_schedule_crud_validation_and_permissions(self):
        listing = reverse('rates:schedule_list')
        create = reverse('rates:schedule_create')
        data = dict(line=self.line.pk, vessel='Восток', pol=self.port.pk, pod=self.pod.pk,
                    cut_off='2026-03-03', etd='2026-03-05', eta='2026-03-16',
                    space_available='1', containers_available='0')
        invalid = self.client.post(create, dict(data, cut_off='2026-03-06', eta='2026-03-04'))
        self.assertContains(invalid, 'Cut-off не может быть позже')
        self.assertContains(invalid, 'Приход не может быть раньше')
        self.assertFalse(VesselSchedule.objects.exists())
        self.assertRedirects(self.client.post(create, data), listing)
        sailing = VesselSchedule.objects.get()
        self.assertTrue(sailing.space_available)
        self.assertFalse(sailing.containers_available)
        self.assertContains(self.client.post(create, data), 'Такой рейс уже есть')
        self.assertContains(self.client.get(listing, {'q': 'Восток'}), '05.03.2026')
        self.assertContains(self.client.get(listing, {'date_from': '2026-03-06'}), 'Нет записей')
        update = reverse('rates:schedule_update', args=[sailing.pk])
        delete = reverse('rates:schedule_delete', args=[sailing.pk])
        self.assertContains(self.client.get(update), 'value="0" selected')
        self.assertRedirects(self.client.post(update, dict(data, vessel='Запад')), listing)
        reader = User.objects.create_user('reader')
        reader.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(reader)
        self.assertNotContains(self.client.get(listing), update)
        detail = self.client.get(reverse('rates:schedule_detail', args=[sailing.pk]))
        self.assertContains(detail, 'Запад')
        self.assertEqual(self.client.post(delete).status_code, 403)
        self.client.force_login(User.objects.get(username='editor'))
        self.assertRedirects(self.client.post(delete), listing)
        self.assertFalse(VesselSchedule.objects.exists())

    def test_schedule_terminals_limits_and_comments(self):
        create = reverse('rates:schedule_create')
        destination = Terminals.objects.create(port=self.pod, terminal='Причал прибытия')
        form = self.client.get(create)
        self.assertContains(form, f'data-port="{destination.port_id}"')
        for label in ('Меньше 100', 'Меньше 50', 'Меньше 20'):
            self.assertContains(form, label, count=2)
        data = dict(line=self.line.pk, vessel='Маяк', pol=self.port.pk, pod=self.pod.pk,
                    cut_off='2026-03-03', etd='2026-03-05', eta='2026-03-16',
                    space_available=100, containers_available=20, comments='Только по заявке',
                    departure_terminal=self.terminal1.pk, arrival_terminal=destination.pk)
        wrong = self.client.post(create, dict(data, departure_terminal=destination.pk,
                                               arrival_terminal=self.terminal1.pk))
        self.assertContains(wrong, 'не относится к POL')
        self.assertContains(wrong, 'не относится к POD')
        self.assertFalse(VesselSchedule.objects.exists())
        self.assertRedirects(self.client.post(create, data), reverse('rates:schedule_list'))
        sailing = VesselSchedule.objects.get()
        for url in (reverse('rates:schedule_list'), reverse('rates:schedule_detail', args=[sailing.pk])):
            response = self.client.get(url)
            for value in ('Только по заявке', 'Меньше 100', 'Меньше 20', 'Причал прибытия', self.terminal1.terminal):
                self.assertContains(response, value)
        url = reverse('rates:route_calculator')
        response = self.client.get(url, self.route_params())
        self.assertContains(response, 'Меньше 100')
        self.assertContains(response, 'Меньше 20')
        for terminal, expected in [(self.terminal1, [sailing]), (self.terminal2, []), (destination, [sailing]),
                                   (Terminals.objects.create(port=self.pod, terminal='Причал 2'), [])]:
            self.freight.terminal = terminal
            self.freight.save()
            response = self.client.get(url, self.route_params())
            self.assertEqual(response.context['rows'][0]['sailings'], expected)

    def test_rail_requires_exact_arrival_terminal(self):
        rail = self.make_rail()
        other = Terminals.objects.create(port=self.pod, terminal='Причал Б')
        self.make_rail(terminal=other, rate=1)
        self.make_rail(terminal=None, rate=2)
        url = reverse('rates:route_calculator')
        response = self.client.get(url, self.route_params())
        self.assertEqual([r['rail'] for r in response.context['rows']], [rail])
        self.assertContains(response, 'Причал А')
        rail.delete()
        self.assertIsNone(self.client.get(url, self.route_params()).context['rows'][0]['rail'])
        for terminal in (None, self.terminal1):
            self.freight.terminal = terminal
            self.freight.save()
            response = self.client.post(url, self.route_params(action='recalculate'))
            self.assertIsNone(response.context['rows'][0]['rail'])
            self.assertContains(response, 'не указан терминал прихода')

    def test_rail_form_rejects_wrong_port(self):
        rail = self.make_rail()
        data = {field.name: getattr(rail, field.attname) for field in rail._meta.fields if not field.primary_key}
        data['terminal'] = self.terminal1.pk
        response = self.client.post(reverse('rates:railimport_update', args=[rail.pk]), data)
        self.assertContains(response, 'Терминал не относится к порту отправления')
        rail.refresh_from_db()
        self.assertEqual(rail.terminal, self.freight.terminal)

    def test_sailings_grouped_by_route_and_date_in_calculator_and_export(self):
        from io import BytesIO
        from openpyxl import load_workbook
        data = dict(line=self.line, pol=self.port, pod=self.pod, cut_off=date(2026, 2, 23),
                    etd=date(2026, 3, 1), eta=date(2026, 7, 20), space_available=True,
                    containers_available=False)
        later = VesselSchedule.objects.create(vessel='Б', **dict(data, etd=date(2026, 6, 30),
                                                                  space_available=50, containers_available=True))
        first = VesselSchedule.objects.create(vessel='А', **data)
        for i, changes in enumerate([{'line': ShippingLines.objects.create(lines='Другая')},
                                     {'pol': self.pod}, {'pod': self.port},
                                     {'etd': date(2026, 2, 28)}, {'etd': date(2026, 7, 1)}]):
            VesselSchedule.objects.create(vessel=str(i), **dict(data, **changes))
        url = reverse('rates:route_calculator')
        response = self.client.get(url, self.route_params())
        self.assertEqual(len(response.context['rows']), 1)
        self.assertEqual(response.context['rows'][0]['sailings'], [first, later])
        self.assertContains(response, '01.03.2026 · А')
        self.assertContains(response, 'Cut-off прошёл')
        export = self.client.post(url, self.route_params(action='export'))
        headers, values = list(load_workbook(BytesIO(export.content)).active.values)
        result = dict(zip(headers, values))
        self.assertEqual(result['Судно'], 'А\nБ')
        self.assertEqual(result['Места'], 'Да\nМеньше 50')
        self.assertEqual(result['Контейнеры'], 'Нет\nДа')
        self.assertEqual(result['Выход (ETD)'], '01.03.2026\n30.06.2026')

    def test_route_calculator_variants_and_missing_rail(self):
        from .models import FreightRates
        rail = self.make_rail()
        self.make_rail(weight_choice='over_24t')
        second_port = Ports.objects.create(country='Россия', sea_ports='Врангель')
        freight = FreightRates.objects.get(pk=self.freight.pk)
        freight.pk = None
        freight.pod = second_port
        freight.save()
        url = reverse('rates:route_calculator')
        response = self.client.get(url, self.route_params())
        self.assertEqual(response.status_code, 200)
        rows = response.context['rows']
        self.assertEqual(len(rows), 3)
        self.assertEqual(sum(r['rail'] is None for r in rows), 1)
        self.assertTrue(all(r['opts']['drop'] for r in rows if r['rail']))
        rail_less = next(r for r in rows if not r['rail'])
        self.assertFalse(rail_less['opts']['drop'])
        # Строка без Ж/Д по умолчанию считается в режиме «доставка от порта на авто».
        self.assertTrue(rail_less['opts']['auto_port'])
        self.assertFalse(any('Ж/Д тариф не найден' in w for w in rail_less['warnings']))
        self.assertContains(response, 'Врангель')
        self.assertContains(response, 'до 24 т')
        self.assertContains(response, 'свыше 24 т')
        # Снятый флажок возвращает прежнее поведение: предупреждение об отсутствии Ж/Д.
        unchecked = self.client.post(url, self.route_params(action='recalculate'))
        rail_less = next(r for r in unchecked.context['rows'] if not r['rail'])
        self.assertFalse(rail_less['opts']['auto_port'])
        self.assertTrue(any('Ж/Д тариф не найден' in w for w in rail_less['warnings']))
        response = self.client.get(url, self.route_params(pod=self.pod.pk))
        self.assertEqual(len(response.context['rows']), 2)
        self.assertEqual({r['rail'].pk for r in response.context['rows']}, {rail.pk, rail.pk + 1})

    def test_route_calculator_recalculate_row_options_and_export(self):
        from io import BytesIO
        from openpyxl import load_workbook
        rail = self.make_rail()
        url = reverse('rates:route_calculator')
        key = f'{self.freight.pk}_{rail.pk}'
        params = self.route_params(**{f'drop_{key}': '1', f'security_{key}': '1',
                                      f'auto_{key}': '900', f'auto_currency_{key}': 'RUB', 'action': 'recalculate'})
        response = self.client.post(url, params)
        self.assertEqual(response.status_code, 200)
        row = response.context['rows'][0]
        self.assertFalse(row['warnings'], row['warnings'])
        self.assertEqual(row['calculation']['total'], Decimal('1325.00'))
        self.assertEqual(row['total_usd'], Decimal('1445.00'))
        self.assertEqual(row['total_rub'], Decimal('130050.00'))
        self.assertEqual(self.fresh().city_id, self.city.pk)
        self.assertContains(response, '1445.00')
        params['action'] = 'export'
        response = self.client.post(url, params)
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment', response['Content-Disposition'])
        sheet = load_workbook(BytesIO(response.content), data_only=True).active
        values = list(sheet.values)
        rowmap = dict(zip(values[0], values[1]))
        self.assertEqual(rowmap['Ставка авто'], 900)
        self.assertEqual(rowmap['Итог USD'], 1445)
        self.assertEqual(rowmap['Итог RUB'], 130050)
        self.assertEqual(rowmap['Охрана включена'], 'Да')
        self.assertEqual(rowmap['Drop-off'], 'Да')

    def test_auto_port_checkbox_is_per_row_and_keeps_rail_option(self):
        from io import BytesIO
        from openpyxl import load_workbook
        rail = self.make_rail()
        url = reverse('rates:route_calculator')
        # Строка с Ж/Д по умолчанию остаётся «фрахт + Ж/Д + авто».
        response = self.client.get(url, self.route_params())
        rows = response.context['rows']
        with_rail = next(r for r in rows if r['rail'])
        self.assertFalse(with_rail['opts']['auto_port'])
        self.assertContains(response, 'Доставка от порта на авто')
        rail_key = f'{self.freight.pk}_{rail.pk}'
        # Галка в этой строке исключает Ж/Д: итог = фрахт + авто.
        params = self.route_params(**{f'autoport_{rail_key}': '1', f'drop_{rail_key}': '1',
                                      f'auto_{rail_key}': '900', f'auto_currency_{rail_key}': 'RUB',
                                      'action': 'recalculate'})
        response = self.client.post(url, params)
        row = response.context['rows'][0]
        self.assertIsNone(row['rail'])
        self.assertFalse(row['warnings'], row['warnings'])
        # Фрахт с drop-off (1325) плюс авто 900 RUB по курсу 90 — без Ж/Д.
        self.assertEqual(row['total_usd'], Decimal('1335.00'))
        self.assertEqual(row['total_rub'], Decimal('120150.00'))
        self.assertTrue(row['is_best'])
        self.assertContains(response, f'id="autoport_{rail_key}" checked')
        params['action'] = 'export'
        response = self.client.post(url, params)
        values = list(load_workbook(BytesIO(response.content), data_only=True).active.values)
        rowmap = dict(zip(values[0], values[1]))
        self.assertEqual(rowmap['Доставка от порта'], 'Авто от порта')
        self.assertIsNone(rowmap['Ставка ЖД'])
        self.assertEqual(rowmap['Итог USD'], 1335)
        # Та же строка без галки — снова «фрахт + Ж/Д + авто».
        control_params = self.route_params(**{f'drop_{rail_key}': '1', f'auto_{rail_key}': '900',
                                              f'auto_currency_{rail_key}': 'RUB', 'action': 'export'})
        values = list(load_workbook(BytesIO(self.client.post(url, control_params).content),
                                    data_only=True).active.values)
        control_map = dict(zip(values[0], values[1]))
        self.assertEqual(control_map['Доставка от порта'], 'Ж/Д')
        self.assertEqual(control_map['Ставка ЖД'], 9000)
        # Фрахт+жёд+авто и фрахт+авто сосуществуют в одном поиске.
        from .models import FreightRates
        second_port = Ports.objects.create(country='Россия', sea_ports='Врангель')
        freight = FreightRates.objects.get(pk=self.freight.pk)
        freight.pk = None
        freight.pod = second_port
        freight.save()
        response = self.client.get(url, self.route_params())
        rows = response.context['rows']
        with_rail = next(r for r in rows if r['rail'])
        without_rail = next(r for r in rows if not r['rail'])
        self.assertFalse(with_rail['opts']['auto_port'])
        self.assertTrue(without_rail['opts']['auto_port'])

    def test_route_calculator_date_filters_and_mixed_conditions(self):
        from .models import FreightRates, ExchangeRate
        rail = self.make_rail()
        self.assertEqual(len(self.client.get(reverse('rates:route_calculator'), self.route_params(date='2027-01-01')).context['rows']), 0)
        self.local1.valid_from = date(2026, 4, 1)
        self.local1.valid_to = date(2026, 12, 31)
        self.local1.save()
        self.local2.valid_to = date(2026, 3, 15)
        self.local2.save()
        ExchangeRate.objects.create(from_currency=self.usd, to_currency=self.rub,
                                    effective_date=date(2026, 4, 1), rate=100)
        key = f'{self.freight.pk}_{rail.pk}'
        p = self.route_params(date='2026-04-15', **{f'drop_{key}': '1', f'auto_{key}': '0', f'auto_currency_{key}': 'USD'})
        response = self.client.post(reverse('rates:route_calculator'), p)
        row = response.context['rows'][0]
        self.assertEqual(row['calculation']['total'], Decimal('1292.50'))
        self.assertEqual(row['total_usd'], Decimal('1382.50'))
        self.assertEqual(row['total_rub'], Decimal('138250.00'))

    def test_route_calculator_city_and_container_filters(self):
        from .models import FreightRates
        other_city = Cities.objects.create(name='Другой город')
        other = FreightRates.objects.get(pk=self.freight.pk)
        other.pk = None
        other.city = other_city
        other.save()
        self.make_rail(container_ownership='SOC')
        url = reverse('rates:route_calculator')
        rows = self.client.get(url, self.route_params()).context['rows']
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]['rail'])
        self.assertEqual(rows[0]['freight'].pk, self.freight.pk)

    def test_route_calculator_missing_courses_and_invalid_auto_are_explicit(self):
        rail = self.make_rail()
        self.exchange.delete()
        url = reverse('rates:route_calculator')
        key = f'{self.freight.pk}_{rail.pk}'
        params = self.route_params(**{f'auto_{key}': '-2', f'auto_currency_{key}': 'USD', 'action': 'export'})
        response = self.client.post(url, params)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Исправьте ошибки стоимости авто')
        self.assertContains(response, 'нет курса')
        self.assertContains(response, 'Частичный итог')
        params[f'auto_{key}'] = '0'
        response = self.client.post(url, params)
        self.assertIn('attachment', response['Content-Disposition'])

    def test_route_calculator_locked_preincluded_dropoff(self):
        self.freight.drop_off_included = True
        self.freight.save()
        self.make_rail()
        url = reverse('rates:route_calculator')
        response = self.client.get(url, self.route_params())
        self.assertTrue(response.context['rows'][0]['opts']['drop'])
        self.assertContains(response, 'уже включён')
        self.assertContains(response, 'disabled')
        response = self.client.post(url, self.route_params(action='recalculate'))
        self.assertTrue(response.context['rows'][0]['opts']['drop'])

    def test_excel_escape_untrusted_formulas(self):
        from io import BytesIO
        from openpyxl import load_workbook
        self.port.sea_ports = '=evil()'
        self.port.save()
        url = reverse('rates:route_calculator')
        response = self.client.post(url, self.route_params(action='export'))
        sheet = load_workbook(BytesIO(response.content), data_only=False).active
        self.assertEqual(sheet['A2'].value, "'=evil()")
        self.assertNotEqual(sheet['A2'].data_type, 'f')

    def test_route_multiple_rows_remain_independent(self):
        rail1 = self.make_rail()
        rail2 = self.make_rail(weight_choice='over_24t')
        key1, key2 = f'{self.freight.pk}_{rail1.pk}', f'{self.freight.pk}_{rail2.pk}'
        data = self.route_params(**{
            f'drop_{key1}': '1', f'auto_{key1}': '90', f'auto_currency_{key1}': 'RUB',
            f'auto_{key2}': '100', f'auto_currency_{key2}': 'USD', f'security_{key2}': '1',
            'action': 'recalculate',
        })
        response = self.client.post(reverse('rates:route_calculator'), data)
        rows = {r['key']: r for r in response.context['rows']}
        self.assertEqual(rows[key1]['total_usd'], Decimal('1426.00'))
        self.assertEqual(rows[key2]['total_usd'], Decimal('1530.00'))
        self.assertTrue(rows[key1]['opts']['drop'])
        self.assertFalse(rows[key2]['opts']['drop'])
        self.assertFalse(rows[key1]['opts']['security'])
        self.assertTrue(rows[key2]['opts']['security'])

    def test_route_missing_dropoff_and_course_are_flagged_in_export(self):
        from io import BytesIO
        from openpyxl import load_workbook
        rail = self.make_rail()
        self.drop.delete()
        key = f'{self.freight.pk}_{rail.pk}'
        data = self.route_params(**{f'drop_{key}': '1', f'auto_{key}': '0',
                                    f'auto_currency_{key}': 'USD', 'action': 'export'})
        response = self.client.post(reverse('rates:route_calculator'), data)
        values = list(load_workbook(BytesIO(response.content), data_only=True).active.values)
        row = dict(zip(values[0], values[1]))
        self.assertIn('Не найдена стоимость Drop-off', row['Статус и предупреждения'])

    def test_route_calculator_invalid_form_input(self):
        url = reverse('rates:route_calculator')
        for params in ({'pol': 'nonsense', 'city': self.city.pk, 'date': '2026-03-01'},
                       {'pol': self.port.pk, 'city': self.city.pk, 'date': '2026-99-99'}):
            response = self.client.get(url, params)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors)
            self.assertIsNone(response.context['rows'])

    def test_calculator_container_selection_filters_on_size_and_physical_type(self):
        from .models import FreightRates
        from .route_calculator import RouteSearchForm
        pair20 = ContainerSizesTypes.objects.create(size='20', type='DC')
        size_reference = ContainerSizesTypes.objects.create(size='20', type='HC')
        legacy = ContainerSizesTypes.objects.create(size='20', type='COC')
        f = FreightRates.objects.get(pk=self.freight.pk)
        f.pk = None
        # Размер и тип в старой модели хранятся разными ссылками.
        f.container_size = size_reference
        f.container_type = pair20
        f.save()
        url = reverse('rates:route_calculator')
        response = self.client.get(url, self.route_params(container=pair20.pk))
        self.assertEqual([row['freight'].pk for row in response.context['rows']], [f.pk])
        self.assertContains(response, f'name="container" value="{pair20.pk}"')
        response = self.client.post(url, self.route_params(container=pair20.pk, action='recalculate'))
        self.assertEqual([row['freight'].pk for row in response.context['rows']], [f.pk])
        response = self.client.get(url, self.route_params(container=self.container.pk))
        self.assertEqual([row['freight'].pk for row in response.context['rows']], [self.freight.pk])
        response = self.client.get(url, self.route_params())
        self.assertEqual(len(response.context['rows']), 2)
        self.assertFalse(RouteSearchForm().fields['container'].queryset.filter(pk=legacy.pk).exists())

    def test_calculator_sorts_complete_usd_and_marks_only_best_with_ties(self):
        first = self.make_rail()
        second = self.make_rail(weight_choice='over_24t', rate=18000)
        key1, key2 = f'{self.freight.pk}_{first.pk}', f'{self.freight.pk}_{second.pk}'
        data = self.route_params(**{f'drop_{key1}': '1', f'auto_{key1}': '100', f'auto_currency_{key1}': 'USD',
                                    f'drop_{key2}': '1', f'auto_{key2}': '0', f'auto_currency_{key2}': 'USD',
                                    'action': 'recalculate'})
        response = self.client.post(reverse('rates:route_calculator'), data)
        rows = response.context['rows']
        self.assertEqual(rows[0]['total_usd'], Decimal('1525.00'))
        self.assertEqual(rows[1]['total_usd'], Decimal('1525.00'))
        self.assertTrue(rows[0]['is_best'] and rows[1]['is_best'])
        self.assertContains(response, 'Лучшая цена', count=2)
        data[f'auto_{key1}'] = '101'
        response = self.client.post(reverse('rates:route_calculator'), data)
        rows = response.context['rows']
        self.assertEqual([r['key'] for r in rows], [key2, key1])
        self.assertEqual([r['is_best'] for r in rows], [True, False])

    def test_calculator_partial_not_marked_best_or_sorted_before_complete(self):
        first = self.make_rail()
        second = self.make_rail(weight_choice='over_24t', rate=100)
        key1, key2 = f'{self.freight.pk}_{first.pk}', f'{self.freight.pk}_{second.pk}'
        data = self.route_params(**{f'drop_{key1}': '1', f'auto_{key1}': '100', f'auto_currency_{key1}': 'USD',
                                    f'drop_{key2}': '1', f'auto_{key2}': '', f'auto_currency_{key2}': 'USD'})
        response = self.client.post(reverse('rates:route_calculator'), data)
        rows = response.context['rows']
        self.assertEqual(rows[0]['key'], key1)
        self.assertLess(rows[1]['total_usd'], rows[0]['total_usd'])
        self.assertEqual([r['is_best'] for r in rows], [True, False])
        response = self.client.get(reverse('rates:route_calculator'), self.route_params())
        self.assertFalse(any(r['is_best'] for r in response.context['rows']))
        self.assertNotContains(response, 'Лучшая цена')

    def test_calculator_export_retains_filter_sort_and_green_style(self):
        from io import BytesIO
        from openpyxl import load_workbook
        first = self.make_rail()
        second = self.make_rail(weight_choice='over_24t', rate=18000)
        key1, key2 = f'{self.freight.pk}_{first.pk}', f'{self.freight.pk}_{second.pk}'
        data = self.route_params(container=self.container.pk, **{
            f'drop_{key1}': '1', f'auto_{key1}': '1000', f'auto_currency_{key1}': 'USD',
            f'drop_{key2}': '1', f'auto_{key2}': '0', f'auto_currency_{key2}': 'USD', 'action': 'export'})
        response = self.client.post(reverse('rates:route_calculator'), data)
        sheet = load_workbook(BytesIO(response.content)).active
        headers = {cell.value: cell.column for cell in sheet[1]}
        self.assertEqual(sheet.cell(2, headers['Вес']).value, 'свыше 24 т')
        self.assertEqual(sheet['A2'].fill.fgColor.rgb, '00C6EFCE')
        self.assertNotEqual(sheet['A3'].fill.fgColor.rgb, '00C6EFCE')
        self.assertLess(sheet.cell(2, headers['Итог USD']).value, sheet.cell(3, headers['Итог USD']).value)

    def test_calculator_truncated_does_not_claim_global_minimum(self):
        from unittest.mock import patch
        rail1 = self.make_rail()
        self.make_rail(weight_choice='over_24t')
        key = f'{self.freight.pk}_{rail1.pk}'
        data = self.route_params(**{f'drop_{key}': '1', f'auto_{key}': '0', f'auto_currency_{key}': 'USD'})
        with patch('rates.route_calculator.MAX_ROWS', 1):
            response = self.client.post(reverse('rates:route_calculator'), data)
        self.assertTrue(response.context['truncated'])
        self.assertFalse(any(row['is_best'] for row in response.context['rows']))
