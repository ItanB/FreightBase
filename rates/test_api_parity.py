"""Внешний read-only API: разделы без флага «глаз» (v46).

Полный паритет с ролью commerce: локальные сборы, drop-off, pick-up, курсы
валют, доп. сборы и «Хранение и demurrage» отдаются целиком — без фильтра
api_shared (у этих моделей флага нет), ровно как их видит commerce на сайте.
"""
import os
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from .models import (Agents, Cities, ContainerSizesTypes, Currencies, DropOff,
                     ExchangeRate, FreightRates, FreightTerm,
                     LocalCostLineCharge, LocalCosts, PickUp, Ports, RailStations,
                     ShippingLines, StorageDemurrage, Terminals, VesselSchedule)

TOKEN = 'ab' * 32
ORIGIN = 'https://partner.example'

NEW_ENDPOINTS = (
    'rates:api_localcosts', 'rates:api_dropoff', 'rates:api_pickup',
    'rates:api_exchange_rates', 'rates:api_linecharges', 'rates:api_storage',
)


class ApiParityBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usd = Currencies.objects.create(currency='USD')
        cls.eur = Currencies.objects.create(currency='EUR')
        cls.line = ShippingLines.objects.create(lines='Линия API')
        cls.agent = Agents.objects.create(line=cls.line, agents='Агент API')
        cls.port = Ports.objects.create(country='Россия', sea_ports='Порт API')
        cls.terminal = Terminals.objects.create(port=cls.port, terminal='Терминал API')
        cls.city = Cities.objects.create(name='Город API')
        cls.ct40 = ContainerSizesTypes.objects.create(size='40', type='HC')

        cls.local = LocalCosts.objects.create(
            port=cls.port, terminal=cls.terminal, line=cls.line, agent=cls.agent,
            container_size=cls.ct40, container_type=cls.ct40,
            container_ownership='', conversion=Decimal('1.50'),
            thc=Decimal('100.00'), currency_thc=cls.usd,
            thc_3d_cat=Decimal('0.00'), currency_thc_3d_cat=cls.usd,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
            direction='Импорт')
        cls.charge = LocalCostLineCharge.objects.create(
            local_cost=cls.local, charge_name='Seal fee',
            charge_amount=Decimal('25.00'), currency=cls.usd,
            direction='Импорт')

        cls.drop = DropOff.objects.create(
            line=cls.line, city=cls.city, container_size=cls.ct40,
            container_type=cls.ct40, container_ownership='',
            drop_off_cost=Decimal('150.00'), currency=cls.usd,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))
        cls.pick = PickUp.objects.create(
            line=cls.line, city=cls.city, container_size=cls.ct40,
            container_type=cls.ct40, container_ownership='',
            pick_up_cost=Decimal('120.00'), currency=cls.usd,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31))

        cls.rate_old = ExchangeRate.objects.create(
            from_currency=cls.usd, to_currency=cls.eur,
            effective_date=date(2025, 6, 1), rate=Decimal('0.9200'))
        cls.rate_new = ExchangeRate.objects.create(
            from_currency=cls.usd, to_currency=cls.eur,
            effective_date=date(2026, 6, 1), rate=Decimal('0.8800'))

        cls.storage_line = StorageDemurrage.objects.create(
            line=cls.line, direction='Экспорт', days_from=0, days_to=10,
            rate_per_day=Decimal('20.00'), currency=cls.usd,
            container_size=cls.ct40, comments='Интервал линии')
        cls.storage_term = StorageDemurrage.objects.create(
            terminal=cls.terminal, days_from=10,
            rate_per_day=Decimal('15.00'), currency=cls.usd,
            comments='Интервал терминала')
        cls.station = RailStations.objects.create(
            city=cls.city, station='Станция API', raskreditaciya=Decimal('250.00'),
            raskreditaciya_currency=cls.usd, comments='Станционные условия')
        cls.storage_station = StorageDemurrage.objects.create(
            station=cls.station, days_from=0, days_to=5,
            rate_per_day=Decimal('10.00'), currency=cls.usd,
            comments='Интервал станции')

    def api(self, url_name, args=(), token=TOKEN, header_token=None, origin=ORIGIN,
           **params):
        """token — что на сервере (FREIGHT_API_TOKEN), header_token — что шлём в заголовке."""
        env = {'FREIGHT_API_TOKEN': token or '', 'FREIGHT_API_ORIGINS': ORIGIN}
        kwargs = {}
        if origin:
            kwargs['HTTP_ORIGIN'] = origin
        if header_token is None:
            header_token = token
        if header_token:
            kwargs['HTTP_AUTHORIZATION'] = 'Bearer ' + header_token
        with patch.dict(os.environ, env):
            return self.client.get(reverse(url_name, args=args), params, **kwargs)


