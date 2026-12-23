from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.core.exceptions import ObjectDoesNotExist
from datetime import date
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.utils.functional import cached_property

class ShippingLines(models.Model):
    """
    Справочник морских линий.
    """
    lines = models.CharField(max_length=255, unique=True, verbose_name="Название линии")
    contract_number = models.CharField(
        max_length=255, blank=True, verbose_name="Номер договора с линией")
    comments = models.TextField("Комментарии", blank=True)

    def __str__(self):
        return self.lines

    class Meta:
        verbose_name = "Морская линия"
        verbose_name_plural = "Морские линии"
        ordering = ['lines']


class Agents(models.Model):
    """
    Справочник агентов морских линий.
    """
    line = models.ForeignKey(
        ShippingLines,
        on_delete=models.CASCADE,
        verbose_name="Морская линия",
        related_name="agents"
    )
    agents = models.CharField(max_length=255, verbose_name="Агент")

    def __str__(self):
        return f"{self.agents} ({self.line.lines})"

    class Meta:
        verbose_name = "Агент"
        verbose_name_plural = "Агенты"
        unique_together = ('line', 'agents')
        ordering = ['agents']  # чтобы не было дублей агента в рамках одной линии


class Ports(models.Model):
    """
    Справочник портов.
    """
    country = models.CharField(max_length=255, verbose_name="Страна")
    sea_ports = models.CharField(max_length=255, verbose_name="Морской порт")

    def __str__(self):
        return f"{self.sea_ports} ({self.country})"

    class Meta:
        verbose_name = "Порт"
        verbose_name_plural = "Порты"
        unique_together = ('country', 'sea_ports')
        ordering = ['sea_ports', 'country']


class Terminals(models.Model):
    """
    Справочник терминалов.
    """
    port = models.ForeignKey(
        Ports,
        on_delete=models.CASCADE,
        verbose_name="Порт",
        related_name="terminals",
        to_field='id'  # связь по первичному ключу, но можно явно указать поле 'sea_ports'? Лучше по id
    )
    terminal = models.CharField(max_length=255, verbose_name="Терминал")
    comments = models.TextField("Комментарии", blank=True)

    def __str__(self):
        return f"{self.terminal} ({self.port.sea_ports})"

    class Meta:
        verbose_name = "Терминал"
        verbose_name_plural = "Терминалы"
        unique_together = ('port', 'terminal')
        ordering = ['terminal']


class ContainerSizesTypes(models.Model):
    """
    Справочник типов и размеров контейнеров.
    """
    size = models.CharField(max_length=50, verbose_name="Размер")
    type = models.CharField(max_length=50, verbose_name="Тип")

    def __str__(self):
        return f"{self.size} / {self.type}"

    class Meta:
        verbose_name = "Типоразмер контейнера"
        verbose_name_plural = "Типоразмеры контейнеров"
        unique_together = ('size', 'type')
        ordering = ['size', 'type']



class Currencies(models.Model):
    """
    Справочник валют.
    """
    currency = models.CharField(max_length=10, unique=True, verbose_name="Валюта")

    def __str__(self):
        return self.currency

    class Meta:
        ordering = ['currency']
        verbose_name = "Валюта"
        verbose_name_plural = "Валюты"


class FreightTerms(models.Model):
    """
    Справочник фрахтовых условий (для POL и POD).
    """
    freight_terms_pol = models.CharField(max_length=100, verbose_name="Фрахтовые условия POL")
    freight_terms_pod = models.CharField(max_length=100, verbose_name="Фрахтовые условия POD")

    def __str__(self):
        return f"POL: {self.freight_terms_pol} | POD: {self.freight_terms_pod}"

    class Meta:
        verbose_name = "Фрахтовое условие"
        verbose_name_plural = "Фрахтовые условия"
        unique_together = ('freight_terms_pol', 'freight_terms_pod')


class LocalCosts(models.Model):
    """
    Локальные сборы морских линий.
    Позволяет задать ставки THC и дополнительные сборы линии (через связанную модель).
    """
    # Даты действия
    valid_from = models.DateField(verbose_name="Дата начала действия")
    valid_to = models.DateField(verbose_name="Дата окончания действия")

    # Связи со справочниками
    port = models.ForeignKey(
        'Ports',
        on_delete=models.CASCADE,
        verbose_name="Порт",
        related_name='local_costs'
    )
    terminal = models.ForeignKey(
        'Terminals',
        on_delete=models.CASCADE,
        verbose_name="Терминал",
        related_name='local_costs'
    )
    line = models.ForeignKey(
        'ShippingLines',
        on_delete=models.CASCADE,
        verbose_name="Линия",
        related_name='local_costs'
    )
    agent = models.ForeignKey(
        'Agents',
        on_delete=models.CASCADE,
        verbose_name="Агент линии",
        related_name='local_costs'
    )

    # Размер и тип контейнера (ссылаются на одну модель ContainerSizesTypes)
    # Важно: в справочнике ContainerSizesTypes каждая запись содержит пару (size, type).
    # Поля ниже позволяют выбрать конкретную запись для размера и для типа отдельно,
    # что даёт гибкость, но требует корректного наполнения справочника.
    container_size = models.ForeignKey(
        'ContainerSizesTypes',
        on_delete=models.PROTECT,
        verbose_name="Размер контейнера",
        related_name='local_costs_as_size',
        limit_choices_to={'size__isnull': False}  # выбираются все записи, отображать можно size
    )
    container_ownership = models.CharField(max_length=50, blank=True, default='', verbose_name='Принадлежность контейнера')
    container_type = models.ForeignKey(
        'ContainerSizesTypes',
        on_delete=models.PROTECT,
        verbose_name="Тип контейнера",
        related_name='local_costs_as_type',
        limit_choices_to={'type__isnull': False}
    )

    # Конвертация в процентах
    conversion = models.DecimalField(
        max_digits=5, decimal_places=2,
        default=0.00,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="Конвертация (%)"
    )

    # THC (погрузка/выгрузка)
    thc = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="THC")
    currency_thc = models.ForeignKey(
        'Currencies',
        on_delete=models.PROTECT,
        verbose_name="Валюта THC",
        related_name='thc_costs'
    )

    # THC 3-й категории
    thc_3d_cat = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="THC 3-й категории")
    currency_thc_3d_cat = models.ForeignKey(
        'Currencies',
        on_delete=models.PROTECT,
        verbose_name="Валюта THC 3-й категории",
        related_name='thc_3d_costs'
    )

    # Направление: сборы бывают импортными и экспортными; пусто — участвуют в обоих.
    direction = models.CharField(
        max_length=10, null=True, blank=True, default='',
        choices=[('Импорт', 'Импорт'), ('Экспорт', 'Экспорт')],
        verbose_name="Направление",
        help_text="Пусто — сбор участвует и в импорте, и в экспорте.",
    )

    class Meta:
        verbose_name = "Локальные сборы линии"
        verbose_name_plural = "Локальные сборы линий"
        unique_together = [
            ['valid_from', 'valid_to', 'port', 'terminal', 'line', 'agent', 'container_size', 'container_type', 'container_ownership', 'direction']
        ]
        indexes = [
            models.Index(fields=['line', 'port', 'valid_from', 'valid_to']),
        ]

    def __str__(self):
        return f"{self.line} | {self.port} | {self.valid_from} - {self.valid_to}"


