from django import forms
from django.core.exceptions import ValidationError
from .models import (FreightRates, Currencies, FreightTerm, Ports, Cities, VesselSchedule,
                     ContainerOwner, ContainerRelease, AutoDelivery)

def restrict_container_choices(form):
    # COC/SOC — принадлежность, а не физический тип контейнера.
    from django.db.models import Q
    for name in ('container_type',):
        if name in form.fields:
            form.fields[name].queryset = form.fields[name].queryset.exclude(Q(type__iexact='COC') | Q(type__iexact='SOC'))


class FreightRatesForm(forms.ModelForm):
    class Meta:
        model = FreightRates
        fields = [
            'valid_from', 'valid_to', 'shipping_line', 'agent', 'container_size', 'container_type', 'container_ownership',
            'freight_rate', 'currency', 'pol', 'pod', 'freight_terms_in_pol',
            'freight_terms_in_pod', 'terminal', 'city', 'drop_off_included',
            'pick_up', 'pick_up_included',
            'special_rate_note', 'comments', 'from_forwarder', 'thc_3d_included',
            'api_shared', 'commerce_hidden', 'charges_over_rate'
        ]
        widgets = {
            'valid_from': forms.DateInput(attrs={'type': 'date'}),
            'valid_to': forms.DateInput(attrs={'type': 'date'}),
            'special_rate_note': forms.Textarea(attrs={'rows': 2}),
            'comments': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Обычный видимый чекбокс: модельное BooleanField(null=True) даёт
        # дропдаун NullBooleanSelect — заменяем поле целиком.
        self.fields['charges_over_rate'] = forms.BooleanField(
            required=False,
            label='Прибавлять сборы поверх ставки',
            help_text='Для условий LIFO/FILO: прибавлять найденные локальные и доп. '
                      'сборы к расчёту (для FIFO прибавляется всегда).',
            initial=bool(self.instance.charges_over_rate) if self.instance and self.instance.pk else False,
        )
        for field in self.fields.values():
            css = ('form-check-input' if isinstance(field.widget, forms.CheckboxInput)
                   else 'form-select' if isinstance(field.widget, forms.Select) else 'form-control')
            field.widget.attrs.setdefault('class', css)
        restrict_container_choices(self)
        self.fields['agent'].help_text = 'Необязательно. Если не указан, учитываются все подходящие агенты.'
        self.fields['terminal'].help_text = 'Необязательно. Выберите терминал POL или POD; если не указан, используются локальные сборы POL. Для подбора Ж/Д укажите терминал POD.'
        self.fields['from_forwarder'].help_text = 'Необязательно. Например: «от экспедитора» или имя компании — чтобы различать прямые и экспедиторские ставки на одном маршруте.'
        self.fields['pick_up'].help_text = 'Необязательно. Тариф pick-up (раздел «Pick-up»), относящийся к этой ставке — калькулятор применит его в экспорте.'
    def clean(self):
        cleaned_data = super().clean()
        cleaned_data['container_ownership'] = (cleaned_data.get('container_ownership') or '').strip().upper()
        valid_from = cleaned_data.get('valid_from')
        valid_to = cleaned_data.get('valid_to')
        if valid_from and valid_to and valid_from > valid_to:
            raise ValidationError('Дата начала не может быть позже даты окончания.')
        if cleaned_data.get('agent') and cleaned_data.get('shipping_line') and cleaned_data['agent'].line_id != cleaned_data['shipping_line'].pk:
            self.add_error('agent', 'Агент не относится к выбранной линии.')
        if (cleaned_data.get('terminal') and cleaned_data.get('pol') and cleaned_data.get('pod')
                and cleaned_data['terminal'].port_id not in (cleaned_data['pol'].pk, cleaned_data['pod'].pk)):
            self.add_error('terminal', 'Терминал не относится ни к порту POL, ни к порту POD.')
        if cleaned_data.get('drop_off_included') and not cleaned_data.get('city'):
            raise ValidationError('Если drop-off включён, нужно указать город.')
        if cleaned_data.get('pick_up') and cleaned_data.get('shipping_line') and cleaned_data['pick_up'].line_id != cleaned_data['shipping_line'].pk:
            self.add_error('pick_up', 'Тариф pick-up не относится к выбранной линии.')
        return cleaned_data

class TariffForm(forms.ModelForm):
    """Общие элементы и проверка периода для форм тарифов."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault(
                'class', 'form-select' if isinstance(field.widget, forms.Select) else 'form-control'
            )
        restrict_container_choices(self)
        for name in ('valid_from', 'valid_to'):
            if name in self.fields:
                self.fields[name].widget = forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})

    def clean(self):
        data = super().clean()
        if 'container_ownership' in self.fields:
            data['container_ownership'] = (data.get('container_ownership') or '').strip().upper()
        if data.get('valid_from') and data.get('valid_to') and data['valid_from'] > data['valid_to']:
            self.add_error(None, 'Дата начала не может быть позже даты окончания.')
        return data


from .models import LocalCosts, LocalCostLineCharge, DropOff, PickUp, RailTariffImport, RailTariffExport, ExchangeRate


class LocalCostsForm(TariffForm):
    class Meta:
        model = LocalCosts
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'direction' in self.fields:
            self.fields['direction'].blank_label = 'Оба'

    def clean(self):
        data = super().clean()
        if data.get('terminal') and data.get('port') and data['terminal'].port_id != data['port'].pk:
            self.add_error('terminal', 'Терминал не относится к выбранному порту.')
        if data.get('agent') and data.get('line') and data['agent'].line_id != data['line'].pk:
            self.add_error('agent', 'Агент не относится к выбранной линии.')
        return data


class RailTariffForm(TariffForm):
    def clean(self):
        data = super().clean()
        if data.get('station') and data.get('city') and data['station'].city_id != data['city'].pk:
            self.add_error('station', 'Станция не относится к выбранному городу.')
        return data


class RailTariffImportForm(RailTariffForm):
    class Meta:
        model = RailTariffImport
        fields = '__all__'


class RailTariffExportForm(RailTariffForm):
    class Meta:
        model = RailTariffExport
        fields = '__all__'


class DropOffForm(TariffForm):
    class Meta:
        model = DropOff
        fields = '__all__'


class PickUpForm(TariffForm):
    class Meta:
        model = PickUp
        fields = '__all__'


class LocalCostChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return (f"#{obj.pk} | {obj.line.lines} | {obj.port.sea_ports} | "
                f"{obj.terminal.terminal} | {obj.agent.agents} | "
                f"{obj.container_size.size}/{obj.container_type.type}/{obj.container_ownership or '—'} | "
                f"{obj.valid_from:%d.%m.%Y} – {obj.valid_to:%d.%m.%Y}")


class LocalCostLineChargeForm(forms.ModelForm):
    local_cost = LocalCostChoiceField(
        label='Локальные сборы',
        queryset=LocalCosts.objects.select_related(
            'line', 'port', 'terminal', 'agent', 'container_size', 'container_type'
        ).order_by('-valid_from', '-pk'),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = LocalCostLineCharge
        fields = ['local_cost', 'charge_name', 'charge_amount', 'currency', 'direction']
        widgets = {
            'charge_name': forms.TextInput(attrs={'class': 'form-control'}),
            'charge_amount': forms.NumberInput(attrs={'class': 'form-control'}),
            'currency': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'direction' in self.fields:
            self.fields['direction'].blank_label = 'Оба'


class ExchangeRateForm(forms.ModelForm):
    class Meta:
        model = ExchangeRate
        fields = ['from_currency', 'to_currency', 'effective_date', 'rate']
        widgets = {'from_currency': forms.Select(attrs={'class': 'form-select'}),
                   'to_currency': forms.Select(attrs={'class': 'form-select'}),
                   'effective_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
                   'rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.00000001'})}


class TerminalSelect(forms.Select):
    def create_option(self, *args, **kwargs):
        option = super().create_option(*args, **kwargs)
        terminal = getattr(option['value'], 'instance', None)
        if terminal:
            option['attrs']['data-port'] = terminal.port_id
        return option


class VesselScheduleForm(forms.ModelForm):
    class Meta:
        model = VesselSchedule
        fields = '__all__'
        widgets = {
            'departure_terminal': TerminalSelect(attrs={'data-port-field': 'pol'}),
            'arrival_terminal': TerminalSelect(attrs={'data-port-field': 'pod'}),
            'comments': forms.Textarea(attrs={'rows': 3}),
            **{name: forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'})
               for name in ('cut_off', 'etd', 'eta')},
        }
        error_messages = {'__all__': {'unique_together': 'Такой рейс уже есть в расписании.'}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ('departure_terminal', 'arrival_terminal'):
            field = self.fields[name]
            field.queryset = field.queryset.select_related('port').order_by('terminal')
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-select' if isinstance(field.widget, forms.Select) else 'form-control'


class ContainerOwnerForm(forms.ModelForm):
    class Meta:
        model = ContainerOwner
        fields = ['name']
        widgets = {'name': forms.TextInput(attrs={'class': 'form-control'})}


class ContainerReleaseForm(TariffForm):
    # Даты действия необязательны при сохранении: без них берутся текущие/значения по умолчанию
    # (существующие записи и массовые операции не требуют повторного ввода дат).
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['valid_from'].required = False
        self.fields['valid_to'].required = False

    def clean_valid_from(self):
        return self.cleaned_data.get('valid_from') or self.instance.valid_from

    def clean_valid_to(self):
        return self.cleaned_data.get('valid_to') or self.instance.valid_to

    class Meta:
        model = ContainerRelease
        fields = '__all__'
        widgets = {
            'free_days': forms.NumberInput(attrs={'min': 0, 'class': 'form-control'}),
            'issue_rate': forms.NumberInput(attrs={'step': '0.01', 'class': 'form-control'}),
            'cnp_daily_cost': forms.NumberInput(attrs={'step': '0.01', 'class': 'form-control'}),
        }


class AutoDeliveryForm(TariffForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['valid_from'].required = False
        self.fields['valid_to'].required = False

    def clean_valid_from(self):
        return self.cleaned_data.get('valid_from') or self.instance.valid_from

    def clean_valid_to(self):
        return self.cleaned_data.get('valid_to') or self.instance.valid_to

    class Meta:
        model = AutoDelivery
        fields = '__all__'
        widgets = {
            'weight': forms.NumberInput(attrs={'step': '0.01', 'min': '0.01', 'class': 'form-control'}),
            'unloading_place': forms.Textarea(attrs={'rows': 2}),
            'comments': forms.Textarea(attrs={'rows': 3}),
        }


def make_directory_form(model):
    """Plain ModelForm for simple reference tables, styled like tariff forms."""
    meta = type('Meta', (), {'model': model, 'fields': '__all__'})
    return type(f'{model.__name__}DirectoryForm', (TariffForm,), {'Meta': meta})
