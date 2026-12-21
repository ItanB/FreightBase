"""Тесты доработок: таблица ставок, калькулятор (комбинации/спец/места/SOC), Pick-up."""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from .models import (
    Agents, AutoDelivery, Cities, ContainerOwner, ContainerRelease, ContainerSizesTypes,
    Currencies, DropOff, ExchangeRate, FreightRates, FreightTerm, LocalCosts,
    Operator, PickUp, Ports, RailStations, RailTariffExport, RailTariffImport,
    ShippingLines, Terminals, VesselSchedule,
)


class V3Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usd = Currencies.objects.create(currency='USD')
        cls.rub = Currencies.objects.create(currency='RUB')
        cls.line = ShippingLines.objects.create(lines='Линия')
        cls.agent = Agents.objects.create(line=cls.line, agents='Агент')
        cls.port = Ports.objects.create(country='Россия', sea_ports='POL')
        cls.pod = Ports.objects.create(country='Россия', sea_ports='POD')
        cls.terminal = Terminals.objects.create(port=cls.port, terminal='Терминал')
        cls.container = ContainerSizesTypes.objects.create(size='40', type='HC')
        cls.city = Cities.objects.create(name='Город')
        cls.terms = {code: FreightTerm.objects.create(code=code) for code in ('FI', 'FO')}
        cls.exchange = ExchangeRate.objects.create(
            from_currency=cls.usd, to_currency=cls.rub,
            effective_date=date(2025, 12, 1), rate=90)
        cls.freight = FreightRates.objects.create(
            shipping_line=cls.line, container_size=cls.container, container_type=cls.container,
            valid_from=date(2026, 3, 1), valid_to=date(2026, 6, 30), freight_rate=1000,
            currency=cls.usd, pol=cls.port, pod=cls.pod, city=cls.city,
            freight_terms_in_pol=cls.terms['FI'], freight_terms_in_pod=cls.terms['FO'])

    def setUp(self):
        admin = User.objects.create_superuser('v3admin', password='x')
        self.client.force_login(admin)

    def params(self, **extra):
        data = dict(pol=self.port.pk, city=self.city.pk, date='2026-03-01')
        data.update(extra)
        return data