class LocalCostLineCharge(models.Model):
    """
    Динамические сборы линии, привязанные к конкретной записи LocalCosts.
    Пользователь может добавлять неограниченное количество таких сборов.
    """
    local_cost = models.ForeignKey(
        LocalCosts,
        on_delete=models.CASCADE,
        verbose_name="Локальные сборы",
        related_name='line_charges'
    )
    charge_name = models.CharField(max_length=255, verbose_name="Наименование сбора")
    charge_amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Сбор линии")
    currency = models.ForeignKey(
        'Currencies',
        on_delete=models.PROTECT,
        verbose_name="Валюта сбора",
        related_name='line_charges'
    )
    direction = models.CharField(
        max_length=10, null=True, blank=True, default='',
        choices=[('Импорт', 'Импорт'), ('Экспорт', 'Экспорт')],
        verbose_name="Направление",
        help_text="Пусто — сбор участвует и в импорте, и в экспорте.",
    )

    class Meta:
        verbose_name = "Сбор линии"
        verbose_name_plural = "Сборы линии"
        ordering = ['charge_name']

    def __str__(self):
        return f"{self.charge_name}: {self.charge_amount} {self.currency.currency}"



# class FreightRates(models.Model):
#     """
#     Ставки фрахта (океанского тарифа) с подтягиванием локальных сборов.
#     """
#     valid_from = models.DateField(verbose_name="Дата начала действия")
#     valid_to = models.DateField(verbose_name="Дата окончания действия")
#
#     shipping_line = models.ForeignKey(
#         'ShippingLines',
#         on_delete=models.CASCADE,
#         verbose_name="Морская линия",
#         related_name='freight_rates'
#     )
#
#     # Размер и тип контейнера – ссылаются на конкретную запись справочника,
#     # но для выбора размера и типа отдельно используются разные фильтры.
#     # В админке/формах можно настроить отображение только поля size или type.
#     container_size = models.ForeignKey(
#         'ContainerSizesTypes',
#         on_delete=models.PROTECT,
#         verbose_name="Размер контейнера",
#         related_name='freight_rates_as_size',
#         limit_choices_to={'size__isnull': False}
#     )
#     container_type = models.ForeignKey(
#         'ContainerSizesTypes',
#         on_delete=models.PROTECT,
#         verbose_name="Тип контейнера",
#         related_name='freight_rates_as_type',
#         limit_choices_to={'type__isnull': False}
#     )
#
#     freight_rate = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Ставка фрахта")
#     currency = models.ForeignKey(
#         'Currencies',
#         on_delete=models.PROTECT,
#         verbose_name="Валюта фрахта",
#         related_name='freight_rates'
#     )
#
#     pol = models.ForeignKey(
#         'Ports',
#         on_delete=models.PROTECT,
#         verbose_name="Порт погрузки (POL)",
#         related_name='freight_rates_as_pol'
#     )
#     pod = models.ForeignKey(
#         'Ports',
#         on_delete=models.PROTECT,
#         verbose_name="Порт выгрузки (POD)",
#         related_name='freight_rates_as_pod'
#     )
#
#     # Фрахтовые условия (справочник с одним значением, например FI, FO, LI, LO)
#     freight_terms_in_pol = models.ForeignKey(
#         'FreightTerm',
#         on_delete=models.PROTECT,
#         verbose_name="Условие в POL",
#         related_name='freight_rates_pol'
#     )
#     freight_terms_in_pod = models.ForeignKey(
#         'FreightTerm',
#         on_delete=models.PROTECT,
#         verbose_name="Условие в POD",
#         related_name='freight_rates_pod'
#     )
#
#     # Поле для явного указания терминала (опционально).
#     # Если не заполнено, при поиске локальных сборов будут браться первые доступные для порта.
#     terminal = models.ForeignKey(
#         'Terminals',
#         on_delete=models.SET_NULL,
#         null=True,
#         blank=True,
#         verbose_name="Терминал (опционально)",
#         related_name='freight_rates'
#     )
#
#     # НОВЫЕ ПОЛЯ ДЛЯ DROP-OFF
#     city = models.ForeignKey(
#         'Cities',
#         on_delete=models.SET_NULL,
#         null=True,
#         blank=True,
#         verbose_name="Город доставки (drop-off)",
#         related_name='freight_rates'
#     )
#     include_drop_off = models.BooleanField(
#         default=False,
#         verbose_name="Включить стоимость drop-off в total rate"
#     )
#
#     class Meta:
#         verbose_name = "Ставка фрахта"
#         verbose_name_plural = "Ставки фрахта"
#         unique_together = [
#             ['valid_from', 'valid_to', 'shipping_line', 'container_size', 'container_type',
#              'pol', 'pod', 'freight_terms_in_pol', 'freight_terms_in_pod', 'city', 'agent', 'terminal']
#         ]
#         indexes = [
#             models.Index(fields=['shipping_line', 'pol', 'valid_from', 'valid_to']),
#             models.Index(fields=['city', 'valid_from']),
#         ]
#
#     def __str__(self):
#         return f"{self.shipping_line} | {self.container_size.size}/{self.container_type.type} | {self.pol.sea_ports} -> {self.pod.sea_ports} | {self.valid_from} - {self.valid_to}"
#         if self.city:
#             base += f" | drop-off: {self.city.name}"
#         return base
#
#     def _get_local_costs(self):
#         """
#         Находит подходящую запись LocalCosts по:
#         - линии,
#         - порту (используется POL, т.к. локальные сборы обычно привязаны к порту погрузки),
#         - размеру и типу контейнера,
#         - дате (используем valid_from текущей ставки, она должна попадать в интервал LocalCosts),
#         - терминалу (если не задан явно, берём первый доступный терминал для порта).
#         Возвращает объект LocalCosts или None.
#         """
#         # Определяем терминал: если не задан, берём любой терминал для порта POL
#         terminal_qs = self.terminal
#         if terminal_qs is None:
#             terminals = Terminals.objects.filter(port=self.pol)
#             if not terminals.exists():
#                 return None
#             terminal_obj = terminals.first()
#         else:
#             terminal_obj = self.terminal
#
#         # Период действия локальных сборов должен покрывать valid_from ставки фрахта
#         local = LocalCosts.objects.filter(
#             line=self.shipping_line,
#             port=self.pol,
#             terminal=terminal_obj,
#             container_size=self.container_size,
#             container_type=self.container_type,
#             valid_from__lte=self.valid_from,
#             valid_to__gte=self.valid_from
#         ).first()
#         return local
#
#     @property
#     def thc(self):
#         """THC из подходящих локальных сборов (или 0)."""
#         local = self._get_local_costs()
#         return local.thc if local else 0
#
#     @property
#     def thc_currency(self):
#         local = self._get_local_costs()
#         return local.currency_thc if local else None
#
#     @property
#     def thc_3d_cat(self):
#         local = self._get_local_costs()
#         return local.thc_3d_cat if local else 0
#
#     @property
#     def thc_3d_cat_currency(self):
#         local = self._get_local_costs()
#         return local.currency_thc_3d_cat if local else None
#
#     @property
#     def line_fee(self):
#         """Сумма всех динамических сборов линии (LocalCostLineCharge) для данной записи LocalCosts."""
#         local = self._get_local_costs()
#         if local:
#             # Суммируем все дополнительные сборы линии, привязанные к этой записи LocalCosts
#             total_fee = local.line_charges.aggregate(total=models.Sum('charge_amount'))['total'] or 0
#             return total_fee
#         return 0
#
#     @property
#     def line_fee_currency(self):
#         """Валюта первого динамического сбора (упрощённо – можно вернуть любую, обычно одинакова для всех)."""
#         local = self._get_local_costs()
#         if local:
#             first_charge = local.line_charges.first()
#             return first_charge.currency if first_charge else None
#         return None
#
#     @property
#     def conversion(self):
#         local = self._get_local_costs()
#         return local.conversion if local else 0
#
#     @property
#     def drop_off_cost(self):
#         """
#         Возвращает стоимость drop-off для текущей ставки (если город выбран).
#         Ищет запись в DropOff по:
#         - линии (shipping_line)
#         - городу (city)
#         - размеру/типу контейнера
#         - периоду действия, покрывающему valid_from ставки
#         Если ничего не найдено – возвращает 0.
#         """
#         if not self.city:
#             return Decimal('0.00')
#         try:
#             drop_off = DropOff.objects.get(
#                 line=self.shipping_line,
#                 city=self.city,
#                 container_size=self.container_size,
#                 container_type=self.container_type,
#                 valid_from__lte=self.valid_from,
#                 valid_to__gte=self.valid_from
#             )
#             return drop_off.drop_off_cost
#         except DropOff.DoesNotExist:
#             return Decimal('0.00')

    # @property
    # def total_rate(self):
    #     """
    #     Вычисляет total_rate по правилам, используя значения из локальных сборов.
    #     Формулы (все значения – в одной валюте, предполагается, что THC и line_fee уже сконвертированы
    #     в валюту фрахта, либо расчёт производится в базовой валюте; здесь просто складываем числа):
    #     - (FI, FO) : freight_rate + freight_rate*conversion + THC + line_fee
    #     - (FI, LO) : freight_rate + freight_rate*conversion + line_fee
    #     - (LI, FO) : freight_rate + freight_rate*conversion + THC + line_fee
    #     - (LI, LO) : freight_rate + freight_rate*conversion + line_fee
    #     """
    #     # Получаем коды условий (предполагается, что модель FreightTerm имеет поле code)
    #     pol_term = self.freight_terms_in_pol.code if self.freight_terms_in_pol else ''
    #     pod_term = self.freight_terms_in_pod.code if self.freight_terms_in_pod else ''
    #
    #     base = self.freight_rate
    #     conv = self.conversion
    #     thc_val = self.thc
    #     fee = self.line_fee
    #
    #     # freight_rate * conversion – это комиссия/маржа, добавляемая к фрахту
    #     if pol_term == 'FI' and pod_term == 'FO':
    #         return base + base * conv / 100 + thc_val + fee
    #     elif pol_term == 'FI' and pod_term == 'LO':
    #         return base + base * conv / 100 + fee
    #     elif pol_term == 'LI' and pod_term == 'FO':
    #         return base + base * conv / 100 + thc_val + fee
    #     elif pol_term == 'LI' and pod_term == 'LO':
    #         return base + base * conv / 100 + fee
    #     else:
    #         # Если условия не распознаны – возвращаем базовый фрахт с конвертацией
    #         return base + base * conv / 100 + thc_val + fee

    # @property
    # def total_rate(self):
        """
        Вычисляет total_rate по ранее заданным формулам с учётом условий FI/FO/LI/LO,
        а также добавляет стоимость drop-off, если:
        - city задан
        - include_drop_off = True
        """
        # Базовые компоненты
        # base = self.freight_rate
        # conv = self.conversion  # уже в процентах, из LocalCosts
        # thc_val = self.thc
        # fee = self.line_fee
        # pol_term = self.freight_terms_in_pol.code if self.freight_terms_in_pol else ''
        # pod_term = self.freight_terms_in_pod.code if self.freight_terms_in_pod else ''
        #
        # # Расчёт в зависимости от условий
        # if pol_term == 'FI' and pod_term == 'FO':
        #     subtotal = base + base * conv / 100 + thc_val + fee
        # elif pol_term == 'FI' and pod_term == 'LO':
        #     subtotal = base + base * conv / 100 + fee
        # elif pol_term == 'LI' and pod_term == 'FO':
        #     subtotal = base + base * conv / 100 + thc_val + fee
        # elif pol_term == 'LI' and pod_term == 'LO':
        #     subtotal = base + base * conv / 100 + fee
        # else:
        #     # На случай неизвестных условий – включаем все компоненты как при FI/FO
        #     subtotal = base + base * conv / 100 + thc_val + fee
        #
        # # Добавление drop-off, если включено и город выбран
        # if self.include_drop_off and self.city:
        #     subtotal += self.drop_off_cost
        #
        # return subtotal