class ApiTokenAndMethodTests(ApiParityBase):
    def test_endpoints_without_token_are_off(self):
        for name in NEW_ENDPOINTS:
            with self.subTest(endpoint=name):
                response = self.api(name, token='')
                self.assertEqual(response.status_code, 404)

    def test_endpoints_reject_wrong_token(self):
        for name in NEW_ENDPOINTS:
            with self.subTest(endpoint=name):
                response = self.api(name, header_token='ff' * 32)
                self.assertEqual(response.status_code, 401)

    def test_endpoints_accept_only_get(self):
        with patch.dict(os.environ, {'FREIGHT_API_TOKEN': TOKEN}):
            response = self.client.post(reverse('rates:api_storage'))
        self.assertEqual(response.status_code, 405)


class ApiParityContentTests(ApiParityBase):
    def test_new_sections_return_all_rows(self):
        """Разделы без «глаза» отдаются целиком — как их видит commerce."""
        expected = {
            'rates:api_localcosts': (1, {'id': self.local.id,
                                         'container': '40/HC',
                                         'direction': 'Импорт',
                                         'thc': '100.00 USD',
                                         'conversion': '1.50%',
                                         'line_charges': 'Seal fee: 25.00 USD'}),
            'rates:api_dropoff': (1, {'id': self.drop.id,
                                      'line': 'Линия API',
                                      'city': 'Город API',
                                      'container': '40/HC',
                                      'drop_off_cost': '150.00 USD'}),
            'rates:api_pickup': (1, {'id': self.pick.id,
                                     'pick_up_cost': '120.00 USD'}),
            'rates:api_exchange_rates': (2, {'from_currency': 'USD',
                                             'to_currency': 'EUR'}),
            'rates:api_linecharges': (1, {'id': self.charge.id,
                                          'local_cost': '#%s' % self.local.id,
                                          'charge_name': 'Seal fee',
                                          'charge_amount': '25.00 USD',
                                          'direction': 'Импорт'}),
            'rates:api_storage': (3, {'kind': 'Demurrage/detention',
                                      'target': 'Линия API',
                                      'container_size': '40 / HC',
                                      'direction': 'Экспорт',
                                      'rate_per_day': '20.00',
                                      'currency': 'USD'}),
        }
        for name, (count, fields) in expected.items():
            with self.subTest(endpoint=name):
                response = self.api(name)
                self.assertEqual(response.status_code, 200)
                payload = response.json()
                self.assertEqual(payload['count'], count)
                self.assertEqual(len(payload['rates']), count)
                record = payload['rates'][0]
                for key, value in fields.items():
                    self.assertEqual(record.get(key), value, key)

    def test_storage_second_row_and_station_shape(self):
        payload = self.api('rates:api_storage').json()
        by_id = {r['id']: r for r in payload['rates']}
        term = by_id[self.storage_term.id]
        self.assertEqual(term['kind'], 'Хранение')
        # Terminals.__str__ = 'Терминал (Порт)' — так же, как в списке на сайте.
        self.assertEqual(term['target'], 'Терминал API (Порт API)')
        self.assertIsNone(term['container_size'])
        self.assertIsNone(term['direction'])
        self.assertIsNone(term['days_to'])
        self.assertEqual(term['comments'], 'Интервал терминала')

    def test_linecharge_direction_empty_is_null(self):
        self.charge.direction = ''
        self.charge.save(update_fields=['direction'])
        record = self.api('rates:api_linecharges').json()['rates'][0]
        self.assertIsNone(record['direction'])


