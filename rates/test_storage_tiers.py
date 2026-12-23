"""Хранение и demurrage: прогрессивные интервалы и поля импорт/экспорт на линиях."""
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from .models import (
    Cities, ContainerSizesTypes, Currencies, Ports, RailStations, ShippingLines,
    StorageDemurrage, Terminals,
)


class StorageTierModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.line = ShippingLines.objects.create(lines='Линия dd')
        cls.city = Cities.objects.create(name='Город')
        cls.station = RailStations.objects.create(city=cls.city, station='Станция')
        cls.usd = Currencies.objects.create(currency='USD')

    def test_exactly_one_object_required(self):
        tier = StorageDemurrage(days_from=0, days_to=10, rate_per_day=20, currency=self.usd)
        with self.assertRaisesMessage(Exception, 'ровно одно'):
            tier.full_clean()
        tier.line = self.line
        tier.station = self.station
        with self.assertRaisesMessage(Exception, 'ровно одно'):
            tier.full_clean()

    def test_interval_to_must_be_greater_than_from(self):
        tier = StorageDemurrage(line=self.line, days_from=10, days_to=10,
                                rate_per_day=20, currency=self.usd)
        with self.assertRaisesMessage(Exception, 'Интервал до'):
            tier.full_clean()

    def test_kind_and_period_follow_object(self):
        dem = StorageDemurrage.objects.create(
            line=self.line, days_from=10, days_to=20,
            rate_per_day=Decimal('40.00'), currency=self.usd)
        self.assertEqual(dem.kind, 'Demurrage/detention')
        self.assertEqual(dem.period_display, '10–20')
        store = StorageDemurrage.objects.create(
            station=self.station, days_from=20,
            rate_per_day=Decimal('50.00'), currency=self.usd)
        self.assertEqual(store.kind, 'Хранение')
        self.assertEqual(store.period_display, 'свыше 20')


class StorageTierViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.line = ShippingLines.objects.create(lines='Линия списка')
        cls.city = Cities.objects.create(name='Город списка')
        cls.station = RailStations.objects.create(city=cls.city, station='Станция списков')
        from .models import Ports
        cls.port = Ports.objects.create(country='Россия', sea_ports='Порт списка')
        cls.terminal = Terminals.objects.create(port=cls.port, terminal='Терминал списка')
        cls.usd = Currencies.objects.create(currency='USD')
        cls.ct20 = ContainerSizesTypes.objects.create(size='20', type='DC')
        cls.export_row = StorageDemurrage.objects.create(
            line=cls.line, direction='Экспорт', days_from=0, days_to=10,
            rate_per_day=Decimal('20.00'), currency=cls.usd, comments='Экспортный интервал')
        cls.import_row = StorageDemurrage.objects.create(
            terminal=cls.terminal, direction='Импорт', days_from=10, days_to=20,
            rate_per_day=Decimal('40.00'), currency=cls.usd)

    def setUp(self):
        user = User.objects.create_user('logist-storage')
        user.groups.add(Group.objects.get(name='logist'))
        self.client.force_login(user)

    def test_list_page_and_menu_entry(self):
        response = self.client.get(reverse('rates:storagedemurrage_list'))
        self.assertContains(response, 'Хранение и demurrage')
        self.assertContains(response, 'Добавить интервалы')
        self.assertContains(response, 'Экспортный интервал')
        self.assertContains(response, 'Demurrage/detention')
        self.assertContains(response, 'Хранение')
        self.assertContains(response, '<th>Размер</th>')

    def test_filters_by_direction_and_search(self):
        response = self.client.get(reverse('rates:storagedemurrage_list'), {'direction': 'Импорт'})
        self.assertContains(response, 'Терминал списка')
        self.assertNotContains(response, 'Экспортный интервал')
        response = self.client.get(reverse('rates:storagedemurrage_list'), {'q': 'Станция списков'})
        self.assertContains(response, 'Нет записей')

    def test_add_page_renders_formset(self):
        response = self.client.get(reverse('rates:storagedemurrage_add'))
        self.assertContains(response, 'form-TOTAL_FORMS')
        self.assertContains(response, 'Добавить строку')

    def test_add_formset_creates_rows(self):
        url = reverse('rates:storagedemurrage_add')
        data = {
            'form-TOTAL_FORMS': '2', 'form-INITIAL_FORMS': '0',
            'form-MIN_NUM_FORMS': '0', 'form-MAX_NUM_FORMS': '1000',
            'form-0-line': self.line.pk, 'form-0-terminal': '', 'form-0-station': '',
            'form-0-direction': '', 'form-0-days_from': '0', 'form-0-days_to': '10',
            'form-0-container_size': self.ct20.pk,
            'form-0-rate_per_day': '20', 'form-0-currency': self.usd.pk, 'form-0-comments': '',
            'form-1-line': '', 'form-1-terminal': '', 'form-1-station': self.station.pk,
            'form-1-direction': 'Экспорт', 'form-1-days_from': '20', 'form-1-days_to': '',
            'form-1-rate_per_day': '50', 'form-1-currency': self.usd.pk, 'form-1-comments': 'Свыше 20',
        }
        response = self.client.post(url, data)
        self.assertRedirects(response, reverse('rates:storagedemurrage_list'))
        self.assertEqual(StorageDemurrage.objects.filter(station=self.station).count(), 1)
        created = StorageDemurrage.objects.get(station=self.station)
        self.assertEqual(created.days_to, None)
        self.assertEqual(created.direction, 'Экспорт')
        sized = StorageDemurrage.objects.get(line=self.line, days_to=10, container_size=self.ct20)
        self.assertEqual(sized.container_size, self.ct20)
        # Пустое направление TariffForm хранит как NULL — шаблон покажет «Оба».
        self.assertFalse(sized.direction)

    def test_add_formset_requires_at_least_one_row(self):
        url = reverse('rates:storagedemurrage_add')
        data = {
            'form-TOTAL_FORMS': '1', 'form-INITIAL_FORMS': '0',
            'form-MIN_NUM_FORMS': '0', 'form-MAX_NUM_FORMS': '1000',
            'form-0-line': '', 'form-0-terminal': '', 'form-0-station': '',
            'form-0-direction': '', 'form-0-days_from': '', 'form-0-days_to': '',
            'form-0-rate_per_day': '', 'form-0-currency': '', 'form-0-comments': '',
        }
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Добавьте хотя бы один интервал')
        self.assertEqual(StorageDemurrage.objects.count(), 2)

    def test_add_formset_rejects_two_objects(self):
        url = reverse('rates:storagedemurrage_add')
        data = {
            'form-TOTAL_FORMS': '1', 'form-INITIAL_FORMS': '0',
            'form-MIN_NUM_FORMS': '0', 'form-MAX_NUM_FORMS': '1000',
            'form-0-line': self.line.pk, 'form-0-terminal': self.terminal.pk, 'form-0-station': '',
            'form-0-direction': '', 'form-0-days_from': '0', 'form-0-days_to': '',
            'form-0-rate_per_day': '10', 'form-0-currency': self.usd.pk, 'form-0-comments': '',
        }
        response = self.client.post(url, data)
        self.assertContains(response, 'ровно одно')

    def test_update_and_delete(self):
        edit = reverse('rates:storagedemurrage_update', args=[self.export_row.pk])
        self.assertEqual(self.client.get(edit).status_code, 200)
        data = {'line': self.line.pk, 'terminal': '', 'station': '',
                'direction': 'Импорт', 'days_from': '5', 'days_to': '15',
                'rate_per_day': '25', 'currency': self.usd.pk, 'comments': 'Обновлено'}
        response = self.client.post(edit, data)
        self.assertRedirects(response, reverse('rates:storagedemurrage_list'))
        self.export_row.refresh_from_db()
        self.assertEqual(self.export_row.direction, 'Импорт')
        delete = reverse('rates:storagedemurrage_delete', args=[self.export_row.pk])
        response = self.client.post(delete)
        self.assertRedirects(response, reverse('rates:storagedemurrage_list'))
        self.assertFalse(StorageDemurrage.objects.filter(pk=self.export_row.pk).exists())

    def test_commerce_can_read_but_not_write(self):
        reader = User.objects.create_user('reader-storage')
        reader.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(reader)
        self.assertEqual(self.client.get(reverse('rates:storagedemurrage_list')).status_code, 200)
        for url in (reverse('rates:storagedemurrage_add'),
                    reverse('rates:storagedemurrage_update', args=[self.export_row.pk]),
                    reverse('rates:storagedemurrage_delete', args=[self.export_row.pk])):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url).status_code, 403)


class ShippingLinesDemurrageFieldsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usd = Currencies.objects.create(currency='USD')

    def setUp(self):
        user = User.objects.create_user('logist-dd')
        user.groups.add(Group.objects.get(name='logist'))
        self.client.force_login(user)

    def test_lines_form_keeps_contract_without_dd_fields(self):
        response = self.client.get(reverse('rates:lines_create'))
        self.assertContains(response, 'Номер договора с линией')
        self.assertNotContains(response, 'свободный период')
        self.assertNotContains(response, 'Стоимость в день сверх свободного периода')

    def test_lines_save_keeps_contract_and_comments(self):
        url = reverse('rates:lines_create')
        data = {'lines': 'Линия с dd', 'contract_number': 'D-77',
                'comments': 'условия по договору'}
        response = self.client.post(url, data)
        self.assertRedirects(response, reverse('rates:lines_list'))
        line = ShippingLines.objects.get(lines='Линия с dd')
        self.assertEqual(line.contract_number, 'D-77')
        self.assertEqual(line.comments, 'условия по договору')
        field_names = [f.name for f in ShippingLines._meta.fields]
        self.assertNotIn('dd_free_days_20', field_names)
        self.assertNotIn('dd_currency', field_names)


class StoragePullOnDetailTests(TestCase):
    """Карточки справочников подтягивают строки из раздела «Хранение и demurrage»."""

    @classmethod
    def setUpTestData(cls):
        cls.usd = Currencies.objects.create(currency='USD')
        cls.line = ShippingLines.objects.create(lines='Линия-подтяжки')
        cls.city = Cities.objects.create(name='Город-подтяжки')
        cls.station = RailStations.objects.create(city=cls.city, station='Станция-подтяжки')
        from .models import Ports as PortsModel
        cls.port = PortsModel.objects.create(country='Россия', sea_ports='Порт-подтяжки')
        cls.terminal = Terminals.objects.create(port=cls.port, terminal='Терминал-подтяжки')
        StorageDemurrage.objects.create(
            line=cls.line, direction='Экспорт', days_from=10, days_to=20,
            rate_per_day=Decimal('40.00'), currency=cls.usd, comments='Интервал линии')
        StorageDemurrage.objects.create(
            terminal=cls.terminal, days_from=0, days_to=10,
            rate_per_day=Decimal('15.00'), currency=cls.usd, comments='Интервал терминала')

    def setUp(self):
        user = User.objects.create_user('logist-pull')
        user.groups.add(Group.objects.get(name='logist'))
        self.client.force_login(user)

    def test_line_detail_pulls_demurrage_rows(self):
        response = self.client.get(reverse('rates:lines_detail', args=[self.line.pk]))
        self.assertContains(response, 'Demurrage/detention')
        self.assertContains(response, 'Интервал линии')
        self.assertContains(response, '<td>10</td>')
        self.assertContains(response, '<td>40.00</td>')
        self.assertNotContains(response, 'свободный период')

    def test_terminal_detail_pulls_storage_rows(self):
        response = self.client.get(reverse('rates:terminals_detail', args=[self.terminal.pk]))
        self.assertContains(response, 'Хранение')
        self.assertContains(response, 'Интервал терминала')

    def test_station_detail_shows_empty_hint(self):
        response = self.client.get(reverse('rates:railstations_detail', args=[self.station.pk]))
        self.assertContains(response, 'Из раздела')
        self.assertContains(response, 'Пока нет строк')


class DirectoryOrderingTests(TestCase):
    """Справочники в списках и выпадающих списках — по алфавиту."""

    @classmethod
    def setUpTestData(cls):
        cls.usd = Currencies.objects.create(currency='USD')
        ShippingLines.objects.create(lines='Бета')
        ShippingLines.objects.create(lines='Альфа')
        Ports.objects.create(country='Россия', sea_ports='Янтарь')
        Ports.objects.create(country='Россия', sea_ports='Азов')

    def setUp(self):
        user = User.objects.create_user('logist-order')
        user.groups.add(Group.objects.get(name='logist'))
        self.client.force_login(user)

    def test_lines_list_alphabetical(self):
        content = self.client.get(reverse('rates:lines_list')).content.decode()
        self.assertLess(content.index('Альфа'), content.index('Бета'))

    def test_freight_form_port_dropdown_alphabetical(self):
        content = self.client.get(reverse('rates:freightrate_create')).content.decode()
        self.assertLess(content.index('Азов'), content.index('Янтарь'))