class FreightRates(models.Model):
    """
    Ставки фрахта (океанского тарифа) с возможностью учёта локальных сборов,
    стоимости доставки (drop-off) и дополнительных пользовательских полей.
    """

    # -------- Даты действия --------
    valid_from = models.DateField(verbose_name="Дата начала действия")
    valid_to = models.DateField(verbose_name="Дата окончания действия")

    # -------- Связи со справочниками --------
    shipping_line = models.ForeignKey(
        'ShippingLines',
        on_delete=models.CASCADE,
        verbose_name="Морская линия",
        related_name='freight_rates'
    )

    container_size = models.ForeignKey(
        'ContainerSizesTypes',
        on_delete=models.PROTECT,
        verbose_name="Размер контейнера",
        related_name='freight_rates_as_size',
        limit_choices_to={'size__isnull': False}
    )
    container_ownership = models.CharField(max_length=50, blank=True, default='', verbose_name='Принадлежность контейнера')
    container_type = models.ForeignKey(
        'ContainerSizesTypes',
        on_delete=models.PROTECT,
        verbose_name="Тип контейнера",
        related_name='freight_rates_as_type',
        limit_choices_to={'type__isnull': False}
    )

    freight_rate = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Ставка фрахта")
    currency = models.ForeignKey(
        'Currencies',
        on_delete=models.PROTECT,
        verbose_name="Валюта фрахта",
        related_name='freight_rates'
    )

    pol = models.ForeignKey(
        'Ports',
        on_delete=models.PROTECT,
        verbose_name="Порт погрузки (POL)",
        related_name='freight_rates_as_pol'
    )
    pod = models.ForeignKey(
        'Ports',
        on_delete=models.PROTECT,
        verbose_name="Порт выгрузки (POD)",
        related_name='freight_rates_as_pod'
    )

    freight_terms_in_pol = models.ForeignKey(
        'FreightTerm',
        on_delete=models.PROTECT,
        verbose_name="Условие в POL",
        related_name='freight_rates_pol'
    )
    freight_terms_in_pod = models.ForeignKey(
        'FreightTerm',
        on_delete=models.PROTECT,
        verbose_name="Условие в POD",
        related_name='freight_rates_pod'
    )

    terminal = models.ForeignKey(
        'Terminals',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="Терминал (опционально)",
        related_name='freight_rates'
    )

    agent = models.ForeignKey(
        'Agents', on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='Агент линии', related_name='freight_rates'
    )

    # -------- Поля для drop-off --------
    city = models.ForeignKey(
        'Cities',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="Город drop off",
        related_name='freight_rates'
    )
    drop_off_included = models.BooleanField(
        default=False,
        verbose_name="Ставка уже включает стоимость drop-off"
    )
    pick_up = models.ForeignKey(
        'PickUp', on_delete=models.PROTECT, null=True, blank=True,
        verbose_name="Pick-up", related_name='freight_rates',
        help_text="Тариф pick-up (раздел «Pick-up»), относящийся к этой ставке.",
    )
    pick_up_included = models.BooleanField(
        default=False,
        verbose_name="Ставка уже включает стоимость pick up"
    )

    # -------- Дополнительные текстовые поля --------
    special_rate_note = models.TextField(
        blank=True,
        null=True,
        verbose_name="Специальная ставка (примечание)"
    )
    comments = models.TextField(
        blank=True,
        null=True,
        verbose_name="Комментарии"
    )
    from_forwarder = models.CharField(
        max_length=255, blank=True, default='',
        verbose_name="От агента/экспедитора",
        help_text="Необязательно. Напишите, от кого получена ставка (например, «от экспедитора»), чтобы различать прямые и экспедиторские ставки на одном маршруте.",
    )
    thc_3d_included = models.BooleanField(
        default=False,
        verbose_name="Включить THC 3-й категории в общую ставку",
    )

    # -------- Внешний API --------
    api_shared = models.BooleanField(
        default=False,
        verbose_name="Доступен во внешнем API",
        help_text="Если включено, ставка отдаётся внешнему API (калькулятор партнёра) по секретному токену. По умолчанию скрыта.",
    )
    commerce_hidden = models.BooleanField(
        default=False,
        blank=True,
        verbose_name="Скрыт от commerce",
        help_text="Если включено, запись не видна пользователям с ролью commerce (в приложении).",
    )
    charges_over_rate = models.BooleanField(
        null=True, blank=True,
        verbose_name="Прибавлять сборы поверх ставки",
        help_text="Для условий LIFO/FILO: прибавлять найденные локальные и доп. сборы к расчёту "
                  "(для FIFO прибавляется всегда).",
    )

    # -------- Meta --------
    class Meta:
        verbose_name = "Ставка фрахта"
        verbose_name_plural = "Ставки фрахта"
        unique_together = [
            ['valid_from', 'valid_to', 'shipping_line', 'container_size', 'container_type',
             'pol', 'pod', 'freight_terms_in_pol', 'freight_terms_in_pod', 'city', 'agent', 'terminal',
             'container_ownership', 'from_forwarder', 'pick_up']
        ]
        indexes = [
            models.Index(fields=['shipping_line', 'pol', 'valid_from', 'valid_to']),
            models.Index(fields=['city', 'valid_from']),
        ]

    def __str__(self):
        base = (f"{self.shipping_line} | {self.container_size.size}/{self.container_type.type} | "
                f"{self.pol.sea_ports}->{self.pod.sea_ports} | {self.valid_from} - {self.valid_to}")
        if self.city:
            base += f" | drop-off: {self.city.name}"
        if self.special_rate_note:
            base += f" [СПЕЦ: {self.special_rate_note[:20]}{'...' if len(self.special_rate_note) > 20 else ''}]"
        return base

    def _get_local_costs(self):
        """Совместимость: первая подходящая запись; расчёт использует все записи."""
        terminal_port_id = self.terminal.port_id if self.terminal_id else self.pol_id
        if terminal_port_id not in (self.pol_id, self.pod_id):
            return None
        qs = LocalCosts.objects.filter(
            line_id=self.shipping_line_id, port_id=terminal_port_id,
            container_size__size__iexact=self.container_size.size,
            container_type__type__iexact=self.container_type.type,
            container_ownership__iexact=self.container_ownership,
            valid_from__lte=self.valid_from, valid_to__gte=self.valid_from,
        ).order_by('pk')
        if self.agent_id:
            qs = qs.filter(agent_id=self.agent_id)
        if self.terminal_id:
            qs = qs.filter(terminal_id=self.terminal_id)
        return qs.first()

    def _calculation_sum(self, kind):
        return sum((item['amount'] for item in self.calculation['items'] if item['kind'] == kind), Decimal('0'))

    @property
    def thc(self):
        return self._calculation_sum('thc')

    @property
    def thc_currency(self):
        return self.currency if any(i['kind'] == 'thc' for i in self.calculation['items']) else None

    @property
    def line_fee(self):
        return self._calculation_sum('line_charge')

    @property
    def line_fee_currency(self):
        return self.currency if any(i['kind'] == 'line_charge' for i in self.calculation['items']) else None

    @property
    def conversion(self):
        return self.calculation['conversion_percent']

    @property
    def drop_off_cost(self):
        return self._calculation_sum('drop_off')

    @property
    def thc_3d_cat(self):
        # Справочное значение; в итог оно попадает только по флагу «включить в общую ставку».
        local = self._get_local_costs()
        return local.thc_3d_cat if local else Decimal('0.00')

    @property
    def thc_3d_cat_currency(self):
        local = self._get_local_costs()
        return local.currency_thc_3d_cat if local else None

    @cached_property
    def calculation(self):
        from .calculations import calculate_freight
        return calculate_freight(self)

    @property
    def total_rate(self):
        """Частичный итог, если в расчёте есть предупреждения; см. calculation."""
        return self.calculation['total']

    # -------- Валидация --------
    def clean(self):
        if self.drop_off_included and not self.city:
            raise ValidationError(
                'Если ставка уже включает drop-off, необходимо указать город доставки.'
            )