class V3CalculatorTests(V3Base):
    def test_combo_validation_three_combinations(self):
        url = reverse('rates:route_calculator')
        # Только POL без города или POD — ошибка с перечнем комбинаций.
        response = self.client.get(url, dict(pol=self.port.pk, date='2026-03-01'))
        self.assertContains(response, 'Укажите одно из сочетаний')
        # Морская комбинация: POL + POD без города.
        response = self.client.get(url, dict(pol=self.port.pk, pod=self.pod.pk, date='2026-03-01'))
        self.assertEqual(response.status_code, 200)
        rows = response.context['rows']
        self.assertTrue(rows)
        self.assertEqual(rows[0]['mode'], 'sea')
        # Город назначения без POL — ошибка.
        response = self.client.get(url, dict(city=self.city.pk, pod=self.pod.pk, date='2026-03-01'))
        self.assertContains(response, 'только вместе с портом отправления')

    def test_export_combo_uses_rail_tariff_export(self):
        from .models import RailTariffImport  # noqa: F401  (импорт для ясности контекста)
        origin = Cities.objects.create(name='Складской город')
        operator = Operator.objects.create(name='ЖД-экспорт')
        station = RailStations.objects.create(city=origin, station='Станция')
        rail = RailTariffExport.objects.create(
            operator=operator, city=origin, station=station, port=self.port,
            container_size=self.container, container_type=self.container,
            rate=Decimal('5000.00'), rate_currency=self.rub,
            security_cost=Decimal('0.00'), security_currency=self.rub,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        url = reverse('rates:route_calculator')
        # Экспортная комбинация: город отправления + POD без POL.
        response = self.client.get(url, dict(origin_city=origin.pk, pod=self.pod.pk, date='2026-03-01'))
        rows = response.context['rows']
        self.assertTrue(rows)
        row = rows[0]
        self.assertEqual(row['mode'], 'export')
        self.assertIsNotNone(row['rail'])
        self.assertEqual(row['rail'].pk, rail.pk)
        self.assertTrue(row['rail_is_export'])
        self.assertFalse(any('Экспортный Ж/Д тариф не найден' in w for w in row['warnings']))
        # Без экспортного тарифа — явное предупреждение.
        rail.delete()
        rows = self.client.get(url, dict(origin_city=origin.pk, pod=self.pod.pk,
                                         date='2026-03-01')).context['rows']
        self.assertTrue(any('Экспортный Ж/Д тариф не найден' in w for w in rows[0]['warnings']))
        # Выгрузка Excel в экспортном режиме (city = None) не падает.
        response = self.client.post(url, dict(origin_city=origin.pk, pod=self.pod.pk,
                                              date='2026-03-01', action='export'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment', response['Content-Disposition'])

    def test_special_rates_toggle(self):
        self.freight.special_rate_note = 'Особая ставка по договору'
        self.freight.save()
        url = reverse('rates:route_calculator')
        # Со снятым флажком спецставка исключается.
        rows = self.client.get(url, self.params()).context['rows']
        self.assertEqual(rows, [])
        # С флажком — строка на месте и помечена заметно.
        response = self.client.get(url, self.params(include_special='1'))
        rows = response.context['rows']
        self.assertEqual(len(rows), 1)
        self.assertContains(response, 'СПЕЦ.СТАВКА')
        self.assertContains(response, 'Особая ставка по договору')

    def test_only_space_filter(self):
        sailing = VesselSchedule.objects.create(
            vessel='Восток', line=self.line, pol=self.port, pod=self.pod,
            cut_off=date(2026, 3, 3), etd=date(2026, 3, 5), eta=date(2026, 3, 20),
            space_available=0, containers_available=10)
        url = reverse('rates:route_calculator')
        # Без флажка строка остаётся.
        rows = self.client.get(url, self.params()).context['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(rows[0]['sailings']), 1)
        # Все суда без мест — маршрут убирается.
        rows = self.client.get(url, self.params(only_space='1')).context['rows']
        self.assertEqual(rows, [])
        # Строки вовсе без расписания остаются.
        sailing.delete()
        rows = self.client.get(url, self.params(only_space='1')).context['rows']
        self.assertEqual(len(rows), 1)

    def test_soc_container_cost_added_cheapest(self):
        self.freight.container_ownership = 'SOC'
        self.freight.save()
        owner = ContainerOwner.objects.create(name='Владелец')
        release_args = dict(
            owner=owner, issue_port=self.port, return_city=self.city,
            container_size=self.container, container_type=self.container,
            free_days=7, cnp_daily_cost=Decimal('0.00'))
        ContainerRelease.objects.create(issue_rate=Decimal('100.00'), currency=self.usd,
                                        **release_args)
        cheap = ContainerRelease.objects.create(issue_rate=Decimal('50.00'), currency=self.usd,
                                                **release_args)
        url = reverse('rates:route_calculator')
        rows = self.client.get(url, self.params()).context['rows']
        row = rows[0]
        self.assertIsNotNone(row['soc'])
        self.assertEqual(row['soc']['amount'], Decimal('50.00'))
        self.assertEqual(row['soc']['release'].pk, cheap.pk)
        # Сумма с контейнером: фрахт 1000 + SOC 50.
        self.assertEqual(row['total_usd'], Decimal('1050.00'))
        # Для SOC drop-off не ищется: «место сдачи» — это их drop-off.
        key = f'{self.freight.pk}_0'
        response = self.client.post(url, self.params(action='recalculate', **{f'drop_{key}': '1'}))
        row = response.context['rows'][0]
        self.assertFalse(any('Drop-off' in w for w in row['warnings']),
                         row['warnings'])
        # Без подходящих записей — предупреждение, итог без контейнера.
        ContainerRelease.objects.all().delete()
        rows = self.client.get(url, self.params()).context['rows']
        self.assertIsNone(rows[0]['soc'])
        self.assertTrue(any('Ставка контейнера SOC не найдена' in w for w in rows[0]['warnings']))
        self.assertEqual(rows[0]['total_usd'], Decimal('1000.00'))

    def test_pickup_applied_in_export(self):
        origin = Cities.objects.create(name='Склад город')
        pick = PickUp.objects.create(
            line=self.line, city=origin, container_size=self.container,
            container_type=self.container, container_ownership='',
            pick_up_cost=Decimal('300.00'), currency=self.rub,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        url = reverse('rates:route_calculator')
        params = dict(origin_city=origin.pk, pod=self.pod.pk, date='2026-03-01')
        rows = self.client.get(url, params).context['rows']
        row = rows[0]
        self.assertIsNotNone(row['pick'])
        self.assertEqual(row['pick'].pk, pick.pk)
        # 1000 USD × 90 + 300 RUB pick-up.
        self.assertEqual(row['total_rub'], Decimal('90300.00'))
        # Флажок «ставка уже включает pick up» — не прибавляем.
        self.freight.pick_up_included = True
        self.freight.save()
        rows = self.client.get(url, params).context['rows']
        self.assertIsNone(rows[0]['pick'])
        self.assertEqual(rows[0]['total_rub'], Decimal('90000.00'))
        # Явно указанный в ставке тариф важнее самого дешёвого динамического.
        self.freight.pick_up_included = False
        expensive = PickUp.objects.create(
            line=self.line, city=origin, container_size=self.container,
            container_type=self.container, container_ownership='',
            pick_up_cost=Decimal('500.00'), currency=self.rub,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 11, 30))
        self.freight.pick_up = expensive
        self.freight.save()
        rows = self.client.get(url, params).context['rows']
        self.assertEqual(rows[0]['pick'].pk, expensive.pk)
        self.assertEqual(rows[0]['total_rub'], Decimal('90500.00'))
        # Без записей pick-up — предупреждение.
        self.freight.pick_up = None
        self.freight.save()
        PickUp.objects.all().delete()
        rows = self.client.get(url, params).context['rows']
        self.assertTrue(any('Не найдена ставка pick-up' in w for w in rows[0]['warnings']))

    def test_auto_final_prefers_route_arrival_place(self):
        from .models import RailStations, RailTariffImport
        place = 'ул. Мясная, 1'
        station = RailStations.objects.create(city=self.city, station='Селятино')
        # Станция дешевле, но без Ж/Д груз прибывает в порт POD.
        station_rec = AutoDelivery.objects.create(
            loading_station=station, unloading_place=place,
            container_size=self.container, container_type=self.container, weight=10,
            delivery_cost=Decimal('100.00'), currency=self.rub)
        port_rec = AutoDelivery.objects.create(
            loading_port=self.pod, unloading_place=place,
            container_size=self.container, container_type=self.container, weight=10,
            delivery_cost=Decimal('400.00'), currency=self.usd)
        url = reverse('rates:route_calculator')
        rows = self.client.get(url, self.params(final_address=place)).context['rows']
        self.assertEqual(rows[0]['auto_final'].pk, port_rec.pk,
                         'без Ж/Д в строке должна выбираться ставка от порта POD')
        # Появился Ж/Д до станции — груз прибывает на станцию, выбирается её ставка.
        terminal = Terminals.objects.create(port=self.pod, terminal='Причал')
        self.freight.terminal = terminal
        self.freight.save()
        operator = Operator.objects.create(name='ЖД-оператор')
        RailTariffImport.objects.create(
            operator=operator, port=self.pod, terminal=terminal, city=self.city,
            station=station, container_size=self.container, container_type=self.container,
            weight_choice='up_to_24t', rate=Decimal('9000.00'), rate_currency=self.rub,
            security_cost=Decimal('0.00'), security_currency=self.rub,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        rows = self.client.get(url, self.params(final_address=place)).context['rows']
        self.assertIsNotNone(rows[0]['rail'])
        self.assertEqual(rows[0]['auto_final'].pk, station_rec.pk,
                         'с Ж/Д в строке должна выбираться ставка со станции')

    def test_manual_auto_overrides_picked_rate(self):
        place = 'ул. Мясная, 1'
        AutoDelivery.objects.create(
            loading_port=self.port, unloading_place=place,
            container_size=self.container, container_type=self.container, weight=10,
            delivery_cost=Decimal('400.00'), currency=self.usd)
        url = reverse('rates:route_calculator')
        key = f'{self.freight.pk}_0'
        # Подобранная ставка показывается в колонке «Ставка авто».
        response = self.client.get(url, self.params(final_address=place))
        self.assertContains(response, 'ввести вручную')
        self.assertEqual(response.context['rows'][0]['total_usd'], Decimal('1400.00'))
        # «Ввести вручную»: введённая сумма суммируется вместо подобранной.
        params = self.params(final_address=place, action='recalculate',
                             **{f'manual_{key}': '1', f'auto_{key}': '555',
                                f'auto_currency_{key}': 'USD'})
        response = self.client.post(url, params)
        row = response.context['rows'][0]
        self.assertTrue(row['opts']['manual'])
        self.assertEqual(row['total_usd'], Decimal('1555.00'))
        self.assertContains(response, 'вернуть подобранную')
        # Возврат к подобранной: снятый флаг — снова 400 из справочника.
        params.pop(f'manual_{key}')
        params['action'] = 'recalculate'
        row = self.client.post(url, params).context['rows'][0]
        self.assertFalse(row['opts'].get('manual'))
        self.assertEqual(row['total_usd'], Decimal('1400.00'))

    def test_final_address_and_origin_fields(self):
        url = reverse('rates:route_calculator')
        # Пустой справочник AutoDelivery — поле «Финальный адрес» скрыто.
        response = self.client.get(url, self.params())
        self.assertFalse(response.context['form'].has_final_addresses)
        self.assertNotContains(response, 'Финальный адрес')
        AutoDelivery.objects.create(
            loading_port=self.port, unloading_place='ул. Складская, 5',
            container_size=self.container, container_type=self.container, weight=10,
            delivery_cost=Decimal('400.00'), currency=self.usd)
        response = self.client.get(url, self.params())
        self.assertTrue(response.context['form'].has_final_addresses)
        self.assertContains(response, 'Финальный адрес')
        # Ставка из «Авто доставка» прибавляется к итогу по финальному адресу.
        response = self.client.get(url, self.params(
            final_address='ул. Складская, 5', origin_city=self.city.pk,
            origin_address='ул. Заводская, 1'))
        self.assertContains(response, 'ул. Складская, 5')
        self.assertContains(response, 'ул. Заводская, 1')
        row = response.context['rows'][0]
        self.assertIsNotNone(row['auto_final'])
        self.assertEqual(row['auto_final'].delivery_cost, Decimal('400.00'))
        self.assertEqual(row['total_usd'], Decimal('1400.00'))
        # Без указанной ставки — предупреждение.
        AutoDelivery.objects.update(delivery_cost=None, currency=None)
        rows = self.client.get(url, self.params(final_address='ул. Складская, 5')).context['rows']
        self.assertIsNone(rows[0]['auto_final'])
        self.assertTrue(any('Не найдена ставка авто для финального адреса' in w
                            for w in rows[0]['warnings']))
        # Колонки «Ставка»/«Валюта» в списке «Авто доставка».
        listing = self.client.get(reverse('rates:autodelivery_list'))
        self.assertContains(listing, '<th>Ставка</th>')
        self.assertContains(listing, '<th>Валюта</th>')
        response = self.client.post(url, self.params(
            action='recalculate', final_address='ул. Складская, 5',
            origin_city=self.city.pk, origin_address='ул. Заводская, 1'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="final_address" value="ул. Складская, 5"')


class V3RatesTests(V3Base):
    def rate(self, **overrides):
        data = dict(
            shipping_line=self.line, container_size=self.container, container_type=self.container,
            valid_from=date(2026, 3, 1), valid_to=date(2026, 6, 30), freight_rate=1000,
            currency=self.usd, pol=self.port, pod=self.pod, city=self.city, agent=self.agent,
            terminal=self.terminal,
            freight_terms_in_pol=self.terms['FI'], freight_terms_in_pod=self.terms['FO'])
        data.update(overrides)
        return FreightRates.objects.create(**data)

    def test_list_shows_dates_spec_and_forwarder(self):
        self.rate(special_rate_note='Ставка по спецдоговору, включает надбавку',
                  from_forwarder='от экспедитора «Логистик»')
        response = self.client.get(reverse('rates:freightrate_list'))
        self.assertContains(response, 'Действует с')
        self.assertContains(response, 'Действует по')
        self.assertContains(response, '01.03.2026')
        self.assertContains(response, '30.06.2026')
        self.assertContains(response, 'Спец.ставка')
        self.assertContains(response, 'Ставка по спецдоговору, включает надбавку')
        self.assertContains(response, 'от агента/экспедитора')
        self.assertContains(response, 'от экспедитора «Логистик»')

    def test_from_forwarder_exempt_from_unique(self):
        pick = PickUp.objects.create(
            line=self.line, city=self.city, container_size=self.container,
            container_type=self.container, container_ownership='',
            pick_up_cost=Decimal('300.00'), currency=self.rub,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        first = self.rate(from_forwarder='', pick_up=pick)
        # Та же комбинация с другим «от агента/экспедитора» — можно сохранить.
        second = self.rate(from_forwarder='от экспедитора «Логистик»', pick_up=pick)
        self.assertNotEqual(first.pk, second.pk)
        # Пустое значение дублирует уникальность — ошибка.
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.rate(from_forwarder='', pick_up=pick)

    def test_thc3_flag_controls_total_and_display(self):
        local = LocalCosts.objects.create(
            line=self.line, port=self.port, terminal=self.terminal, agent=self.agent,
            container_size=self.container, container_type=self.container,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
            conversion=0, thc=0, currency_thc=self.usd,
            thc_3d_cat=Decimal('250.00'), currency_thc_3d_cat=self.usd)
        rate = self.rate()
        # Флаг снят: THC3 нет в итоге, но показан в блоке с пометкой.
        calc = rate.calculation
        self.assertFalse(any(item['kind'] == 'thc_3d' for item in calc['items']))
        base_total = calc['total']
        detail = self.client.get(reverse('rates:freightrate_detail', args=[rate.pk]))
        self.assertContains(detail, 'В ставку входит')
        self.assertContains(detail, '250.00')
        self.assertContains(detail, 'в ставку не входит, оплачивается по прямому договору с портом')
        content = detail.content
        self.assertIn('fw-bold text-danger'.encode(), content)
        pos_total = content.find('<th>Итого</th>'.encode())
        if pos_total < 0:
            pos_total = content.find('<th>Частичный итог</th>'.encode())
        pos_note = content.find('в ставку не входит'.encode())
        self.assertGreater(pos_total, 0, 'строка итога не найдена')
        self.assertGreater(pos_note, pos_total, 'THC3 должен быть под «Итого»')
        # Флаг включён: строка попадает в итог, пометка «не входит» исчезает.
        rate.thc_3d_included = True
        rate.save()
        rate = FreightRates.objects.get(pk=rate.pk)  # calculation — cached_property
        calc = rate.calculation
        thc_items = [item for item in calc['items'] if item['kind'] == 'thc_3d']
        self.assertEqual(len(thc_items), 1)
        self.assertEqual(thc_items[0]['amount'], Decimal('250.00'))
        self.assertEqual(calc['total'], base_total + Decimal('250.00'))
        detail = self.client.get(reverse('rates:freightrate_detail', args=[rate.pk]))
        self.assertContains(detail, 'THC 3-й категории')
        self.assertNotContains(detail, 'в ставку не входит')

    def test_freight_form_pickup_dropdown_and_renamed_flag(self):
        pick = PickUp.objects.create(
            line=self.line, city=self.city, container_size=self.container,
            container_type=self.container, container_ownership='',
            pick_up_cost=Decimal('300.00'), currency=self.rub,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        create = reverse('rates:freightrate_create')
        response = self.client.get(create)
        self.assertContains(response, 'Ставка уже включает стоимость pick up')
        self.assertContains(response, 'Ставка уже включает стоимость drop-off')
        self.assertNotContains(response, 'стоимости доставки (drop-off)')
        data = dict(valid_from='2026-03-01', valid_to='2026-06-30',
                    shipping_line=self.line.pk, container_size=self.container.pk,
                    container_type=self.container.pk, container_ownership='',
                    freight_rate=1000, currency=self.usd.pk,
                    pol=self.port.pk, pod=self.pod.pk, city=self.city.pk,
                    freight_terms_in_pol=self.terms['FI'].pk,
                    freight_terms_in_pod=self.terms['FO'].pk,
                    pick_up=pick.pk, pick_up_included='on',
                    special_rate_note='', comments='', from_forwarder='', agent='', terminal='')
        self.assertRedirects(self.client.post(create, data), reverse('rates:freightrate_list'))
        obj = FreightRates.objects.order_by('-pk').first()
        self.assertEqual(obj.pick_up_id, pick.pk)
        self.assertTrue(obj.pick_up_included)
        # Тариф чужой линии — ошибка формы.
        other_line = ShippingLines.objects.create(lines='Чужая линия')
        foreign = PickUp.objects.create(
            line=other_line, city=self.city, container_size=self.container,
            container_type=self.container, container_ownership='',
            pick_up_cost=Decimal('100.00'), currency=self.rub,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        again = self.client.post(create, dict(data, pick_up=foreign.pk))
        self.assertEqual(again.status_code, 200)
        self.assertTrue(again.context['form'].errors)
        self.assertIn('не относится к выбранной линии', str(again.context['form'].errors))

    def test_drop_included_row_in_calculation_block(self):
        rate = self.rate(drop_off_included=True)
        detail = self.client.get(reverse('rates:freightrate_detail', args=[rate.pk]))
        self.assertContains(detail, 'Drop-off — уже включён в ставку')
        self.assertContains(detail, 'Ставка уже включает стоимость drop-off')
        self.assertNotContains(detail, 'стоимости доставки (drop-off)')

    def test_wide_containers_on_key_pages(self):
        for name in ('freightrate_list', 'route_calculator',
                     'railimport_list', 'railexport_list', 'schedule_list'):
            with self.subTest(page=name):
                response = self.client.get(reverse(f'rates:{name}'))
                self.assertContains(response, 'container-fluid')

    def test_pickup_crud_and_permissions(self):
        listing = reverse('rates:pickup_list')
        create = reverse('rates:pickup_create')
        data = dict(line=self.line.pk, city=self.city.pk, container_size=self.container.pk,
                    container_type=self.container.pk, container_ownership='',
                    pick_up_cost=1500, currency=self.rub.pk,
                    valid_from='2026-03-01', valid_to='2026-06-30')
        self.assertRedirects(self.client.post(create, data), listing)
        self.assertContains(self.client.get(listing), '1500')
        obj = PickUp.objects.get()
        detail = self.client.get(reverse('rates:pickup_detail', args=[obj.pk]))
        self.assertContains(detail, 'Стоимость забора (pick-up)')
        self.assertContains(detail, '1500.00')
        update = reverse('rates:pickup_update', args=[obj.pk])
        self.assertRedirects(self.client.post(update, dict(data, pick_up_cost=1700)), listing)
        self.assertContains(self.client.get(listing), '1700')
        # Commerce — только просмотр.
        reader = User.objects.create_user('reader')
        reader.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(reader)
        self.assertEqual(self.client.get(listing).status_code, 200)
        self.assertNotContains(self.client.get(listing), '/create/')
        self.assertEqual(self.client.post(create, data).status_code, 403)
        self.assertEqual(self.client.post(update, data).status_code, 403)
        delete = reverse('rates:pickup_delete', args=[obj.pk])
        self.assertEqual(self.client.post(delete).status_code, 403)
        # Удаление логистом.
        self.client.force_login(User.objects.get(username='v3admin'))
        self.assertRedirects(self.client.post(delete), listing)
        self.assertFalse(PickUp.objects.exists())


class BulkOperationsTests(V3RatesTests):
    """Групповые операции: удаление и массовое изменение отмеченных ставок."""

    def _rates(self):
        return (self.rate(), self.rate(valid_to=date(2027, 6, 30)),
                self.rate(valid_to=date(2028, 6, 30)))

    def test_bulk_delete_selected(self):
        r1, r2, r3 = self._rates()
        response = self.client.post(reverse('rates:freightrate_bulk'), {
            'action': 'delete', 'selected': [str(r2.pk), str(r3.pk)],
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(FreightRates.objects.filter(pk=r1.pk).exists())
        self.assertFalse(FreightRates.objects.filter(pk__in=[r2.pk, r3.pk]).exists())

    def test_bulk_update_text_field(self):
        r1, r2, r3 = self._rates()
        response = self.client.post(reverse('rates:freightrate_bulk'), {
            'action': 'update', 'field': 'from_forwarder',
            'value_text': 'от экспедитора X',
            'selected': [str(r1.pk), str(r2.pk)],
        })
        self.assertEqual(response.status_code, 302)
        r1.refresh_from_db(); r2.refresh_from_db(); r3.refresh_from_db()
        self.assertEqual(r1.from_forwarder, 'от экспедитора X')
        self.assertEqual(r2.from_forwarder, 'от экспедитора X')
        self.assertEqual(r3.from_forwarder, '')

    def test_bulk_update_date_validates_input(self):
        r1 = self.rate()
        # Неверный формат даты → ставка не меняется.
        self.client.post(reverse('rates:freightrate_bulk'), {
            'action': 'update', 'field': 'valid_to', 'value_date': '31.12.2026',
            'selected': [str(r1.pk)],
        })
        r1.refresh_from_db()
        self.assertEqual(r1.valid_to, date(2026, 6, 30))
        # Корректная дата применяется.
        self.client.post(reverse('rates:freightrate_bulk'), {
            'action': 'update', 'field': 'valid_to', 'value_date': '2027-12-31',
            'selected': [str(r1.pk)],
        })
        r1.refresh_from_db()
        self.assertEqual(r1.valid_to, date(2027, 12, 31))

    def test_bulk_update_flag_and_city(self):
        r1 = self.rate()
        self.client.post(reverse('rates:freightrate_bulk'), {
            'action': 'update', 'field': 'thc_3d_included', 'value_flag': '1',
            'selected': [str(r1.pk)],
        })
        r1.refresh_from_db()
        self.assertTrue(r1.thc_3d_included)
        self.client.post(reverse('rates:freightrate_bulk'), {
            'action': 'update', 'field': 'city', 'value_city': '',
            'selected': [str(r1.pk)],
        })
        r1.refresh_from_db()
        self.assertIsNone(r1.city_id)

    def test_bulk_requires_selection(self):
        response = self.client.post(reverse('rates:freightrate_bulk'),
                                    {'action': 'delete'}, follow=True)
        self.assertContains(response, 'Отметьте хотя бы одну')

    def test_commerce_cannot_use_bulk(self):
        r1 = self.rate()
        commerce = User.objects.create_user('commerce2', password='x')
        commerce.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(commerce)
        response = self.client.post(reverse('rates:freightrate_bulk'), {
            'action': 'delete', 'selected': [str(r1.pk)],
        })
        self.assertEqual(response.status_code, 403)
        self.assertTrue(FreightRates.objects.filter(pk=r1.pk).exists())


class CopyRateTests(V3RatesTests):
    """Копирование существующей ставки в новую."""

    def test_create_form_prefilled_from_copy(self):
        r = self.rate()
        response = self.client.get(reverse('rates:freightrate_create') + f'?copy_from={r.pk}')
        self.assertEqual(response.status_code, 200)
        initial = response.context['form'].initial
        self.assertEqual(initial.get('freight_rate'), r.freight_rate)
        self.assertEqual(initial.get('from_forwarder'), r.from_forwarder)
        self.assertEqual(initial.get('valid_from'), r.valid_from)
        self.assertNotIn('pk', initial)
        self.assertNotIn('id', initial)

    def test_save_copy_creates_new_rate(self):
        r = self.rate()
        response = self.client.post(reverse('rates:freightrate_create'), {
            'valid_from': '2026-03-01', 'valid_to': '2027-06-30',
            'shipping_line': self.line.pk, 'pol': self.port.pk, 'pod': self.pod.pk,
            'container_size': self.container.pk, 'container_type': self.container.pk,
            'freight_rate': '1200', 'currency': self.usd.pk,
            'freight_terms_in_pol': self.terms['FI'].pk,
            'freight_terms_in_pod': self.terms['FO'].pk,
        })
        self.assertEqual(response.status_code, 302)
        # V3Base уже содержит одну ставку — копия становится третьей.
        self.assertEqual(FreightRates.objects.count(), 3)
        copy = FreightRates.objects.get(freight_rate=1200)
        self.assertEqual(copy.shipping_line_id, r.shipping_line_id)

    def test_copy_links_on_list_and_detail(self):
        r = self.rate()
        for url in (reverse('rates:freightrate_list'),
                    reverse('rates:freightrate_detail', args=[r.pk])):
            response = self.client.get(url)
            self.assertContains(response, f'copy_from={r.pk}')


class ExcelSyncTests(V3RatesTests):
    """Все Excel-шаблоны содержат новые поля."""

    def _headers(self, url):
        from io import BytesIO
        from openpyxl import load_workbook
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return [cell.value for cell in load_workbook(BytesIO(response.content)).active[1]]

    def test_freight_template_has_new_columns(self):
        headers = self._headers(reverse('rates:freight_excel_template'))
        for label in ('От агента/экспедитора', 'Pick-up',
                      'Ставка уже включает pick up', 'Включить THC 3-й категории'):
            self.assertIn(label, headers)

    def test_autodelivery_template_has_rate_columns(self):
        headers = self._headers(reverse('rates:autodelivery_excel_template'))
        self.assertIn('Ставка', headers)
        self.assertIn('Валюта', headers)

    def _freight_upload(self, **overrides):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import Workbook
        from .excel_import import COLUMNS
        row = {
            'valid_from': '2026-03-01', 'valid_to': '2026-11-30',
            'shipping_line': 'Линия', 'agent': '', 'terminal': '',
            'pol': 'POL', 'pod': 'POD',
            'container_size_text': '40', 'container_type_text': 'HC',
            'freight_rate': '1000', 'currency': 'USD',
            'freight_terms_in_pol': 'FI', 'freight_terms_in_pod': 'FO',
            'special_rate_note': '', 'container_ownership': 'COC',
            'comments': 'Импорт v34', 'drop_off_included': '', 'city': '',
            'from_forwarder': '', 'pick_up': '',
            'pick_up_included': '', 'thc_3d_included': '',
        }
        row.update(overrides)
        book = Workbook()
        book.active.append([label for _, label, _ in COLUMNS])
        book.active.append([row.get(key) for key, _, _ in COLUMNS])
        stream = BytesIO()
        book.save(stream)
        return SimpleUploadedFile('freight.xlsx', stream.getvalue())

    def test_freight_import_with_agent_pickup_and_flags(self):
        pick = PickUp.objects.create(
            line=self.line, city=self.city, container_size=self.container,
            container_type=self.container, container_ownership='COC',
            pick_up_cost=Decimal('300.00'), currency=self.rub,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        upload = self._freight_upload(
            from_forwarder='от экспедитора X', pick_up='Город',
            pick_up_included='да', thc_3d_included='да')
        response = self.client.post(reverse('rates:freight_excel_import'),
                                    {'excel_file': upload})
        self.assertEqual(response.context['result']['created'], 1)
        obj = FreightRates.objects.get(comments='Импорт v34')
        self.assertEqual(obj.from_forwarder, 'от экспедитора X')
        self.assertEqual(obj.pick_up_id, pick.pk)
        self.assertTrue(obj.pick_up_included)
        self.assertTrue(obj.thc_3d_included)

    def test_freight_import_pickup_without_tariff_is_error(self):
        upload = self._freight_upload(pick_up='Город')
        response = self.client.post(reverse('rates:freight_excel_import'),
                                    {'excel_file': upload})
        result = response.context['result']
        self.assertEqual(result['created'], 0)
        self.assertTrue(result['errors'])
        self.assertIn('Pick-up', result['errors'][0][1])

    def test_freight_export_carries_new_values(self):
        from io import BytesIO
        from openpyxl import load_workbook
        r = self.rate(from_forwarder='от экспедитора X', thc_3d_included=True)
        response = self.client.get(reverse('rates:freight_excel_export'))
        sheet = load_workbook(BytesIO(response.content)).active
        rows = list(sheet.values)
        headers = list(rows[0])
        # В выгрузке нет ID — ищем строку по уникальному значению нового поля.
        target = None
        for row in rows[1:]:
            values = dict(zip(headers, row))
            if values.get('От агента/экспедитора') == 'от экспедитора X':
                target = values
        self.assertIsNotNone(target)
        self.assertEqual(target['Включить THC 3-й категории'], 'Да')

    def test_autodelivery_import_with_rate_and_currency(self):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import load_workbook
        from .tariff_excel import SPECS
        spec = SPECS['autodelivery']
        template = self.client.get(reverse('rates:autodelivery_excel_template'))
        book = load_workbook(BytesIO(template.content))
        values = {
            'loading_city': 'Город', 'container_size': '40', 'container_type': 'HC',
            'weight': 18000, 'unloading_place': 'ул. Ленина, 1',
            'comments': 'тест ставки', 'delivery_cost': '50000,00', 'currency': 'USD',
        }
        book.active.append([values.get(key, '') for key in spec.fields])
        stream = BytesIO()
        book.save(stream)
        response = self.client.post(reverse('rates:autodelivery_excel_import'), {
            'excel_file': SimpleUploadedFile('auto.xlsx', stream.getvalue()),
        })
        self.assertEqual(response.context['result']['created'], 1)
        obj = AutoDelivery.objects.get()
        self.assertEqual(obj.delivery_cost, Decimal('50000.00'))
        self.assertEqual(obj.currency, self.usd)


class RenameLabelTests(V3RatesTests):
    """Переименование поля city фрахтовой ставки."""

    def test_new_label_on_form_and_detail(self):
        response = self.client.get(reverse('rates:freightrate_create'))
        self.assertContains(response, 'Город drop off')
        self.assertNotContains(response, 'Город доставки (drop-off)')
        r = self.rate()
        response = self.client.get(reverse('rates:freightrate_detail', args=[r.pk]))
        self.assertContains(response, 'Город drop off')
        self.assertNotContains(response, 'Город доставки (drop-off)')


class BulkKindsTests(V3Base):
    """Групповые операции в остальных тарифных таблицах (v3.5)."""

    def _dropoff(self, **overrides):
        data = dict(
            line=self.line, city=self.city, container_size=self.container,
            container_type=self.container, drop_off_cost=Decimal('150.00'),
            currency=self.usd, valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        data.update(overrides)
        return DropOff.objects.create(**data)

    def test_dropoff_bulk_date_and_amount(self):
        r1 = self._dropoff()
        r2 = self._dropoff(valid_to=date(2027, 12, 31))
        url = reverse('rates:tariff_bulk', args=['dropoff'])
        # Ошибка формата даты — значения не меняются.
        self.client.post(url, {
            'action': 'update', 'field': 'valid_from', 'value_date': '31.12.2026',
            'selected': [str(r1.pk)],
        })
        r1.refresh_from_db()
        self.assertEqual(r1.valid_from, date(2026, 1, 1))
        # Изменение даты одной записи (уникальность пары дат сохраняется).
        self.client.post(url, {
            'action': 'update', 'field': 'valid_to', 'value_date': '2027-06-30',
            'selected': [str(r1.pk)],
        })
        r1.refresh_from_db()
        self.assertEqual(r1.valid_to, date(2027, 6, 30))
        # Массовое изменение суммы сразу у двух записей, формат «1 250,50».
        self.client.post(url, {
            'action': 'update', 'field': 'drop_off_cost', 'value_amount': '1 250,50',
            'selected': [str(r1.pk), str(r2.pk)],
        })
        r1.refresh_from_db(); r2.refresh_from_db()
        self.assertEqual(r1.drop_off_cost, Decimal('1250.50'))
        self.assertEqual(r2.drop_off_cost, Decimal('1250.50'))

    def test_schedule_bulk_comments_and_delete(self):
        def sailing(vessel):
            return VesselSchedule.objects.create(
                line=self.line, vessel=vessel, space_available=10, containers_available=5,
                pol=self.port, pod=self.pod, cut_off=date(2026, 3, 1),
                etd=date(2026, 3, 5), eta=date(2026, 3, 20))
        s1, s2 = sailing('А'), sailing('Б')
        url = reverse('rates:tariff_bulk', args=['schedule'])
        self.client.post(url, {
            'action': 'update', 'field': 'comments', 'value_text': 'общий комментарий',
            'selected': [str(s1.pk), str(s2.pk)],
        })
        s1.refresh_from_db(); s2.refresh_from_db()
        self.assertEqual(s1.comments, 'общий комментарий')
        self.assertEqual(s2.comments, 'общий комментарий')
        self.client.post(url, {'action': 'delete', 'selected': [str(s2.pk)]})
        self.assertTrue(VesselSchedule.objects.filter(pk=s1.pk).exists())
        self.assertFalse(VesselSchedule.objects.filter(pk=s2.pk).exists())

    def test_railimport_bulk_rate_and_currency(self):
        from .models import Operator, RailStations
        operator = Operator.objects.create(name='ЖД-тест')
        station = RailStations.objects.create(city=self.city, station='Станция')
        r = RailTariffImport.objects.create(
            operator=operator, port=self.pod, city=self.city, station=station,
            container_size=self.container, container_type=self.container,
            weight_choice='до 24 т', rate=Decimal('35000.00'), rate_currency=self.rub,
            security_cost=Decimal('0.00'), security_currency=self.rub,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        # Панель групповых операций есть на странице списка.
        listing = self.client.get(reverse('rates:railimport_list'))
        self.assertContains(listing, 'id="bulk-form"')
        self.assertContains(listing, 'Дата начала действия')
        url = reverse('rates:tariff_bulk', args=['railimport'])
        self.client.post(url, {
            'action': 'update', 'field': 'rate', 'value_amount': '36500',
            'selected': [str(r.pk)],
        })
        r.refresh_from_db()
        self.assertEqual(r.rate, Decimal('36500.00'))
        self.client.post(url, {
            'action': 'update', 'field': 'rate_currency', 'value_currency': str(self.usd.pk),
            'selected': [str(r.pk)],
        })
        r.refresh_from_db()
        self.assertEqual(r.rate_currency_id, self.usd.pk)

    def test_bulk_rejects_unknown_kind_and_field(self):
        response = self.client.post(reverse('rates:tariff_bulk', args=['nope']),
                                    {'action': 'delete', 'selected': ['1']})
        self.assertEqual(response.status_code, 404)
        drop = DropOff.objects.create(
            line=self.line, city=self.city, container_size=self.container,
            container_type=self.container, drop_off_cost=Decimal('10.00'),
            currency=self.usd, valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        response = self.client.post(reverse('rates:tariff_bulk', args=['dropoff']), {
            'action': 'update', 'field': 'bogus_field', 'value_amount': '999',
            'selected': [str(drop.pk)],
        }, follow=True)
        self.assertContains(response, 'Выберите поле для изменения.')
        drop.refresh_from_db()
        self.assertEqual(drop.drop_off_cost, Decimal('10.00'))

    def test_commerce_cannot_bulk_other_kinds(self):
        drop = DropOff.objects.create(
            line=self.line, city=self.city, container_size=self.container,
            container_type=self.container, drop_off_cost=Decimal('10.00'),
            currency=self.usd, valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        commerce = User.objects.create_user('commerce3', password='x')
        commerce.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(commerce)
        response = self.client.post(reverse('rates:tariff_bulk', args=['dropoff']),
                                    {'action': 'delete', 'selected': [str(drop.pk)]})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(DropOff.objects.filter(pk=drop.pk).exists())


class TariffDatesTests(V3Base):
    """Даты действия в «Авто доставка» и «Контейнеры» + учёт в расчётах (v3.5)."""

    def test_forms_show_date_fields_and_defaults(self):
        auto = AutoDelivery.objects.create(
            loading_city=self.city, container_size=self.container,
            container_type=self.container, weight=10, unloading_place='ул. Складская, 5')
        self.assertEqual(auto.valid_from, date(2026, 1, 1))
        self.assertEqual(auto.valid_to, date(2099, 12, 31))
        owner = ContainerOwner.objects.create(name='Владелец')
        release = ContainerRelease.objects.create(
            owner=owner, issue_port=self.port, return_city=self.city,
            container_size=self.container, container_type=self.container,
            free_days=7, issue_rate=Decimal('100.00'), currency=self.usd,
            cnp_daily_cost=Decimal('0.00'))
        self.assertEqual(release.valid_from, date(2026, 1, 1))
        self.assertEqual(release.valid_to, date(2099, 12, 31))
        for name in ('autodelivery_create', 'containerrelease_create'):
            response = self.client.get(reverse(f'rates:{name}'))
            self.assertContains(response, 'Дата начала действия')
            self.assertContains(response, 'Дата окончания действия')

    def test_expired_auto_not_used_for_final_address(self):
        url = reverse('rates:route_calculator')
        place = 'ул. Складская, 5'
        AutoDelivery.objects.create(
            loading_port=self.port, unloading_place=place,
            container_size=self.container, container_type=self.container, weight=10,
            delivery_cost=Decimal('400.00'), currency=self.usd,
            valid_from=date(2026, 1, 1), valid_to=date(2099, 12, 31))
        # Просроченная (дешевле) — не должна использоваться на дату расчёта 01.03.2026.
        AutoDelivery.objects.create(
            loading_port=self.port, unloading_place=place,
            container_size=self.container, container_type=self.container, weight=10,
            delivery_cost=Decimal('100.00'), currency=self.usd,
            valid_from=date(2025, 1, 1), valid_to=date(2026, 2, 28))
        # Адрес только из просроченных записей — не предлагается в форме.
        AutoDelivery.objects.create(
            loading_port=self.port, unloading_place='ул. Архивная, 1',
            container_size=self.container, container_type=self.container, weight=10,
            delivery_cost=Decimal('50.00'), currency=self.usd,
            valid_from=date(2025, 1, 1), valid_to=date(2026, 2, 28))
        response = self.client.get(url, self.params(final_address=place))
        form = response.context['form']
        choices = [c for c in form.fields['final_address'].choices]
        self.assertIn(place, [c[0] for c in choices])
        self.assertNotIn('ул. Архивная, 1', [c[0] for c in choices])
        row = response.context['rows'][0]
        self.assertIsNotNone(row['auto_final'])
        self.assertEqual(row['auto_final'].delivery_cost, Decimal('400.00'))

    def test_expired_release_not_used_for_soc(self):
        self.freight.container_ownership = 'SOC'
        self.freight.save()
        owner = ContainerOwner.objects.create(name='Владелец')
        release_args = dict(
            owner=owner, issue_port=self.port, return_city=self.city,
            container_size=self.container, container_type=self.container,
            free_days=7, cnp_daily_cost=Decimal('0.00'))
        ContainerRelease.objects.create(
            issue_rate=Decimal('100.00'), currency=self.usd,
            valid_from=date(2026, 1, 1), valid_to=date(2099, 12, 31), **release_args)
        # Просроченная дешевле — не участвует.
        ContainerRelease.objects.create(
            issue_rate=Decimal('40.00'), currency=self.usd,
            valid_from=date(2025, 1, 1), valid_to=date(2026, 2, 28), **release_args)
        url = reverse('rates:route_calculator')
        rows = self.client.get(url, self.params()).context['rows']
        self.assertEqual(rows[0]['soc']['amount'], Decimal('100.00'))
        # Убираем действующую — просроченная не подхватывается.
        ContainerRelease.objects.filter(valid_to=date(2099, 12, 31)).delete()
        rows = self.client.get(url, self.params()).context['rows']
        self.assertIsNone(rows[0]['soc'])
        self.assertTrue(any('Ставка контейнера SOC не найдена' in w
                            for w in rows[0]['warnings']))


class TariffDatesExcelTests(V3RatesTests):
    """Excel-шаблоны «Авто» и «Контейнеры» содержат даты действия (v3.5)."""

    def _headers(self, url):
        from io import BytesIO
        from openpyxl import load_workbook
        response = self.client.get(url)
        return [cell.value for cell in load_workbook(BytesIO(response.content)).active[1]]

    def test_templates_include_date_columns(self):
        for kind in ('autodelivery', 'containerrelease'):
            headers = self._headers(reverse(f'rates:{kind}_excel_template'))
            with self.subTest(kind=kind):
                self.assertIn('Дата начала действия', headers)
                self.assertIn('Дата окончания действия', headers)

    def test_autodelivery_import_without_dates_uses_defaults(self):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import load_workbook
        from .tariff_excel import SPECS
        spec = SPECS['autodelivery']
        template = self.client.get(reverse('rates:autodelivery_excel_template'))
        book = load_workbook(BytesIO(template.content))
        values = {
            'loading_city': 'Город', 'container_size': '40', 'container_type': 'HC',
            'weight': 18000, 'unloading_place': 'ул. Ленина, 1',
            'comments': 'без дат', 'delivery_cost': '50000,00', 'currency': 'USD',
            # даты намеренно не заполняем
        }
        book.active.append([values.get(key, '') for key in spec.fields])
        stream = BytesIO()
        book.save(stream)
        response = self.client.post(reverse('rates:autodelivery_excel_import'), {
            'excel_file': SimpleUploadedFile('auto.xlsx', stream.getvalue()),
        })
        self.assertEqual(response.context['result']['created'], 1)
        obj = AutoDelivery.objects.get()
        self.assertEqual(obj.valid_from, date(2026, 1, 1))
        self.assertEqual(obj.valid_to, date(2099, 12, 31))
        # Повторный импорт — дубль, а не ошибка.
        stream.seek(0)
        response = self.client.post(reverse('rates:autodelivery_excel_import'), {
            'excel_file': SimpleUploadedFile('auto.xlsx', stream.getvalue()),
        })
        self.assertEqual(response.context['result']['created'], 0)
        self.assertEqual(response.context['result']['duplicates'], [2])


class CopyToAllTariffsTests(V3Base):
    """Создание копией во всех тарифниках (v3.6)."""

    def test_dropoff_copy_prefill_and_save(self):
        d = DropOff.objects.create(
            line=self.line, city=self.city, container_size=self.container,
            container_type=self.container, drop_off_cost=Decimal('150.00'),
            currency=self.usd, valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        response = self.client.get(reverse('rates:dropoff_create') + f'?copy_from={d.pk}')
        self.assertEqual(response.status_code, 200)
        initial = response.context['form'].initial
        self.assertEqual(initial.get('drop_off_cost'), d.drop_off_cost)
        self.assertEqual(initial.get('valid_from'), d.valid_from)
        self.assertEqual(initial.get('line'), self.line)
        self.assertNotIn('pk', initial)
        # Сохранение копии с новым периодом.
        response = self.client.post(reverse('rates:dropoff_create'), {
            'line': self.line.pk, 'city': self.city.pk,
            'container_size': self.container.pk, 'container_type': self.container.pk,
            'drop_off_cost': '150', 'currency': self.usd.pk,
            'valid_from': '2026-01-01', 'valid_to': '2027-06-30',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(DropOff.objects.count(), 2)

    def test_autodelivery_copy_links_on_list_and_detail(self):
        a = AutoDelivery.objects.create(
            loading_city=self.city, container_size=self.container,
            container_type=self.container, weight=10, unloading_place='ул. Складская, 5')
        marker = f'copy_from={a.pk}'
        urls = [reverse('rates:autodelivery_list'),
                reverse('rates:autodelivery_detail', args=[a.pk])]
        for url in urls:
            response = self.client.get(url)
            with self.subTest(url=url):
                self.assertContains(response, marker)

    def test_railimport_copy_initial(self):
        from .models import Operator, RailStations
        operator = Operator.objects.create(name='ЖД-копия')
        station = RailStations.objects.create(city=self.city, station='Станция-к')
        r = RailTariffImport.objects.create(
            operator=operator, port=self.pod, city=self.city, station=station,
            container_size=self.container, container_type=self.container,
            weight_choice='до 24 т', rate=Decimal('35000.00'), rate_currency=self.rub,
            security_cost=Decimal('0.00'), security_currency=self.rub,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        response = self.client.get(reverse('rates:railimport_create') + f'?copy_from={r.pk}')
        initial = response.context['form'].initial
        self.assertEqual(initial.get('rate'), r.rate)
        self.assertEqual(initial.get('operator'), r.operator)
        # Иконка копии на странице списка ЖД.
        listing = self.client.get(reverse('rates:railimport_list'))
        self.assertContains(listing, f'copy_from={r.pk}')


class DirectoryDetailTests(V3Base):
    """Поля и карточки линий, терминалов и станций (v3.6)."""

    def test_line_fields_form_detail_and_links(self):
        response = self.client.get(reverse('rates:lines_create'))
        self.assertContains(response, 'Номер договора с линией')
        self.assertContains(response, 'Demurrage/detention свободный период, сут')
        self.assertContains(response, 'Стоимость в день сверх свободного периода')
        response = self.client.post(reverse('rates:lines_create'), {
            'lines': 'Линия-Д', 'contract_number': 'D-42/26',
            'dd_free_days_20': '7', 'dd_free_days_40': '10',
            'dd_daily_cost_20': '150.50', 'dd_daily_cost_40': '175.00',
            'dd_currency': self.usd.pk, 'comments': 'условия по договору',
        })
        self.assertEqual(response.status_code, 302)
        line = ShippingLines.objects.get(lines='Линия-Д')
        self.assertEqual(line.contract_number, 'D-42/26')
        self.assertEqual(line.dd_free_days_20, 7)
        self.assertEqual(line.dd_free_days_40, 10)
        self.assertEqual(line.dd_daily_cost_20, Decimal('150.50'))
        self.assertEqual(line.dd_daily_cost_40, Decimal('175.00'))
        self.assertEqual(line.dd_currency, self.usd)
        self.assertEqual(line.comments, 'условия по договору')
        # Карточка с информацией.
        detail = self.client.get(reverse('rates:lines_detail', args=[line.pk]))
        self.assertContains(detail, 'D-42/26')
        self.assertContains(detail, 'Номер договора с линией')
        self.assertContains(detail, 'условия по договору')
        # Кликабельность: в справочнике и в списке ставок.
        listing = self.client.get(reverse('rates:lines_list'))
        self.assertContains(listing, reverse('rates:lines_detail', args=[line.pk]))
        freight = self.client.get(reverse('rates:freightrate_list'))
        self.assertContains(freight, reverse('rates:lines_detail', args=[self.line.pk]))

    def test_terminal_fields_form_detail_and_links(self):
        labels = ('Хранение свободный период импорт, сут',
                  'Стоимость свыше свободного периода в сут импорт',
                  'Хранение свободный период экспорт, сут',
                  'Стоимость свыше свободного периода в сут экспорт')
        response = self.client.get(reverse('rates:terminals_create'))
        for label in labels:
            self.assertContains(response, label)
        response = self.client.post(reverse('rates:terminals_create'), {
            'port': self.port.pk, 'terminal': 'Т-Новый',
            'storage_free_days_import_20': '3', 'storage_free_days_import_40': '5',
            'storage_daily_cost_import_20': '10.50', 'storage_daily_cost_import_40': '12.50',
            'storage_free_days_export_20': '7', 'storage_free_days_export_40': '10',
            'storage_daily_cost_export_20': '12.00', 'storage_daily_cost_export_40': '15.00',
            'storage_currency': self.usd.pk, 'comments': 'сезонные ставки',
        })
        self.assertEqual(response.status_code, 302)
        terminal = Terminals.objects.get(terminal='Т-Новый')
        self.assertEqual(terminal.storage_free_days_import_20, 3)
        self.assertEqual(terminal.storage_free_days_import_40, 5)
        self.assertEqual(terminal.storage_daily_cost_export_40, Decimal('15.00'))
        self.assertEqual(terminal.storage_currency, self.usd)
        self.assertEqual(terminal.comments, 'сезонные ставки')
        detail = self.client.get(reverse('rates:terminals_detail', args=[terminal.pk]))
        self.assertContains(detail, 'Т-Новый')
        self.assertContains(detail, 'Хранение свободный период импорт, сут')
        self.assertContains(detail, 'Валюта хранения')
        listing = self.client.get(reverse('rates:terminals_list'))
        self.assertContains(listing, reverse('rates:terminals_detail', args=[terminal.pk]))
        # Терминал кликабелен и в локальных сборах (нужна хотя бы одна запись).
        LocalCosts.objects.create(
            port=self.port, terminal=self.terminal, line=self.line, agent=self.agent,
            container_size=self.container, container_type=self.container,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
            conversion=Decimal('1.00'), thc=Decimal('10.00'), currency_thc=self.usd,
            thc_3d_cat=Decimal('0.00'), currency_thc_3d_cat=self.usd)
        local = self.client.get(reverse('rates:localcosts_list'))
        self.assertContains(local, reverse('rates:terminals_detail', args=[self.terminal.pk]))

    def test_station_fields_form_detail_and_links(self):
        response = self.client.get(reverse('rates:railstations_create'))
        self.assertContains(response, 'Хранение свободный период импорт, сут')
        self.assertContains(response, 'Стоимость свыше свободного периода в сут экспорт')
        response = self.client.post(reverse('rates:railstations_create'), {
            'city': self.city.pk, 'station': 'Ст-Новая',
            'storage_free_days_import_20': '2', 'storage_free_days_import_40': '4',
            'storage_daily_cost_import_20': '8.50', 'storage_daily_cost_import_40': '9.50',
            'storage_free_days_export_20': '4', 'storage_free_days_export_40': '6',
            'storage_daily_cost_export_20': '9.00', 'storage_daily_cost_export_40': '11.00',
            'storage_currency': self.usd.pk, 'comments': 'станционные условия',
            'raskreditaciya': '250.00', 'raskreditaciya_currency': self.usd.pk,
        })
        self.assertEqual(response.status_code, 302)
        station = RailStations.objects.get(station='Ст-Новая')
        self.assertEqual(station.storage_free_days_import_20, 2)
        self.assertEqual(station.storage_daily_cost_import_40, Decimal('9.50'))
        self.assertEqual(station.storage_currency, self.usd)
        self.assertEqual(station.raskreditaciya, Decimal('250.00'))
        self.assertEqual(station.raskreditaciya_currency, self.usd)
        self.assertEqual(station.comments, 'станционные условия')
        detail = self.client.get(reverse('rates:railstations_detail', args=[station.pk]))
        self.assertContains(detail, 'Ст-Новая')
        self.assertContains(detail, 'Город')
        self.assertContains(detail, 'Раскредитация')
        listing = self.client.get(reverse('rates:railstations_list'))
        self.assertContains(listing, reverse('rates:railstations_detail', args=[station.pk]))


class RailCommentsAndDirectoryUpgradeTests(V3Base):
    """Комментарии ж/д тарифов и обновлённые поля справочников (v42)."""

    def test_rail_comment_field_form_detail_and_excel(self):
        import io
        from .models import Operator, RailStations, RailTariffImport
        operator, _ = Operator.objects.get_or_create(name='ЖД-коммент')
        station, _ = RailStations.objects.get_or_create(city=self.city, station='Станция-км')
        response = self.client.get(reverse('rates:railimport_create'))
        self.assertContains(response, 'Комментарии')
        response = self.client.post(reverse('rates:railimport_create'), {
            'valid_from': '2026-01-01', 'valid_to': '2026-12-31',
            'operator': operator.pk, 'port': self.port.pk, 'terminal': self.terminal.pk,
            'city': self.city.pk, 'station': station.pk,
            'container_size': self.container.pk, 'container_type': self.container.pk,
            'weight_choice': 'up_to_24t', 'rate': '100.00', 'rate_currency': self.usd.pk,
            'security_cost': '0', 'security_currency': self.usd.pk,
            'comments': 'сезонное ограничение',
        })
        self.assertEqual(response.status_code, 302)
        rate = RailTariffImport.objects.get(comments='сезонное ограничение')
        detail = self.client.get(reverse('rates:railimport_detail', args=[rate.pk]))
        self.assertContains(detail, 'сезонное ограничение')
        # Выгрузка (xlsx) содержит колонку «Комментарии»; повторный импорт — дубликат.
        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import load_workbook
        export = self.client.get(reverse('rates:railimport_excel_export'))
        self.assertEqual(export.status_code, 200)
        headers = next(load_workbook(io.BytesIO(export.content)).active.values)
        self.assertIn('Комментарии', headers)
        upload = SimpleUploadedFile('export.xlsx', export.content)
        response = self.client.post(reverse('rates:railimport_excel_import'), {'excel_file': upload})
        self.assertContains(response, 'Пропущено точных повторов: 1')

    def test_directory_new_fields_render(self):
        response = self.client.get(reverse('rates:lines_create'))
        self.assertContains(response, 'Валюта demurrage/detention')
        self.assertContains(response, "Demurrage/detention свободный период, сут, 20")
        response = self.client.get(reverse('rates:terminals_create'))
        self.assertContains(response, 'Валюта хранения')
        self.assertContains(response, 'Комментарии')
        response = self.client.get(reverse('rates:railstations_create'))
        self.assertContains(response, 'Раскредитация')
        self.assertContains(response, 'Валюта раскредитации')
        self.assertContains(response, "Хранение свободный период импорт, сут, 40")


class BulkUiContractTests(V3Base):
    """UI-контракт bulk-панели: опции поля и action формы (регресс v37).

    Раньше фрахт-список имел два get_context_data (второй перекрывал bulk),
    а bulk-формы были без action и постили на GET-список → 405."""

    KIND_LISTS = ['freight', 'localcosts', 'dropoff', 'pickup', 'schedule',
                  'railimport', 'railexport', 'containerrelease', 'autodelivery']

    def test_freight_list_renders_bulk_field_options(self):
        response = self.client.get(reverse('rates:freightrate_list'))
        self.assertEqual(response.context['bulk_kind'], 'freight')
        defs = response.context['bulk_field_defs']
        self.assertTrue(defs, 'bulk_field_defs пуст во фрахт-списке')
        self.assertContains(response, '<option value="from_forwarder">')
        self.assertContains(response, '<option value="valid_from">')

    def test_bulk_form_action_points_to_bulk_endpoint(self):
        list_names = {k: ('freightrate' if k == 'freight' else k) for k in self.KIND_LISTS}
        for kind, list_name in list_names.items():
            with self.subTest(kind=kind):
                response = self.client.get(reverse(f'rates:{list_name}_list'))
                expected = 'action="%s"' % reverse('rates:tariff_bulk', args=[kind])
                self.assertContains(response, expected)

    def test_generic_bulk_endpoint_receives_form_post(self):
        # POST ровно в то, куда ведёт action формы (браузерный поток).
        response = self.client.post(
            reverse('rates:tariff_bulk', args=['freight']),
            {'action': 'delete'}, follow=True)
        self.assertContains(response, 'Отметьте хотя бы одну запись.')


class NegativeAmountTests(V3Base):
    """Отрицательные суммы drop-off/pick-up: Excel-импорт и bulk (v38)."""

    def _dropoff_row(self, cost):
        return {'valid_from': '01.01.2026', 'valid_to': '31.12.2026',
                'line': self.line.lines, 'city': self.city.name,
                'container_size': self.container.size, 'container_type': self.container.type,
                'container_ownership': 'COC', 'drop_off_cost': cost,
                'currency': self.usd.currency}

    def test_dropoff_import_accepts_negative_cost(self):
        from .tariff_excel import SPECS, import_tariffs
        result = import_tariffs([(2, self._dropoff_row('-50,25'), None)], SPECS['dropoff'])
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['created'], 1)
        self.assertEqual(DropOff.objects.get().drop_off_cost, Decimal('-50.25'))

    def test_dropoff_import_rejects_currency_text_in_amount(self):
        from .tariff_excel import SPECS, import_tariffs
        result = import_tariffs([(2, self._dropoff_row('150 USD'), None)], SPECS['dropoff'])
        self.assertEqual(result['created'], 0)
        self.assertIn('без валюты', result['errors'][0][1])
        self.assertFalse(DropOff.objects.exists())

    def test_read_amount_splits_error_messages(self):
        from .excel_import import read_amount
        self.assertEqual(read_amount('1 234,56'), Decimal('1234.56'))
        self.assertEqual(read_amount('-5', allow_negative=True), Decimal('-5'))
        with self.assertRaises(ValueError) as ctx:
            read_amount('-100', 'Ставка фрахта')
        self.assertIn('неотрицательное', str(ctx.exception))
        self.assertNotIn('без валюты', str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            read_amount('50 USD', 'Ставка фрахта')
        self.assertIn('без валюты', str(ctx.exception))

    def test_bulk_allows_negative_dropoff_and_pickup(self):
        drop = DropOff.objects.create(
            line=self.line, city=self.city, container_size=self.container,
            container_type=self.container, drop_off_cost=100, currency=self.usd,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        response = self.client.post(reverse('rates:tariff_bulk', args=['dropoff']), {
            'action': 'update', 'field': 'drop_off_cost', 'value_amount': '-50,25',
            'selected': [str(drop.pk)]})
        self.assertEqual(response.status_code, 302)
        drop.refresh_from_db()
        self.assertEqual(drop.drop_off_cost, Decimal('-50.25'))
        pick = PickUp.objects.create(
            line=self.line, city=self.city, container_size=self.container,
            container_type=self.container, pick_up_cost=80, currency=self.usd,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        response = self.client.post(reverse('rates:tariff_bulk', args=['pickup']), {
            'action': 'update', 'field': 'pick_up_cost', 'value_amount': '-30',
            'selected': [str(pick.pk)]})
        self.assertEqual(response.status_code, 302)
        pick.refresh_from_db()
        self.assertEqual(pick.pick_up_cost, Decimal('-30.00'))

    def test_bulk_keeps_other_amounts_non_negative(self):
        local = LocalCosts.objects.create(
            port=self.port, terminal=self.terminal, line=self.line, agent=self.agent,
            container_size=self.container, container_type=self.container,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
            conversion=Decimal('1.00'), thc=Decimal('100.00'), currency_thc=self.usd,
            thc_3d_cat=Decimal('0.00'), currency_thc_3d_cat=self.usd)
        response = self.client.post(reverse('rates:tariff_bulk', args=['localcosts']), {
            'action': 'update', 'field': 'thc', 'value_amount': '-5',
            'selected': [str(local.pk)]}, follow=True)
        local.refresh_from_db()
        self.assertEqual(local.thc, Decimal('100.00'))
        self.assertContains(response, 'неотрицательное')


class PickupExcelAndSchedulePageTests(V3Base):
    """Excel для pick-up и пагинация расписания (v39)."""

    def _pickup_row(self, cost):
        return {'valid_from': '01.01.2026', 'valid_to': '31.12.2026',
                'line': self.line.lines, 'city': self.city.name,
                'container_size': self.container.size, 'container_type': self.container.type,
                'container_ownership': '', 'pick_up_cost': cost,
                'currency': self.usd.currency}

    def test_pickup_list_has_excel_buttons(self):
        response = self.client.get(reverse('rates:pickup_list'))
        self.assertContains(response, reverse('rates:pickup_excel_import'))
        self.assertContains(response, reverse('rates:pickup_excel_export'))

    def test_pickup_import_accepts_negative_cost(self):
        from .tariff_excel import SPECS, import_tariffs
        result = import_tariffs([(2, self._pickup_row('-30'), None)], SPECS['pickup'])
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['created'], 1)
        self.assertEqual(PickUp.objects.get().pick_up_cost, Decimal('-30'))

    def test_pickup_export_round_trip(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .tariff_excel import SPECS, import_tariffs
        result = import_tariffs([(2, self._pickup_row('100'), None)], SPECS['pickup'])
        self.assertEqual(result['created'], 1)
        data = self.client.get(reverse('rates:pickup_excel_export')).content
        upload = SimpleUploadedFile('pickup.xlsx', data)
        response = self.client.post(reverse('rates:pickup_excel_import'), {'excel_file': upload})
        self.assertEqual(response.context['result'],
                         {'created': 0, 'duplicates': [2], 'errors': []})
        self.assertEqual(PickUp.objects.count(), 1)

    def test_all_export_contains_pickup(self):
        from io import BytesIO
        from zipfile import ZipFile
        response = self.client.get(reverse('rates:all_excel_export'))
        with ZipFile(BytesIO(b''.join(response.streaming_content))) as archive:
            self.assertIn('pickup.xlsx', archive.namelist())

    def test_commerce_cannot_use_pickup_excel(self):
        user = User.objects.create_user('commerce_pickup')
        user.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(user)
        for name in ('pickup_excel_import', 'pickup_excel_export', 'pickup_excel_template'):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f'rates:{name}')).status_code, 403)
        self.assertEqual(self.client.post(reverse('rates:pickup_excel_import')).status_code, 403)

    def test_schedule_list_paginates_over_25_rows(self):
        from datetime import timedelta
        base = date(2026, 3, 1)
        for i in range(26):
            VesselSchedule.objects.create(
                line=self.line, vessel=f'Ship {i}', pol=self.port, pod=self.pod,
                cut_off=base + timedelta(days=i), etd=base + timedelta(days=i),
                eta=base + timedelta(days=i + 1),
                space_available=1, containers_available=0)
        response = self.client.get(reverse('rates:schedule_list'))
        self.assertEqual(len(response.context['rates']), 25)
        self.assertContains(response, 'page=2')
        second = self.client.get(reverse('rates:schedule_list'), {'page': 2})
        self.assertEqual(len(second.context['rates']), 1)

class RatesApiTests(V3Base):
    """Внешний read-only API ставок (v40): токен, видимость, CORS, тумблер."""

    def setUp(self):
        super().setUp()
        from unittest.mock import patch
        env = patch.dict('os.environ', {
            'FREIGHT_API_TOKEN': 'secret-token',
            'FREIGHT_API_ORIGINS': 'https://partner.example',
        })
        env.start()
        self.addCleanup(env.stop)

    def _get(self, path='/api/rates/', params=None, **extra):
        return self.client.get(path, params or {}, HTTP_AUTHORIZATION='Bearer secret-token', **extra)

    def _rate(self, **overrides):
        data = dict(
            shipping_line=self.line, container_size=self.container, container_type=self.container,
            valid_from=date(2026, 3, 1), valid_to=date(2026, 6, 30), freight_rate=1000,
            currency=self.usd, pol=self.port, pod=self.pod,
            freight_terms_in_pol=self.terms['FI'], freight_terms_in_pod=self.terms['FO'])
        data.update(overrides)
        return FreightRates.objects.create(**data)

    def test_api_disabled_without_token_env(self):
        from unittest.mock import patch
        with patch.dict('os.environ', {'FREIGHT_API_TOKEN': ''}):
            response = self.client.get('/api/rates/', HTTP_AUTHORIZATION='Bearer secret-token')
        self.assertEqual(response.status_code, 404)

    def test_api_requires_valid_bearer_token(self):
        self.assertEqual(self.client.get('/api/rates/').status_code, 401)
        wrong = self.client.get('/api/rates/', HTTP_AUTHORIZATION='Bearer nope')
        self.assertEqual(wrong.status_code, 401)
        self.assertIn('Bearer', wrong['WWW-Authenticate'])
        self.assertEqual(self._get().status_code, 200)

    def test_api_returns_only_shared_rates(self):
        hidden = self._rate(freight_rate=500, valid_from=date(2026, 4, 1))
        FreightRates.objects.filter(pk=self.freight.pk).update(api_shared=True)
        response = self._get()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['count'], 1, data)
        rate = data['rates'][0]
        self.assertEqual(rate['id'], self.freight.pk)
        self.assertNotEqual(rate['id'], hidden.pk)
        self.assertEqual(rate['freight_rate'], '1000.00')
        self.assertEqual(rate['currency'], 'USD')
        self.assertEqual(rate['valid_from'], '2026-03-01')
        self.assertIn('POL', rate['pol'])
        self.assertEqual(rate['city'], 'Город')

    def test_api_rejects_write_methods(self):
        response = self.client.post('/api/rates/', {}, HTTP_AUTHORIZATION='Bearer secret-token')
        self.assertEqual(response.status_code, 405)

    def test_api_date_filter(self):
        FreightRates.objects.filter(pk=self.freight.pk).update(api_shared=True)
        self.assertEqual(self._get(params={'on': '2026-03-01'}).json()['count'], 1)
        self.assertEqual(self._get(params={'on': '2026-07-01'}).json()['count'], 0)
        self.assertEqual(self._get(params={'on': '01.03.2026'}).status_code, 400)

    def test_api_cors_preflight_and_origin(self):
        pre = self.client.options('/api/rates/', HTTP_ORIGIN='https://partner.example')
        self.assertEqual(pre.status_code, 204)
        self.assertEqual(pre['Access-Control-Allow-Origin'], 'https://partner.example')
        allowed = self._get(HTTP_ORIGIN='https://partner.example')
        self.assertEqual(allowed['Access-Control-Allow-Origin'], 'https://partner.example')
        foreign = self._get(HTTP_ORIGIN='https://evil.example')
        self.assertNotIn('Access-Control-Allow-Origin', foreign)

    def test_api_shared_toggle(self):
        url = reverse('rates:record_toggle', args=['freight', self.freight.pk, 'api_shared'])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        self.assertTrue(FreightRates.objects.get(pk=self.freight.pk).api_shared)
        self.client.post(url)
        self.assertFalse(FreightRates.objects.get(pk=self.freight.pk).api_shared)

    def test_commerce_cannot_toggle_api_shared(self):
        user = User.objects.create_user('commerce_api')
        user.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(user)
        url = reverse('rates:record_toggle', args=['freight', self.freight.pk, 'api_shared'])
        self.assertEqual(self.client.post(url).status_code, 403)

    def test_list_shows_toggle_only_for_editors(self):
        response = self.client.get(reverse('rates:freightrate_list'))
        self.assertContains(response, 'fbApiToggle')
        user = User.objects.create_user('commerce_ui_api')
        user.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(user)
        response = self.client.get(reverse('rates:freightrate_list'))
        self.assertNotContains(response, 'fbApiToggle')

    def test_form_optional_and_copy_does_not_share(self):
        from django.test import RequestFactory
        from .forms import FreightRatesForm
        from .views import FreightRatesCreateView
        self.assertFalse(FreightRatesForm().fields['api_shared'].required)
        self.assertFalse(FreightRatesForm().fields['commerce_hidden'].required)
        FreightRates.objects.filter(pk=self.freight.pk).update(api_shared=True, commerce_hidden=True)
        view = FreightRatesCreateView()
        view.request = RequestFactory().get('/', {'copy_from': self.freight.pk})
        initial = view.get_initial()
        self.assertNotIn('api_shared', initial)
        self.assertNotIn('commerce_hidden', initial)

class CommerceVisibilityAndExtraApiTests(V3Base):
    """Скрытие от commerce и внешний API ж/д/расписания/контейнеров/авто (v41)."""

    def setUp(self):
        super().setUp()
        from unittest.mock import patch
        env = patch.dict('os.environ', {
            'FREIGHT_API_TOKEN': 'secret-token',
            'FREIGHT_API_ORIGINS': 'https://partner.example',
        })
        env.start()
        self.addCleanup(env.stop)

    def _api(self, url_name, params=None, **extra):
        return self.client.get(reverse(url_name), params or {}, HTTP_AUTHORIZATION='Bearer secret-token', **extra)

    def _commerce_login(self):
        user = User.objects.create_user('commerce_v41')
        user.groups.add(Group.objects.get(name='commerce'))
        self.client.force_login(user)

    def _mk_freight(self, **overrides):
        data = dict(
            shipping_line=self.line, container_size=self.container, container_type=self.container,
            valid_from=date(2026, 3, 1), valid_to=date(2026, 6, 30), freight_rate=777,
            currency=self.usd, pol=self.port, pod=self.pod,
            freight_terms_in_pol=self.terms['FI'], freight_terms_in_pod=self.terms['FO'])
        data.update(overrides)
        return FreightRates.objects.create(**data)

    def _mk_schedule(self, **overrides):
        data = dict(line=self.line, vessel='Ship', pol=self.port, pod=self.pod,
                    cut_off=date(2026, 3, 1), etd=date(2026, 3, 5), eta=date(2026, 3, 10),
                    space_available=1, containers_available=0)
        data.update(overrides)
        return VesselSchedule.objects.create(**data)

    def _mk_rail(self, export=False, **overrides):
        operator = Operator.objects.get_or_create(name='Оператор v41')[0]
        station = RailStations.objects.get_or_create(city=self.city, station='Станция v41')[0]
        data = dict(operator=operator, city=self.city, station=station, port=self.port,
                    container_size=self.container, container_type=self.container,
                    weight_choice=RailTariffImport.WEIGHT_CHOICES[0][0],
                    rate=100, rate_currency=self.usd,
                    security_cost=0, security_currency=self.usd,
                    valid_from=date(2026, 3, 1), valid_to=date(2026, 6, 30))
        if not export:
            data['terminal'] = self.terminal
        data.update(overrides)
        model = RailTariffExport if export else RailTariffImport
        return model.objects.create(**data)

    def _mk_container(self, **overrides):
        owner = ContainerOwner.objects.get_or_create(name='Владелец v41')[0]
        data = dict(owner=owner, issue_port=self.port, container_size=self.container,
                    container_type=self.container, issue_rate=100, currency=self.usd,
                    free_days=7, cnp_daily_cost=10, return_port=self.pod,
                    valid_from=date(2026, 3, 1), valid_to=date(2026, 6, 30))
        data.update(overrides)
        return ContainerRelease.objects.create(**data)

    def _mk_auto(self, **overrides):
        data = dict(loading_port=self.port, container_size=self.container, container_type=self.container,
                    weight=1000, unloading_place='Адрес v41', delivery_cost=50, currency=self.usd,
                    valid_from=date(2026, 3, 1), valid_to=date(2026, 6, 30))
        data.update(overrides)
        return AutoDelivery.objects.create(**data)

    def test_freight_hidden_from_commerce_in_list_and_detail(self):
        FreightRates.objects.filter(pk=self.freight.pk).update(commerce_hidden=True)
        self.assertEqual(len(self.client.get(reverse('rates:freightrate_list')).context['rates']), 1)
        self.assertEqual(self.client.get(reverse('rates:freightrate_detail', args=[self.freight.pk])).status_code, 200)
        self._commerce_login()
        listing = self.client.get(reverse('rates:freightrate_list'))
        self.assertEqual(len(listing.context['rates']), 0)
        self.assertEqual(self.client.get(reverse('rates:freightrate_detail', args=[self.freight.pk])).status_code, 404)

    def test_calculator_excludes_hidden_from_commerce(self):
        self._mk_freight()
        FreightRates.objects.filter(pk=self.freight.pk).update(commerce_hidden=True)
        params = dict(pol=self.port.pk, pod=self.pod.pk, date='2026-03-01')
        logist_rows = len(self.client.get(reverse('rates:route_calculator'), params).context['rows'])
        self.assertEqual(logist_rows, 2)
        self._commerce_login()
        commerce_rows = len(self.client.get(reverse('rates:route_calculator'), params).context['rows'])
        self.assertEqual(commerce_rows, 1)

    def test_schedule_list_hidden_from_commerce(self):
        self._mk_schedule(vessel='Скрытое судно')
        self._mk_schedule(vessel='Видимое судно')
        VesselSchedule.objects.filter(vessel='Скрытое судно').update(commerce_hidden=True)
        self.assertEqual(len(self.client.get(reverse('rates:schedule_list')).context['rates']), 2)
        self._commerce_login()
        listing = self.client.get(reverse('rates:schedule_list'))
        self.assertEqual(len(listing.context['rates']), 1)
        self.assertContains(listing, 'Видимое судно')
        self.assertNotContains(listing, 'Скрытое судно')

    def test_record_toggle_flips_both_flags_for_every_kind(self):
        records = {
            'freight': self._mk_freight(),
            'schedule': self._mk_schedule(),
            'railimport': self._mk_rail(),
            'railexport': self._mk_rail(export=True),
            'containerrelease': self._mk_container(),
            'autodelivery': self._mk_auto(),
        }
        for kind, record in records.items():
            for flag in ('api_shared', 'commerce_hidden'):
                with self.subTest(kind=kind, flag=flag):
                    url = reverse('rates:record_toggle', args=[kind, record.pk, flag])
                    self.assertEqual(self.client.get(url).status_code, 405)
                    self.client.post(url)
                    record.refresh_from_db()
                    self.assertTrue(getattr(record, flag))
                    self.client.post(url)
                    record.refresh_from_db()
                    self.assertFalse(getattr(record, flag))

    def test_extra_api_endpoints_require_token_and_respect_flag(self):
        cases = [
            ('rates:api_schedules', self._mk_schedule()),
            ('rates:api_rail_import', self._mk_rail()),
            ('rates:api_rail_export', self._mk_rail(export=True)),
            ('rates:api_containers', self._mk_container()),
            ('rates:api_auto_delivery', self._mk_auto()),
        ]
        for url_name, record in cases:
            with self.subTest(url=url_name):
                self.assertEqual(self.client.get(reverse(url_name)).status_code, 401)
                self.assertEqual(self._api(url_name).json()['count'], 0)
                record.api_shared = True
                record.save(update_fields=['api_shared'])
                data = self._api(url_name).json()
                self.assertEqual(data['count'], 1, data)
                self.assertEqual(data['rates'][0]['id'], record.pk)

    def test_extra_api_rejects_writes(self):
        self._mk_schedule()
        response = self.client.post(reverse('rates:api_schedules'), {}, HTTP_AUTHORIZATION='Bearer secret-token')
        self.assertEqual(response.status_code, 405)

    def test_containers_api_date_filter(self):
        record = self._mk_container()
        record.api_shared = True
        record.save(update_fields=['api_shared'])
        self.assertEqual(self._api('rates:api_containers', params={'on': '2026-03-15'}).json()['count'], 1)
        self.assertEqual(self._api('rates:api_containers', params={'on': '2026-08-01'}).json()['count'], 0)
        self.assertEqual(self._api('rates:api_containers', params={'on': 'bad'}).status_code, 400)

    def test_freight_excel_import_sets_visibility_flags(self):
        from .excel_import import import_rows
        row = {'valid_from': '2026-03-01', 'valid_to': '2026-06-30', 'shipping_line': 'Линия',
               'pol': 'POL', 'pod': 'POD', 'container_size_text': '40', 'container_type_text': 'HC',
               'freight_rate': '1500', 'currency': 'USD', 'freight_terms_in_pol': 'FI',
               'freight_terms_in_pod': 'FO', 'api_shared': 'да', 'commerce_hidden': 'да'}
        result = import_rows([(2, row, None)])
        self.assertEqual(result['errors'], [], result)
        self.assertEqual(result['created'], 1)
        rate = FreightRates.objects.get(freight_rate=1500)
        self.assertTrue(rate.api_shared)
        self.assertTrue(rate.commerce_hidden)
        # Старый файл без новых колонок: флаги выключены.
        old_row = {k: v for k, v in row.items() if k not in ('api_shared', 'commerce_hidden')}
        old_row['freight_rate'] = '1600'
        old_row['valid_to'] = '2026-12-31'
        result = import_rows([(3, old_row, None)])
        self.assertEqual(result['errors'], [], result)
        rate = FreightRates.objects.get(freight_rate=1600)
        self.assertFalse(rate.api_shared)
        self.assertFalse(rate.commerce_hidden)

    def test_schedule_excel_import_sets_flags(self):
        from .tariff_excel import SPECS, import_tariffs
        row = {'line': 'Линия', 'vessel': 'Excel Ship', 'space_available': 'Да', 'containers_available': 'Да',
               'pol': 'POL', 'cut_off': '01.03.2026', 'etd': '05.03.2026', 'pod': 'POD',
               'eta': '10.03.2026', 'api_shared': 'да', 'commerce_hidden': 'нет'}
        result = import_tariffs([(2, row, None)], SPECS['schedule'])
        self.assertEqual(result['errors'], [], result)
        self.assertEqual(result['created'], 1)
        schedule = VesselSchedule.objects.get(vessel='Excel Ship')
        self.assertTrue(schedule.api_shared)
        self.assertFalse(schedule.commerce_hidden)

    def test_templates_include_visibility_columns(self):
        from io import BytesIO
        from openpyxl import load_workbook
        for name in ('freight', 'schedule'):
            with self.subTest(template=name):
                response = self.client.get(reverse(f'rates:{name}_excel_template'))
                headers = next(load_workbook(BytesIO(response.content)).active.values)
                self.assertIn('В API', headers)
                self.assertIn('Скрыт от commerce', headers)

    def test_all_lists_render_toggle_buttons(self):
        self._mk_freight()
        self._mk_schedule()
        self._mk_rail()
        self._mk_rail(export=True)
        self._mk_container()
        self._mk_auto()
        for name in ('freightrate_list', 'schedule_list', 'railimport_list', 'railexport_list',
                     'containerrelease_list', 'autodelivery_list'):
            with self.subTest(list=name):
                response = self.client.get(reverse(f'rates:{name}'))
                self.assertContains(response, '/toggle/')


