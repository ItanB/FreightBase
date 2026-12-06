from django import forms
from django.core.exceptions import ValidationError
from .models import FreightRates, Currencies, FreightTerm, Ports, Cities

class FreightRatesForm(forms.ModelForm):
    class Meta:
        model = FreightRates
        fields = [
            'valid_from', 'valid_to', 'shipping_line', 'container_size', 'container_type',
            'freight_rate', 'currency', 'pol', 'pod', 'freight_terms_in_pol',
            'freight_terms_in_pod', 'terminal', 'city', 'drop_off_included',
            'special_rate_note', 'comments'
        ]
        widgets = {
            'valid_from': forms.DateInput(attrs={'type': 'date'}),
            'valid_to': forms.DateInput(attrs={'type': 'date'}),
            'special_rate_note': forms.Textarea(attrs={'rows': 2}),
            'comments': forms.Textarea(attrs={'rows': 3}),
        }

    def clean(self):
        cleaned_data = super().clean()
        valid_from = cleaned_data.get('valid_from')
        valid_to = cleaned_data.get('valid_to')
        if valid_from and valid_to and valid_from > valid_to:
            raise ValidationError('Дата начала не может быть позже даты окончания.')
        if cleaned_data.get('drop_off_included') and not cleaned_data.get('city'):
            raise ValidationError('Если drop-off включён, нужно указать город.')
        return cleaned_data