# Дополнительная модель – справочник фрахтовых условий (одно значение)
class FreightTerm(models.Model):
    """
    Справочник возможных условий фрахта: FI, FO, LI, LO и т.д.
    """
    code = models.CharField(max_length=10, unique=True, verbose_name="Код условия")
    description = models.CharField(max_length=100, blank=True, verbose_name="Описание")

    def __str__(self):
        return self.code

    class Meta:
        verbose_name = "Фрахтовое условие"
        verbose_name_plural = "Фрахтовые условия"
        ordering = ['code']


class Cities(models.Model):
    """
    Справочник городов.
    """
    name = models.CharField(max_length=255, unique=True, verbose_name="Название города")

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "Город"
        verbose_name_plural = "Города"
        ordering = ['name']


class RailStations(models.Model):
    """
    Справочник железнодорожных станций, привязанных к городам.
    """
    city = models.ForeignKey(
        Cities,
        on_delete=models.CASCADE,
        verbose_name="Город",
        related_name='rail_stations'
    )
    station = models.CharField(max_length=255, verbose_name="Название станции")
    comments = models.TextField("Комментарии", blank=True)
    raskreditaciya = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        verbose_name="Раскредитация")
    raskreditaciya_currency = models.ForeignKey(
        'Currencies', on_delete=models.PROTECT, null=True, blank=True,
        related_name='railstations_raskreditaciya',
        verbose_name="Валюта раскредитации")

    def __str__(self):
        return f"{self.station} ({self.city.name})"

    class Meta:
        verbose_name = "Железнодорожная станция"
        verbose_name_plural = "Железнодорожные станции"
        unique_together = ('city', 'station')  # в одном городе не должно быть станций с одинаковым названием
        ordering = ['city__name', 'station']


