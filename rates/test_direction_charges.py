"""Направление локальных/доп. сборов (Импорт/Экспорт) и флаг LIFO/FILO."""
from datetime import date
from decimal import Decimal
from io import BytesIO

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from .calculations import calculate_freight
from .forms import FreightRatesForm
from .models import (
    Agents, ContainerSizesTypes, Currencies, FreightRates, FreightTerm,
    LocalCostLineCharge, LocalCosts, Ports, ShippingLines, Terminals,
)


class DirectionFixtures(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.terms = {code: FreightTerm.objects.create(code=code) for code in ('FI', 'FO', 'LI', 'LO')}
        cls.line = ShippingLines.objects.create(lines='Линия направления')
        cls.agent = Agents.objects.create(line=cls.line, agents='Агент')
        cls.pol = Ports.objects.create(country='Россия', sea_ports='SPB')
        cls.pod = Ports.objects.create(country='Китай', sea_ports='Ningbo')
        cls.term_pol = Terminals.objects.create(port=cls.pol, terminal='Терминал POL')
        cls.term_pod = Terminals.objects.create(port=cls.pod, terminal='Терминал POD')
        cls.container = ContainerSizesTypes.objects.create(size='40', type='HC')
        cls.usd = Currencies.objects.create(currency='USD')

        def local(port, terminal, direction, thc, charge_amount):
            record = LocalCosts.objects.create(
                valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
                line=cls.line, agent=cls.agent, port=port, terminal=terminal,
                container_size=cls.container, container_type=cls.container,
                conversion=0, thc=thc, currency_thc=cls.usd,
                thc_3d_cat=0, currency_thc_3d_cat=cls.usd,
                direction=direction,
            )
            LocalCostLineCharge.objects.create(
                local_cost=record, charge_name='Документы',
                charge_amount=charge_amount, currency=cls.usd, direction=direction,
            )
            return record

        cls.local_pol_export = local(cls.pol, cls.term_pol, 'Экспорт', 100, 12)
        cls.local_pol_import = local(cls.pol, cls.term_pol, 'Импорт', 900, 999)
        cls.local_pod_import = local(cls.pod, cls.term_pod, 'Импорт', 50, 30)
        cls.local_pod_export = local(cls.pod, cls.term_pod, 'Экспорт', 700, 707)

        def rate(terms_pol, terms_pod, terminal=None, **kwargs):
            return FreightRates.objects.create(
                shipping_line=cls.line, container_size=cls.container, container_type=cls.container,
                valid_from=date(2026, 3, 1), valid_to=date(2026, 6, 30), freight_rate=1000,
                currency=cls.usd, pol=cls.pol, pod=cls.pod, terminal=terminal,
                freight_terms_in_pol=cls.terms[terms_pol], freight_terms_in_pod=cls.terms[terms_pod],
                **kwargs,
            )

        cls.fifo = rate('FI', 'FO')
        cls.fifo_pod = rate('FI', 'FO', terminal=cls.term_pod)
        cls.filo = rate('FI', 'LO')
        cls.lifo_flagged = rate('LI', 'FO', charges_over_rate=True)

    @staticmethod
    def items(calculation):
        return {item['name']: item['amount'] for item in calculation['items']}


class DirectionCalculationTests(DirectionFixtures):
    def test_fifo_pol_side_takes_export_charges(self):
        items = self.items(calculate_freight(self.fifo))
        self.assertEqual(items['THC'], Decimal('100'))
        self.assertEqual(items['Документы'], Decimal('12'))
        self.assertEqual(items['THC'] + items['Документы'] + items['Фрахт'], Decimal('1112'))

    def test_fifo_pod_side_takes_import_charges(self):
        items = self.items(calculate_freight(self.fifo_pod))
        self.assertEqual(items['THC'], Decimal('50'))
        self.assertEqual(items['Документы'], Decimal('30'))

    def test_unmarked_charges_always_participate(self):
        LocalCosts.objects.filter(pk=self.local_pol_export.pk).update(direction=None)
        LocalCostLineCharge.objects.filter(local_cost=self.local_pol_export).update(direction=None)
        items = self.items(calculate_freight(self.fifo))
        self.assertEqual(items['THC'], Decimal('100'))

    def test_lifo_filo_without_flag_does_not_add_charges(self):
        calculation = calculate_freight(self.filo)
        items = self.items(calculation)
        self.assertEqual(list(items), ['Фрахт'])
        self.assertEqual(calculation['total'], Decimal('1000.00'))

    def test_lifo_filo_with_flag_adds_charges(self):
        items = self.items(calculate_freight(self.lifo_flagged))
        self.assertEqual(items['THC'], Decimal('100'))
        self.assertEqual(items['Документы'], Decimal('12'))


class ChargesFlagTests(DirectionFixtures):
    def test_flag_is_visible_checkbox_not_hidden(self):
        from django import forms
        form = FreightRatesForm(instance=self.filo)
        self.assertIn('charges_over_rate', form.fields)
        self.assertNotIsInstance(form.fields['charges_over_rate'].widget, forms.HiddenInput)
        self.assertIn('Прибавлять сборы поверх ставки', str(form))

    def test_flag_saved_through_form(self):
        form = FreightRatesForm(
            data={'valid_from': '2026-03-01', 'valid_to': '2026-06-30',
                  'shipping_line': self.line.pk, 'container_size': self.container.pk,
                  'container_type': self.container.pk, 'container_ownership': '',
                  'freight_rate': '1000', 'currency': self.usd.pk,
                  'pol': self.pol.pk, 'pod': self.pod.pk,
                  'freight_terms_in_pol': self.terms['FI'].pk,
                  'freight_terms_in_pod': self.terms['LO'].pk,
                  'charges_over_rate': '1',
                  'thc_3d_included': ''},
            instance=self.filo,
        )
        self.assertTrue(form.is_valid(), form.errors)
        instance = form.save()
        self.assertIs(instance.charges_over_rate, True)


class DirectionExcelTests(DirectionFixtures):
    def setUp(self):
        user = User.objects.create_user('logist-direction')
        user.groups.add(Group.objects.get(name='logist'))
        self.client.force_login(user)

    def upload(self, kind, row):
        template = self.client.get(reverse(f'rates:{kind}_excel_template'))
        book = load_workbook(BytesIO(template.content))
        book.active.append(row)
        stream = BytesIO()
        book.save(stream)
        from django.core.files.uploadedfile import SimpleUploadedFile
        upload = SimpleUploadedFile('data.xlsx', stream.getvalue())
        return self.client.post(reverse(f'rates:{kind}_excel_import'), {'excel_file': upload})

    def test_localcosts_template_has_direction_last(self):
        template = self.client.get(reverse('rates:localcosts_excel_template'))
        headers = next(load_workbook(BytesIO(template.content)).active.values)
        self.assertEqual(headers[-1], 'Направление')

    def test_localcosts_import_reads_direction(self):
        row = ['01.03.2026', '31.03.2026', 'Линия направления', 'Агент', 'SPB',
               'Терминал POL', 40, 'HC', '', 5, '100', 'USD', 0, 'USD', 'Импорт']
        result = self.upload('localcosts', row).context['result']
        self.assertEqual(result['errors'], [], result)
        self.assertEqual(result['created'], 1, result)
        record = LocalCosts.objects.order_by('-pk').first()
        self.assertEqual(record.direction, 'Импорт')

    def test_localcosts_import_rejects_unknown_direction(self):
        row = ['01.03.2026', '31.03.2026', 'Линия направления', 'Агент', 'SPB',
               'Терминал POL', 40, 'HC', '', 5, '100', 'USD', 0, 'USD', 'Юг']
        result = self.upload('localcosts', row).context['result']
        self.assertTrue(result['errors'], result)

    def test_linecharge_import_reads_direction(self):
        row = [self.local_pol_export.pk, 'Новый сбор', '15', 'USD', 'Экспорт']
        result = self.upload('linecharge', row).context['result']
        self.assertEqual(result['errors'], [], result)
        self.assertEqual(result['created'], 1, result)
        self.assertEqual(LocalCostLineCharge.objects.order_by('-pk').first().direction, 'Экспорт')


class DirectionListTests(DirectionFixtures):
    def setUp(self):
        user = User.objects.create_user('logist-list')
        user.groups.add(Group.objects.get(name='logist'))
        self.client.force_login(user)

    def test_lists_show_direction_column(self):
        for kind in ('localcosts', 'linecharge'):
            with self.subTest(kind=kind):
                response = self.client.get(reverse(f'rates:{kind}_list'))
                self.assertContains(response, 'Направление')

    def test_detail_shows_direction_display(self):
        response = self.client.get(reverse('rates:localcosts_detail', args=[self.local_pol_export.pk]))
        self.assertContains(response, 'Экспорт')

    def test_direction_twins_allowed_by_unique_constraint(self):
        # Один и тот же ключ с направлениями «Экспорт» и «Импорт» сосуществует.
        twins = LocalCosts.objects.filter(
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
            port=self.pol, terminal=self.term_pol, line=self.line, agent=self.agent,
            container_size=self.container, container_type=self.container,
            container_ownership='',
        )
        self.assertEqual(twins.count(), 2)
        self.assertEqual(set(twins.values_list('direction', flat=True)), {'Экспорт', 'Импорт'})