class ApiDateFilterTests(ApiParityBase):
    def test_localcosts_on_date_filters_range(self):
        LocalCosts.objects.create(
            port=self.port, terminal=self.terminal, line=self.line,
            agent=self.agent, container_size=self.ct40,
            container_type=self.ct40, container_ownership='',
            conversion=Decimal('2.00'), thc=Decimal('90.00'),
            currency_thc=self.usd, thc_3d_cat=Decimal('0.00'),
            currency_thc_3d_cat=self.usd,
            valid_from=date(2027, 1, 1), valid_to=date(2027, 12, 31),
            direction='')
        payload = self.api('rates:api_localcosts', on='2026-06-01').json()
        self.assertEqual(payload['count'], 1)
        self.assertEqual(payload['rates'][0]['id'], self.local.id)
        payload = self.api('rates:api_localcosts', on='2027-06-01').json()
        self.assertEqual(payload['count'], 1)
        self.assertEqual(payload['rates'][0]['valid_from'], '2027-01-01')

    def test_exchange_rates_on_date_keeps_rates_up_to_date(self):
        payload = self.api('rates:api_exchange_rates', on='2026-01-01').json()
        self.assertEqual(payload['count'], 1)
        self.assertEqual(Decimal(payload['rates'][0]['rate']), Decimal('0.92'))
        payload = self.api('rates:api_exchange_rates').json()
        self.assertEqual(payload['count'], 2)

    def test_storage_ignores_on_parameter(self):
        """У хранения дат нет: ?on= не фильтрует и не ломает ответ."""
        payload = self.api('rates:api_storage', on='2020-01-01').json()
        self.assertEqual(payload['count'], 3)

    def test_invalid_date_is_400(self):
        response = self.api('rates:api_localcosts', on='01.06.2026')
        self.assertEqual(response.status_code, 400)


class ApiCorsTests(ApiParityBase):
    def test_allowed_origin_gets_cors_header(self):
        response = self.api('rates:api_storage')
        self.assertEqual(response['Access-Control-Allow-Origin'], ORIGIN)
        self.assertEqual(response['Access-Control-Allow-Methods'], 'GET, POST, OPTIONS')

    def test_unknown_origin_gets_no_cors_header(self):
        response = self.api('rates:api_storage', origin='https://evil.example')
        self.assertNotIn('Access-Control-Allow-Origin', response)

    def test_preflight_options(self):
        with patch.dict(os.environ, {'FREIGHT_API_TOKEN': TOKEN,
                                     'FREIGHT_API_ORIGINS': ORIGIN}):
            response = self.client.options(reverse('rates:api_storage'),
                                           HTTP_ORIGIN=ORIGIN,
                                           HTTP_ACCESS_CONTROL_REQUEST_METHOD='GET')
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response['Access-Control-Allow-Origin'], ORIGIN)