class StorageDemurrage(models.Model):
    """
    Прогрессивные ставки хранения и demurrage: строки-интервалы по суткам.
    Тип определяется объектом: линия — demurrage/detention, терминал и станция — хранение.
    Несколько строк с разными интервалами образуют прогрессивную сетку
    (например: 0–10 сут — 20 $, 10–20 сут — 40 $, свыше 20 сут — 50 $).
    """
    DIRECTION_CHOICES = [('Импорт', 'Импорт'), ('Экспорт', 'Экспорт')]

    line = models.ForeignKey(
        'ShippingLines', on_delete=models.CASCADE, null=True, blank=True,
        related_name='storage_tiers', verbose_name="Морская линия (demurrage)")
    terminal = models.ForeignKey(
        'Terminals', on_delete=models.CASCADE, null=True, blank=True,
        related_name='storage_tiers', verbose_name="Терминал (хранение)")
    station = models.ForeignKey(
        'RailStations', on_delete=models.CASCADE, null=True, blank=True,
        related_name='storage_tiers', verbose_name="Станция (хранение)")
    container_size = models.ForeignKey(
        'ContainerSizesTypes', on_delete=models.PROTECT, null=True, blank=True,
        related_name='storage_tiers', verbose_name="Размер контейнера",
        help_text="Пусто — все размеры.",
    )
    direction = models.CharField(
        max_length=10, null=True, blank=True, default='',
        choices=DIRECTION_CHOICES, verbose_name="Направление",
        help_text="Пусто — ставка действует и в импорте, и в экспорте.",
    )
    days_from = models.PositiveIntegerField(verbose_name="Интервал от, сут")
    days_to = models.PositiveIntegerField(
        null=True, blank=True, verbose_name="Интервал до, сут",
        help_text="Пусто — без верхней границы (например: свыше 20 сут).",
    )
    rate_per_day = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Ставка за сутки")
    currency = models.ForeignKey(
        'Currencies', on_delete=models.PROTECT,
        related_name='storage_tiers', verbose_name="Валюта ставки")
    comments = models.TextField("Комментарии", blank=True)

    class Meta:
        verbose_name = "Хранение и demurrage"
        verbose_name_plural = "Хранение и demurrage"
        ordering = ['days_from', 'pk']

    def clean(self):
        super().clean()
        chosen = [name for name in ('line', 'terminal', 'station') if getattr(self, f'{name}_id')]
        if len(chosen) != 1:
            raise ValidationError('Укажите ровно одно: морскую линию, терминал или станцию.')
        if self.days_from is not None and self.days_to is not None and self.days_to <= self.days_from:
            raise ValidationError('«Интервал до» должен быть больше «Интервал от».')

    @property
    def target(self):
        return self.line or self.terminal or self.station

    @property
    def kind(self):
        return 'Demurrage/detention' if self.line_id else 'Хранение'

    @property
    def period_display(self):
        return f'{self.days_from}–{self.days_to}' if self.days_to is not None else f'свыше {self.days_from}'

    def __str__(self):
        return f'{self.kind} {self.target} · {self.period_display} сут · {self.rate_per_day} {self.currency}'


class DropOff(models.Model):
    """
    Стоимость доставки (drop-off) для комбинации линия, город, размер/тип контейнера.
    """
    line = models.ForeignKey(
        'ShippingLines',
        on_delete=models.CASCADE,
        verbose_name="Линия",
        related_name='drop_off_rates'
    )
    city = models.ForeignKey(
        Cities,
        on_delete=models.CASCADE,
        verbose_name="Город",
        related_name='drop_off_rates'
    )
    container_size = models.ForeignKey(
        'ContainerSizesTypes',
        on_delete=models.PROTECT,
        verbose_name="Размер контейнера",
        related_name='drop_off_as_size',
        limit_choices_to={'size__isnull': False}
    )
    container_ownership = models.CharField(max_length=50, blank=True, default='', verbose_name='Принадлежность контейнера')
    container_type = models.ForeignKey(
        'ContainerSizesTypes',
        on_delete=models.PROTECT,
        verbose_name="Тип контейнера",
        related_name='drop_off_as_type',
        limit_choices_to={'type__isnull': False}
    )
    drop_off_cost = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Стоимость drop-off")
    currency = models.ForeignKey(
        'Currencies', on_delete=models.PROTECT, null=True,
        verbose_name='Валюта Drop-off', related_name='drop_off_rates'
    )
    valid_from = models.DateField(verbose_name="Дата начала действия")
    valid_to = models.DateField(verbose_name="Дата окончания действия")

    def __str__(self):
        return (f"{self.line.lines} | {self.city.name} | "
                f"{self.container_size.size}/{self.container_type.type} | "
                f"{self.valid_from} - {self.valid_to}")

    class Meta:
        verbose_name = "Стоимость доставки (drop-off)"
        verbose_name_plural = "Стоимости доставки (drop-off)"
        unique_together = [
            ['line', 'city', 'container_size', 'container_type', 'valid_from', 'valid_to', 'container_ownership']
        ]
        indexes = [
            models.Index(fields=['line', 'city', 'valid_from', 'valid_to']),
            models.Index(fields=['city', 'valid_from']),
        ]
        ordering = ['line__lines', 'city__name', 'valid_from']


class PickUp(models.Model):
    """
    Стоимость забора (pick-up) для комбинации линия, город, размер/тип контейнера.
    """
    line = models.ForeignKey(
        'ShippingLines',
        on_delete=models.CASCADE,
        verbose_name="Линия",
        related_name='pick_up_rates'
    )
    city = models.ForeignKey(
        Cities,
        on_delete=models.CASCADE,
        verbose_name="Город",
        related_name='pick_up_rates'
    )
    container_size = models.ForeignKey(
        'ContainerSizesTypes',
        on_delete=models.PROTECT,
        verbose_name="Размер контейнера",
        related_name='pick_up_as_size',
        limit_choices_to={'size__isnull': False}
    )
    container_ownership = models.CharField(max_length=50, blank=True, default='', verbose_name='Принадлежность контейнера')
    container_type = models.ForeignKey(
        'ContainerSizesTypes',
        on_delete=models.PROTECT,
        verbose_name="Тип контейнера",
        related_name='pick_up_as_type',
        limit_choices_to={'type__isnull': False}
    )
    pick_up_cost = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Стоимость pick-up")
    currency = models.ForeignKey(
        'Currencies',
        on_delete=models.PROTECT, null=True,
        verbose_name="Валюта Pick-up", related_name='pick_up_rates'
    )
    valid_from = models.DateField(verbose_name="Дата начала действия")
    valid_to = models.DateField(verbose_name="Дата окончания действия")

    def __str__(self):
        return (f"{self.line.lines} | {self.city.name} | "
                f"{self.container_size.size}/{self.container_type.type} | "
                f"{self.valid_from} - {self.valid_to}")

    class Meta:
        verbose_name = "Стоимость забора (pick-up)"
        verbose_name_plural = "Стоимости забора (pick-up)"
        unique_together = [
            ['line', 'city', 'container_size', 'container_type', 'valid_from', 'valid_to', 'container_ownership']
        ]
        indexes = [
            models.Index(fields=['line', 'city', 'valid_from', 'valid_to']),
            models.Index(fields=['city', 'valid_from']),
        ]
        ordering = ['line__lines', 'city__name', 'valid_from']


class Operator(models.Model):
    """
    Справочник операторов железнодорожных перевозок.
    """
    name = models.CharField(max_length=255, unique=True, verbose_name="Название оператора")

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "Оператор"
        verbose_name_plural = "Операторы"
        ordering = ['name']

class RailTariffImport(models.Model):
    """
    Железнодорожный тариф для импортных перевозок (порт отправления → город назначения).
    """
    WEIGHT_CHOICES = (
        ('up_to_24t', 'до 24 т'),
        ('over_24t', 'свыше 24 т'),
    )

    operator = models.ForeignKey(
        Operator,
        on_delete=models.PROTECT,
        verbose_name="Оператор",
        related_name='import_tariffs'
    )
    port = models.ForeignKey(
        'Ports',
        on_delete=models.PROTECT,
        verbose_name="Порт отправления",
        related_name='import_rail_tariffs'
    )
    # Existing rates have no known terminal; forms require one on the next save.
    terminal = models.ForeignKey(
        Terminals, on_delete=models.PROTECT, null=True,
        verbose_name='Терминал отправления', related_name='import_rail_tariffs',
    )
    city = models.ForeignKey(
        'Cities',
        on_delete=models.PROTECT,
        verbose_name="Город назначения",
        related_name='import_rail_tariffs'
    )
    station = models.ForeignKey(
        'RailStations',
        on_delete=models.PROTECT,
        verbose_name="Станция назначения",
        related_name='import_rail_tariffs'
    )
    container_size = models.ForeignKey(
        'ContainerSizesTypes',
        on_delete=models.PROTECT,
        verbose_name="Размер контейнера",
        related_name='import_tariffs_as_size',
        limit_choices_to={'size__isnull': False}
    )
    container_ownership = models.CharField(max_length=50, blank=True, default='', verbose_name='Принадлежность контейнера')
    container_type = models.ForeignKey(
        'ContainerSizesTypes',
        on_delete=models.PROTECT,
        verbose_name="Тип контейнера",
        related_name='import_tariffs_as_type',
        limit_choices_to={'type__isnull': False}
    )
    weight_choice = models.CharField(
        max_length=20,
        choices=WEIGHT_CHOICES,
        verbose_name="Вес"
    )
    rate = models.DecimalField(
        max_digits=12, decimal_places=2,
        verbose_name="Ставка перевозки"
    )
    rate_currency = models.ForeignKey(
        'Currencies',
        on_delete=models.PROTECT,
        verbose_name="Валюта ставки",
        related_name='import_rail_rates'
    )
    security_cost = models.DecimalField(
        max_digits=12, decimal_places=2,
        verbose_name="Стоимость охраны"
    )
    security_currency = models.ForeignKey(
        'Currencies',
        on_delete=models.PROTECT,
        verbose_name="Валюта стоимости охраны",
        related_name='import_rail_security'
    )
    valid_from = models.DateField(verbose_name="Дата начала действия")
    valid_to = models.DateField(verbose_name="Дата окончания действия")

    def clean(self):
        super().clean()
        if self.terminal_id and self.port_id and self.terminal.port_id != self.port_id:
            raise ValidationError({'terminal': 'Терминал не относится к порту отправления.'})

    api_shared = models.BooleanField(
        default=False,
        blank=True,
        verbose_name="Доступен во внешнем API",
        help_text="Если включено, запись отдаётся внешнему API по секретному токену. По умолчанию скрыта.",
    )
    commerce_hidden = models.BooleanField(
        default=False,
        blank=True,
        verbose_name="Скрыт от commerce",
        help_text="Если включено, запись не видна пользователям с ролью commerce (в приложении).",
    )

    comments = models.TextField('Комментарии', blank=True)

    class Meta:
        verbose_name = "Ж/Д тариф (импорт)"
        verbose_name_plural = "Ж/Д тарифы (импорт)"
        unique_together = [
            ['operator', 'port', 'terminal', 'city', 'station', 'container_size', 'container_type',
             'weight_choice', 'valid_from', 'valid_to', 'container_ownership']
        ]
        indexes = [
            models.Index(fields=['port', 'city', 'valid_from', 'valid_to']),
            models.Index(fields=['operator', 'valid_from']),
        ]
        ordering = ['operator__name', 'port__sea_ports', 'city__name']

    def __str__(self):
        return (f"{self.operator.name} | {self.terminal or self.port.sea_ports} → {self.city.name} "
                f"| {self.container_size.size}/{self.container_type.type} | {self.valid_from} - {self.valid_to}")