class ApiDirectoryDetailTests(ApiParityBase):
    """Карточки справочников для кликабельных объектов просмотрщика (v47)."""

    def test_line_detail_with_contract_and_storage(self):
        response = self.api('rates:api_line_detail', args=[self.line.pk])
        self.assertEqual(response.status_code, 200)
        record = response.json()['rates'][0]
        self.assertEqual(record['lines'], 'Линия API')
        self.assertIn('contract_number', record)
        self.assertIn('comments', record)
        self.assertEqual(len(record['storage']), 1)
        self.assertEqual(record['storage'][0]['rate_per_day'], '20.00')
        self.assertEqual(record['storage'][0]['kind'], 'Demurrage/detention')

    def test_terminal_detail_with_storage(self):
        response = self.api('rates:api_terminal_detail', args=[self.terminal.pk])
        self.assertEqual(response.status_code, 200)
        record = response.json()['rates'][0]
        self.assertEqual(record['terminal'], 'Терминал API')
        self.assertEqual(record['port'], 'Порт API (Россия)')
        self.assertEqual(len(record['storage']), 1)
        self.assertEqual(record['storage'][0]['comments'], 'Интервал терминала')

    def test_station_detail_with_raskreditaciya_and_storage(self):
        response = self.api('rates:api_station_detail', args=[self.station.pk])
        self.assertEqual(response.status_code, 200)
        record = response.json()['rates'][0]
        self.assertEqual(record['station'], 'Станция API')
        self.assertEqual(record['city'], 'Город API')
        self.assertEqual(record['raskreditaciya'], '250.00')
        self.assertEqual(record['raskreditaciya_currency'], 'USD')
        self.assertEqual(record['comments'], 'Станционные условия')
        self.assertEqual(len(record['storage']), 1)

    def test_unknown_pk_is_404(self):
        for name in ('rates:api_line_detail', 'rates:api_terminal_detail',
                     'rates:api_station_detail'):
            with self.subTest(endpoint=name):
                response = self.api(name, args=[999999])
                self.assertEqual(response.status_code, 404)

    def test_detail_requires_token(self):
        response = self.api('rates:api_line_detail', args=[self.line.pk], token='')
        self.assertEqual(response.status_code, 404)
        response = self.api('rates:api_line_detail', args=[self.line.pk],
                            header_token='ff' * 32)
        self.assertEqual(response.status_code, 401)

    def test_list_records_carry_ids_for_links(self):
        local = self.api('rates:api_localcosts').json()['rates'][0]
        self.assertEqual(local['line_id'], self.line.pk)
        self.assertEqual(local['terminal_id'], self.terminal.pk)
        storage = self.api('rates:api_storage').json()['rates']
        by_id = {r['id']: r for r in storage}
        self.assertEqual(by_id[self.storage_line.id]['target_type'], 'line')
        self.assertEqual(by_id[self.storage_line.id]['target_id'], self.line.pk)
        self.assertEqual(by_id[self.storage_term.id]['target_type'], 'terminal')
        self.assertEqual(by_id[self.storage_station.id]['target_type'], 'station')


class ApiFreightTotalsTests(ApiParityBase):
    """«Итого» в списке, «В ставку входит» в «Подробнее» (v48), карточка и бюджет запросов (v49)."""

    def make_rate(self, **overrides):
        fi, _ = FreightTerm.objects.get_or_create(code='FI',
                                                   defaults={'description': ''})
        lo, _ = FreightTerm.objects.get_or_create(code='LO',
                                                   defaults={'description': ''})
        data = dict(
            shipping_line=self.line, container_size=self.ct40,
            container_type=self.ct40, container_ownership='',
            freight_rate=Decimal('1000.00'), currency=self.usd,
            pol=self.port, pod=self.port,
            freight_terms_in_pol=fi, freight_terms_in_pod=lo,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
            api_shared=True, comments='Комментарий ставки',
            special_rate_note='СПЕЦ',
        )
        data.update(overrides)
        return FreightRates.objects.create(**data)

    def test_rate_carries_total_and_calculation(self):
        rate = self.make_rate()
        payload = self.api('rates:api_rates').json()
        self.assertEqual(payload['count'], 1)
        record = payload['rates'][0]
        self.assertEqual(record['id'], rate.pk)
        self.assertEqual(record['comments'], 'Комментарий ставки')
        # Без подходящих локальных сборов итог = фрахт.
        self.assertEqual(record['total_rate'], '1000.00')
        self.assertEqual(record['calculation']['total'], '1000.00')
        self.assertEqual(record['total_rate'], record['calculation']['total'])
        self.assertFalse(record['total_partial'])
        names = [item['name'] for item in record['calculation']['items']]
        self.assertIn('Фрахт', names)
        for item in record['calculation']['items']:
            self.assertIn('amount', item)
            self.assertIn('source', item)
        # Список без THC 3-й категории (v49): блок отдаёт карточка —
        # иначе список стоил 5 запросов на ставку (151 на страницу).
        self.assertNotIn('thc3', record)
        self.assertFalse(record['drop_included'])

    def test_detail_returns_full_calculation_and_thc3(self):
        rate = self.make_rate()
        self.local.thc_3d_cat = Decimal('50.00')
        self.local.direction = ''
        self.local.save(update_fields=['thc_3d_cat', 'direction'])
        response = self.api('rates:api_freight_detail', args=[rate.pk])
        self.assertEqual(response.status_code, 200)
        record = response.json()['rates'][0]
        self.assertEqual(record['id'], rate.pk)
        names = [item['name'] for item in record['calculation']['items']]
        self.assertIn('Фрахт', names)
        # Флаг выключен — THC 3-й категории в итог не входит (красная строка).
        self.assertFalse(record['thc3']['included'])
        self.assertEqual(record['thc3']['amount'], '50.00')
        self.assertEqual(record['thc3']['currency'], 'USD')
        # Локальные сборы с направлением «оба» попадают в итог.
        self.assertGreater(Decimal(record['total_rate']), Decimal('1000.00'))

    def test_detail_hidden_rate_404(self):
        rate = self.make_rate(api_shared=False)
        response = self.api('rates:api_freight_detail', args=[rate.pk])
        self.assertEqual(response.status_code, 404)

    def test_list_query_budget(self):
        # Список — только расчёт итога (1 запрос на ставку), без блока THC.
        # Замер: v48 стоил 7 запросов на ставку (151 на страницу из 25).
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.make_rate()
        with CaptureQueriesContext(connection) as ctx:
            response = self.api('rates:api_rates')
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(
            len(ctx.captured_queries), 5,
            f'список из одной ставки занял {len(ctx.captured_queries)} запросов')

    def test_total_matches_site_calculation_with_local_costs(self):
        # Локальные сборы подходят по направлению (пустое = оба) — итог растёт.
        self.local.direction = ''
        self.local.save(update_fields=['direction'])
        self.make_rate()
        record = self.api('rates:api_rates').json()['rates'][0]
        self.assertEqual(record['total_rate'], record['calculation']['total'])
        total = Decimal(record['total_rate'])
        self.assertGreater(total, Decimal('1000.00'))
        names = [item['name'] for item in record['calculation']['items']]
        self.assertTrue(any('Конвертация' in n for n in names), names)

    def test_hidden_rate_not_in_api(self):
        self.make_rate(api_shared=False)
        self.assertEqual(self.api('rates:api_rates').json()['count'], 0)