class RailTariffExport(models.Model):
    """
    Железнодорожный тариф для экспортных перевозок (город отправления → порт назначения).
    """
    WEIGHT_CHOICES = (
        ('up_to_24t', 'до 24 т'),
        ('over_24t', 'свыше 24 т'),
    )

    operator = models.ForeignKey(
        Operator,
        on_delete=models.PROTECT,
        verbose_name="Оператор",
        related_name='export_tariffs'
    )
    city = models.ForeignKey(
        'Cities',
        on_delete=models.PROTECT,
        verbose_name="Город отправления",
        related_name='export_rail_tariffs'
    )
    station = models.ForeignKey(
        'RailStations',
        on_delete=models.PROTECT,
        verbose_name="Станция отправления",
        related_name='export_rail_tariffs'
    )
    port = models.ForeignKey(
        'Ports',
        on_delete=models.PROTECT,
        verbose_name="Порт назначения",
        related_name='export_rail_tariffs'
    )
    container_size = models.ForeignKey(
        'ContainerSizesTypes',
        on_delete=models.PROTECT,
        verbose_name="Размер контейнера",
        related_name='export_tariffs_as_size',
        limit_choices_to={'size__isnull': False}
    )
    container_ownership = models.CharField(max_length=50, blank=True, default='', verbose_name='Принадлежность контейнера')
    container_type = models.ForeignKey(
        'ContainerSizesTypes',
        on_delete=models.PROTECT,
        verbose_name="Тип контейнера",
        related_name='export_tariffs_as_type',
        limit_choices_to={'type__isnull': False}
    )
    weight_choice = models.CharField(
        max_length=20,
        choices=WEIGHT_CHOICES,
        verbose_name="Вес"
    )
    rate = models.DecimalField(
        max_digits=12, decimal_places=2,
        verbose_name="Ставка перевозки"
    )
    rate_currency = models.ForeignKey(
        'Currencies',
        on_delete=models.PROTECT,
        verbose_name="Валюта ставки",
        related_name='export_rail_rates'
    )
    security_cost = models.DecimalField(
        max_digits=12, decimal_places=2,
        verbose_name="Стоимость охраны"
    )
    security_currency = models.ForeignKey(
        'Currencies',
        on_delete=models.PROTECT,
        verbose_name="Валюта стоимости охраны",
        related_name='export_rail_security'
    )
    valid_from = models.DateField(verbose_name="Дата начала действия")
    valid_to = models.DateField(verbose_name="Дата окончания действия")

    api_shared = models.BooleanField(
        default=False,
        blank=True,
        verbose_name="Доступен во внешнем API",
        help_text="Если включено, запись отдаётся внешнему API по секретному токену. По умолчанию скрыта.",
    )
    commerce_hidden = models.BooleanField(
        default=False,
        blank=True,
        verbose_name="Скрыт от commerce",
        help_text="Если включено, запись не видна пользователям с ролью commerce (в приложении).",
    )

    comments = models.TextField('Комментарии', blank=True)

    class Meta:
        verbose_name = "Ж/Д тариф (экспорт)"
        verbose_name_plural = "Ж/Д тарифы (экспорт)"
        unique_together = [
            ['operator', 'city', 'station', 'port', 'container_size', 'container_type',
             'weight_choice', 'valid_from', 'valid_to', 'container_ownership']
        ]
        indexes = [
            models.Index(fields=['port', 'city', 'valid_from', 'valid_to']),
            models.Index(fields=['operator', 'valid_from']),
        ]
        ordering = ['operator__name', 'city__name', 'port__sea_ports']

    def __str__(self):
        return (f"{self.operator.name} | {self.city.name} → {self.port.sea_ports} "
                f"| {self.container_size.size}/{self.container_type.type} | {self.valid_from} - {self.valid_to}")

class ExchangeRate(models.Model):
    """Сколько единиц валюты to_currency стоит одна единица from_currency."""
    from_currency = models.ForeignKey('Currencies', on_delete=models.PROTECT,
                                      related_name='exchange_rates_from', verbose_name='Из валюты')
    to_currency = models.ForeignKey('Currencies', on_delete=models.PROTECT,
                                    related_name='exchange_rates_to', verbose_name='В валюту')
    effective_date = models.DateField(verbose_name='Дата начала действия курса')
    rate = models.DecimalField(max_digits=20, decimal_places=8,
                               validators=[MinValueValidator(Decimal('0.00000001'))],
                               verbose_name='Курс за 1 единицу исходной валюты')

    class Meta:
        verbose_name = 'Курс валюты'
        verbose_name_plural = 'Курсы валют'
        ordering = ['-effective_date', 'from_currency__currency', 'to_currency__currency']
        unique_together = [('from_currency', 'to_currency', 'effective_date')]

    def clean(self):
        super().clean()
        if self.from_currency_id and self.from_currency_id == self.to_currency_id:
            raise ValidationError('Исходная и целевая валюты должны различаться.')

    def __str__(self):
        return f"1 {self.from_currency} = {self.rate} {self.to_currency} ({self.effective_date})"


class VesselSchedule(models.Model):
    class Availability(models.IntegerChoices):
        # Preserve the existing BooleanField values (1/0) when upgrading SQLite.
        YES = 1, 'Да'
        NO = 0, 'Нет'
        UNDER_100 = 100, 'Меньше 100'
        UNDER_50 = 50, 'Меньше 50'
        UNDER_20 = 20, 'Меньше 20'

    line = models.ForeignKey(ShippingLines, on_delete=models.PROTECT, verbose_name='Линия')
    vessel = models.CharField(max_length=255, verbose_name='Судно')
    space_available = models.PositiveSmallIntegerField('Наличие мест', choices=Availability.choices)
    containers_available = models.PositiveSmallIntegerField('Наличие контейнеров', choices=Availability.choices)
    pol = models.ForeignKey(Ports, on_delete=models.PROTECT, related_name='departures', verbose_name='Порт отправления (POL)')
    departure_terminal = models.ForeignKey(
        Terminals, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='departures', verbose_name='Терминал отправления',
    )
    cut_off = models.DateField('Дата cut-off')
    etd = models.DateField('Дата выхода (ETD)')
    pod = models.ForeignKey(Ports, on_delete=models.PROTECT, related_name='arrivals', verbose_name='Порт назначения (POD)')
    arrival_terminal = models.ForeignKey(
        Terminals, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='arrivals', verbose_name='Терминал прибытия',
    )
    eta = models.DateField('Дата прихода (ETA)')
    comments = models.TextField('Комментарии', blank=True)

    api_shared = models.BooleanField(
        default=False,
        blank=True,
        verbose_name="Доступен во внешнем API",
        help_text="Если включено, запись отдаётся внешнему API по секретному токену. По умолчанию скрыта.",
    )
    commerce_hidden = models.BooleanField(
        default=False,
        blank=True,
        verbose_name="Скрыт от commerce",
        help_text="Если включено, запись не видна пользователям с ролью commerce (в приложении).",
    )

    class Meta:
        verbose_name = 'Судозаход'
        verbose_name_plural = 'Расписание судозаходов'
        ordering = ['etd', 'pk']
        constraints = [
            models.UniqueConstraint(fields=['line', 'vessel', 'pol', 'pod', 'etd'], name='unique_vessel_departure'),
            models.CheckConstraint(condition=models.Q(cut_off__lte=models.F('etd')), name='cut_off_before_departure'),
            models.CheckConstraint(condition=models.Q(etd__lte=models.F('eta')), name='departure_before_arrival'),
        ]
        indexes = [models.Index(fields=['pol', 'etd'])]

    def clean(self):
        super().clean()
        errors = {}
        if self.departure_terminal_id and self.pol_id and self.departure_terminal.port_id != self.pol_id:
            errors['departure_terminal'] = 'Терминал отправления не относится к POL.'
        if self.arrival_terminal_id and self.pod_id and self.arrival_terminal.port_id != self.pod_id:
            errors['arrival_terminal'] = 'Терминал прибытия не относится к POD.'
        if self.cut_off and self.etd and self.cut_off > self.etd:
            errors['cut_off'] = 'Cut-off не может быть позже выхода судна.'
        if self.etd and self.eta and self.etd > self.eta:
            errors['eta'] = 'Приход не может быть раньше выхода судна.'
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f'{self.line} · {self.vessel} · {self.pol} → {self.pod} · {self.etd:%d.%m.%Y}'


class ContainerOwner(models.Model):
    """Справочник владельцев контейнеров (аналогично операторам Ж/Д)."""
    name = models.CharField(max_length=255, unique=True, verbose_name='Название владельца')

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = 'Владелец контейнера'
        verbose_name_plural = 'Владельцы контейнеров'
        ordering = ['name']


class ContainerRelease(models.Model):
    """Ставка выдачи контейнера: место выдачи → место сдачи."""
    owner = models.ForeignKey(
        ContainerOwner, on_delete=models.PROTECT,
        verbose_name='Владелец контейнеров', related_name='container_releases',
    )
    issue_port = models.ForeignKey(
        Ports, on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='Место выдачи (порт)', related_name='container_issues',
    )
    issue_city = models.ForeignKey(
        Cities, on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='Место выдачи (город)', related_name='container_issues',
    )
    container_size = models.ForeignKey(
        ContainerSizesTypes, on_delete=models.PROTECT,
        verbose_name='Размер контейнера', related_name='container_releases_as_size',
        limit_choices_to={'size__isnull': False},
    )
    container_type = models.ForeignKey(
        ContainerSizesTypes, on_delete=models.PROTECT,
        verbose_name='Тип контейнера', related_name='container_releases_as_type',
        limit_choices_to={'type__isnull': False},
    )
    issue_rate = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Ставка выдачи')
    currency = models.ForeignKey(
        Currencies, on_delete=models.PROTECT,
        verbose_name='Валюта ставки', related_name='container_release_rates',
    )
    free_days = models.PositiveIntegerField(verbose_name='Свободный период пользования, сутки')
    cnp_daily_cost = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Стоимость СНП в сутки')
    valid_from = models.DateField(
        verbose_name='Дата начала действия', default=date(2026, 1, 1),
    )
    valid_to = models.DateField(
        verbose_name='Дата окончания действия', default=date(2099, 12, 31),
    )
    return_port = models.ForeignKey(
        Ports, on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='Место сдачи (порт)', related_name='container_returns',
    )
    return_city = models.ForeignKey(
        Cities, on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='Место сдачи (город)', related_name='container_returns',
    )

    def clean(self):
        super().clean()
        errors = {}
        if bool(self.issue_port_id) == bool(self.issue_city_id):
            errors['issue_port'] = 'Место выдачи: укажите порт или город (ровно одно).'
        if bool(self.return_port_id) == bool(self.return_city_id):
            errors['return_port'] = 'Место сдачи: укажите порт или город (ровно одно).'
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        issue = self.issue_port or self.issue_city
        target = self.return_port or self.return_city
        return (f'{self.owner} · {self.container_size.size}/{self.container_type.type} · '
                f'{issue} → {target} · {self.issue_rate} {self.currency}')

    api_shared = models.BooleanField(
        default=False,
        blank=True,
        verbose_name="Доступен во внешнем API",
        help_text="Если включено, запись отдаётся внешнему API по секретному токену. По умолчанию скрыта.",
    )
    commerce_hidden = models.BooleanField(
        default=False,
        blank=True,
        verbose_name="Скрыт от commerce",
        help_text="Если включено, запись не видна пользователям с ролью commerce (в приложении).",
    )

    class Meta:
        verbose_name = 'Выдача контейнера'
        verbose_name_plural = 'Выдачи контейнеров'
        ordering = ['owner__name', 'pk']


class AutoDelivery(models.Model):
    """Авто доставка: место погрузки (порт/город/станция) → произвольный адрес выгрузки."""
    loading_port = models.ForeignKey(
        Ports, on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='Место погрузки (порт)', related_name='auto_deliveries',
    )
    loading_city = models.ForeignKey(
        Cities, on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='Место погрузки (город)', related_name='auto_deliveries',
    )
    loading_station = models.ForeignKey(
        RailStations, on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='Место погрузки (станция)', related_name='auto_deliveries',
    )
    container_size = models.ForeignKey(
        ContainerSizesTypes, on_delete=models.PROTECT,
        verbose_name='Размер контейнера', related_name='auto_deliveries_as_size',
        limit_choices_to={'size__isnull': False},
    )
    container_type = models.ForeignKey(
        ContainerSizesTypes, on_delete=models.PROTECT,
        verbose_name='Тип контейнера', related_name='auto_deliveries_as_type',
        limit_choices_to={'type__isnull': False},
    )
    weight = models.DecimalField(max_digits=10, decimal_places=2, verbose_name='Вес, кг')
    unloading_place = models.TextField(verbose_name='Место выгрузки')
    delivery_cost = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        verbose_name='Ставка', help_text='Стоимость авто доставки до места выгрузки.',
    )
    currency = models.ForeignKey(
        'Currencies', on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='Валюта', related_name='auto_delivery_rates',
    )
    valid_from = models.DateField(
        verbose_name='Дата начала действия', default=date(2026, 1, 1),
    )
    valid_to = models.DateField(
        verbose_name='Дата окончания действия', default=date(2099, 12, 31),
    )
    comments = models.TextField('Комментарии', blank=True)

    def clean(self):
        super().clean()
        chosen = [bool(self.loading_port_id), bool(self.loading_city_id), bool(self.loading_station_id)]
        if sum(chosen) != 1:
            raise ValidationError(
                {'loading_port': 'Место погрузки: укажите порт, город или станцию (ровно одно).'}
            )
        if self.weight is not None and self.weight <= 0:
            raise ValidationError({'weight': 'Вес должен быть больше нуля.'})

    def __str__(self):
        place = self.loading_port or self.loading_city or self.loading_station
        return f'{place} → {self.unloading_place} · {self.container_size.size}/{self.container_type.type}'

    api_shared = models.BooleanField(
        default=False,
        blank=True,
        verbose_name="Доступен во внешнем API",
        help_text="Если включено, запись отдаётся внешнему API по секретному токену. По умолчанию скрыта.",
    )
    commerce_hidden = models.BooleanField(
        default=False,
        blank=True,
        verbose_name="Скрыт от commerce",
        help_text="Если включено, запись не видна пользователям с ролью commerce (в приложении).",
    )

    class Meta:
        verbose_name = 'Авто доставка'
        verbose_name_plural = 'Авто доставки'
        ordering = ['-pk']