class ApiCalculatorTests(ApiParityBase):
    """Калькулятор маршрутов в API: форма, поиск, пересчёт, Excel (v50)."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # Итоги в USD и RUB требуют обеих валют и курса между ними.
        cls.rub = Currencies.objects.create(currency='RUB')
        cls.usd_rub = ExchangeRate.objects.create(
            from_currency=cls.usd, to_currency=cls.rub,
            effective_date=date(2025, 1, 1), rate=Decimal('90.0000'))

    SEARCH = {'date': '2026-06-01'}

    def make_freight(self, **overrides):
        fi, _ = FreightTerm.objects.get_or_create(code='FI',
                                                   defaults={'description': ''})
        lo, _ = FreightTerm.objects.get_or_create(code='LO',
                                                   defaults={'description': ''})
        data = dict(
            shipping_line=self.line, container_size=self.ct40,
            container_type=self.ct40, container_ownership='',
            freight_rate=Decimal('1000.00'), currency=self.usd,
            pol=self.port, pod=self.port,
            freight_terms_in_pol=fi, freight_terms_in_pod=lo,
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
            api_shared=True,
        )
        data.update(overrides)
        return FreightRates.objects.create(**data)

    def post(self, data, token=TOKEN, origin=ORIGIN):
        env = {'FREIGHT_API_TOKEN': token or '', 'FREIGHT_API_ORIGINS': origin}
        kwargs = {}
        if origin:
            kwargs['HTTP_ORIGIN'] = origin
        if token:
            kwargs['HTTP_AUTHORIZATION'] = 'Bearer ' + token
        with patch.dict(os.environ, env):
            return self.client.post(reverse('rates:api_calculator'), data, **kwargs)

    def sea_params(self):
        return {'pol': str(self.port.pk), 'pod': str(self.port.pk),
                'date': self.SEARCH['date']}

    def test_options_without_search(self):
        response = self.api('rates:api_calculator')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsNone(data['rows'])
        options = data['options']
        self.assertEqual([p['label'] for p in options['ports']],
                         ['Порт API (Россия)'])
        self.assertEqual([c['label'] for c in options['cities']], ['Город API'])
        self.assertEqual([c['label'] for c in options['containers']], ['40 / HC'])
        self.assertEqual(options['final_address'], [])

    def test_sea_search_rows_like_site(self):
        rate = self.make_freight()
        response = self.api('rates:api_calculator', **self.sea_params())
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['count'], 1)
        self.assertFalse(data['truncated'])
        row = data['rows'][0]
        self.assertEqual(row['mode'], 'sea')
        self.assertEqual(row['freight']['id'], rate.pk)
        self.assertEqual(row['freight']['total'], '1000.00')
        self.assertEqual(row['freight']['container'], '40/HC')
        # Морская часть без предупреждений — полный итог, лучшая цена.
        self.assertEqual(row['warnings'], [])
        self.assertTrue(row['is_best'])
        self.assertEqual(row['total_usd'], '1000.00')
        self.assertEqual(row['total_rub'], '90000.00')
        self.assertIsNone(row['rail'])
        self.assertEqual(row['opts']['auto_currency'], 'RUB')

    def test_invalid_combo_returns_field_errors(self):
        response = self.api('rates:api_calculator',
                            **{'pol': str(self.port.pk),
                                    'date': self.SEARCH['date']})
        self.assertEqual(response.status_code, 400)
        errors = response.json()['errors']
        flat = ' '.join(msg for msgs in errors.values() for msg in msgs)
        self.assertIn('сочетани', flat)

    def test_hidden_freight_not_in_rows(self):
        visible = self.make_freight()
        self.make_freight(api_shared=False)
        data = self.api('rates:api_calculator', **self.sea_params()).json()
        self.assertEqual([r['freight']['id'] for r in data['rows']],
                         [visible.pk])

    def test_commerce_hidden_still_visible_to_api(self):
        # API-глаз независим от commerce_hidden (решение по флагам).
        self.make_freight(commerce_hidden=True)
        data = self.api('rates:api_calculator', **self.sea_params()).json()
        self.assertEqual(data['count'], 1)

    def test_recalculate_drop_per_row(self):
        self.make_freight(city=self.city)
        params = {'pol': str(self.port.pk), 'city': str(self.city.pk),
                  'date': self.SEARCH['date']}
        before = self.api('rates:api_calculator', **params).json()
        row = before['rows'][0]
        self.assertFalse(row['opts']['drop'])
        body = dict(params)
        body[f"drop_{row['key']}"] = '1'
        after = self.post(body).json()
        row = after['rows'][0]
        self.assertTrue(row['opts']['drop'])
        # Drop-off из справочника (150 USD) прибавился к итогу.
        self.assertEqual(Decimal(after['rows'][0]['total_usd'])
                         - Decimal(before['rows'][0]['total_usd']),
                         Decimal('150.00'))

    def test_excel_export(self):
        self.make_freight()
        body = dict(self.sea_params(), action='export')
        response = self.post(body)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content[:2] == b'PK',
                        'ожидался xlsx (zip-контейнер)')
        self.assertIn('route_calculation.xlsx',
                      response['Content-Disposition'])

    def test_sailings_respect_api_shared(self):
        self.make_freight()
        # Выходы не раньше даты поиска (2026-06-01), cut_off ≤ etd ≤ eta.
        common = dict(line=self.line, pol=self.port, pod=self.port,
                      cut_off=date(2026, 6, 5), eta=date(2026, 6, 20),
                      space_available=1, containers_available=1)
        VesselSchedule.objects.create(
            vessel='Видимое судно', etd=date(2026, 6, 8),
            api_shared=True, **common)
        VesselSchedule.objects.create(
            vessel='Скрытое судно', etd=date(2026, 6, 12),
            api_shared=False, **common)
        data = self.api('rates:api_calculator', **self.sea_params()).json()
        vessels = [s['vessel'] for s in data['rows'][0]['sailings']]
        self.assertEqual(vessels, ['Видимое судно'])

    def test_requires_token(self):
        response = self.api('rates:api_calculator', header_token='')
        self.assertEqual(response.status_code, 401)
