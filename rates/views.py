from datetime import date

from django.core.exceptions import FieldDoesNotExist
from django.http import Http404, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views.generic import View, ListView, CreateView, UpdateView, DeleteView, DetailView
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Q
from .models import (VesselSchedule, FreightRates, LocalCosts, DropOff, PickUp, RailTariffImport,
                      RailTariffExport, ContainerOwner, ContainerRelease, AutoDelivery,
                      Ports, Cities, RailStations, ShippingLines, Agents, Operator, Terminals)
from .bulk import build_bulk_context
from .forms import FreightRatesForm, VesselScheduleForm, make_directory_form

class FreightRatesListView(ListView):
    model = FreightRates
    template_name = 'rates/freightrate_list.html'
    context_object_name = 'rates'
    paginate_by = 25

    def get_queryset(self):
        queryset = _visible_to(self.request, super().get_queryset().select_related(
            'shipping_line', 'container_size', 'container_type', 'currency',
            'pol', 'pod', 'freight_terms_in_pol', 'freight_terms_in_pod',
            'terminal', 'city', 'agent'
        ))
        # Фильтрация по параметрам
        q = self.request.GET.get('q')
        if q:
            queryset = queryset.filter(
                Q(shipping_line__lines__icontains=q) |
                Q(pol__sea_ports__icontains=q) |
                Q(pod__sea_ports__icontains=q) |
                Q(city__name__icontains=q)
            )
        line = self.request.GET.get('line')
        if line:
            queryset = queryset.filter(shipping_line_id=line)
        pol = self.request.GET.get('pol')
        if pol:
            queryset = queryset.filter(pol_id=pol)
        pod = self.request.GET.get('pod')
        if pod:
            queryset = queryset.filter(pod_id=pod)
        date_from = self.request.GET.get('date_from')
        if date_from:
            queryset = queryset.filter(valid_from__gte=date_from)
        date_to = self.request.GET.get('date_to')
        if date_to:
            queryset = queryset.filter(valid_to__lte=date_to)
        return queryset.order_by('-valid_from', '-pk')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Передаём все справочники для выпадающих фильтров
        from .models import ShippingLines, Ports
        context['lines'] = ShippingLines.objects.all()
        context['ports'] = Ports.objects.all()
        # Сохраняем текущие параметры фильтра для отображения в форме
        context['filter_params'] = self.request.GET.dict()
        # Bulk-панель: поля для массового изменения (v35/v37 — живой def класса).
        context.update(build_bulk_context('freight'))
        return context

class FreightCalculationFormMixin:
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        instance = kwargs.get('preview_instance') or self.object
        if context['form'].is_bound and context['form'].errors and not kwargs.get('preview_instance'):
            return context
        if instance and instance.pk:
            context['calculation'] = instance.calculation
            context['calculation_currency'] = instance.currency
        elif kwargs.get('preview_instance'):
            context['calculation'] = instance.calculation
            context['calculation_currency'] = instance.currency
        if isinstance(instance, FreightRates):
            context['thc3'] = {'amount': instance.thc_3d_cat,
                               'currency': instance.thc_3d_cat_currency,
                               'included': instance.thc_3d_included}
            context['drop_included'] = instance.drop_off_included
        return context

    def post(self, request, *args, **kwargs):
        if 'preview' not in request.POST:
            return super().post(request, *args, **kwargs)
        self.object = self.get_object() if isinstance(self, UpdateView) else None
        form = self.get_form()
        if form.is_valid():
            return self.render_to_response(self.get_context_data(form=form, preview_instance=form.save(commit=False)))
        return self.form_invalid(form)


class FreightRatesCreateView(FreightCalculationFormMixin, SuccessMessageMixin, CreateView):
    model = FreightRates
    form_class = FreightRatesForm
    template_name = 'rates/freightrate_form.html'
    success_url = reverse_lazy('rates:freightrate_list')

    def get_initial(self):
        initial = super().get_initial()
        # ?copy_from=<pk> — предзаполнение формы копией существующей ставки.
        pk = self.request.GET.get('copy_from')
        if pk:
            try:
                source = FreightRates.objects.get(pk=pk)
            except (FreightRates.DoesNotExist, ValueError, TypeError):
                return initial
            for field in source._meta.fields:
                if field.primary_key or field.name in ('api_shared', 'commerce_hidden'):
                    # Копия не должна сама открывать запись внешнему API или commerce.
                    continue
                # Ключ initial — имя поля формы (для FK оно != attname).
                initial[field.name] = getattr(source, field.name)
        return initial
    success_message = 'Ставка успешно создана.'

class FreightRatesUpdateView(FreightCalculationFormMixin, SuccessMessageMixin, UpdateView):
    model = FreightRates
    form_class = FreightRatesForm
    template_name = 'rates/freightrate_form.html'
    success_url = reverse_lazy('rates:freightrate_list')
    success_message = 'Ставка успешно обновлена.'

class FreightRatesDeleteView(SuccessMessageMixin, DeleteView):
    model = FreightRates
    template_name = 'rates/freightrate_confirm_delete.html'
    success_url = reverse_lazy('rates:freightrate_list')
    success_message = 'Ставка удалена.'


RECORD_TOGGLE_KINDS = {
    'freight': (FreightRates, 'rates:freightrate_list'),
    'schedule': (VesselSchedule, 'rates:schedule_list'),
    'railimport': (RailTariffImport, 'rates:railimport_list'),
    'railexport': (RailTariffExport, 'rates:railexport_list'),
    'containerrelease': (ContainerRelease, 'rates:containerrelease_list'),
    'autodelivery': (AutoDelivery, 'rates:autodelivery_list'),
}


def _visible_to(request, queryset):
    """Commerce не видит записи, скрытые от роли commerce."""
    if request.user.is_authenticated and not getattr(request, 'can_edit', False):
        try:
            queryset.model._meta.get_field('commerce_hidden')
        except FieldDoesNotExist:
            return queryset
        return queryset.exclude(commerce_hidden=True)
    return queryset


def record_toggle(request, kind, pk, flag):
    """POST: переключить флаг видимости записи (api_shared / commerce_hidden)."""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    entry = RECORD_TOGGLE_KINDS.get(kind)
    if entry is None or flag not in ('api_shared', 'commerce_hidden'):
        raise Http404
    model, list_url = entry
    obj = get_object_or_404(model, pk=pk)
    setattr(obj, flag, not getattr(obj, flag))
    obj.save(update_fields=[flag])
    return redirect(list_url)


# Модель → имя URL создания для кнопки «Создать копию» (директории не копируются).
COPY_CREATE_URLS = {
    FreightRates: 'rates:freightrate_create',
    VesselSchedule: 'rates:schedule_create',
    LocalCosts: 'rates:localcosts_create',
    DropOff: 'rates:dropoff_create',
    PickUp: 'rates:pickup_create',
    RailTariffImport: 'rates:railimport_create',
    RailTariffExport: 'rates:railexport_create',
    ContainerRelease: 'rates:containerrelease_create',
    AutoDelivery: 'rates:autodelivery_create',
}


class RateDetailView(DetailView):
    template_name = 'rates/rate_detail.html'
    list_url = None

    def get_queryset(self):
        relations = [field.name for field in self.model._meta.fields if field.many_to_one]
        return _visible_to(self.request, super().get_queryset().select_related(*relations))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        rate = self.object
        fields = []
        for field in self.model._meta.fields:
            if field.primary_key:
                continue
            value = getattr(rate, field.name)
            if field.choices:
                value = getattr(rate, f'get_{field.name}_display')()
            elif field.name == 'container_size':
                value = value.size
            elif field.name == 'container_type':
                value = value.type
            elif isinstance(value, date):
                value = value.strftime('%d.%m.%Y')
            elif isinstance(value, bool):
                value = 'Да' if value else 'Нет'
            fields.append((field.verbose_name, value))
        context.update(title=self.model._meta.verbose_name, fields=fields, list_url=self.list_url)
        if isinstance(rate, FreightRates):
            context.update(calculation=rate.calculation, calculation_currency=rate.currency,
                           thc3={'amount': rate.thc_3d_cat, 'currency': rate.thc_3d_cat_currency,
                                 'included': rate.thc_3d_included},
                           drop_included=rate.drop_off_included)
        elif isinstance(rate, LocalCosts):
            context['charges'] = rate.line_charges.select_related('currency')
        elif isinstance(rate, (ShippingLines, Terminals, RailStations)):
            # Хранение/demurrage подтягиваются из раздела «Хранение и demurrage».
            context['storage_title'] = 'Demurrage/detention' if isinstance(rate, ShippingLines) else 'Хранение'
            context['storage_rows'] = rate.storage_tiers.select_related(
                'container_size', 'currency').order_by('days_from', 'pk')
        context['copy_url'] = COPY_CREATE_URLS.get(self.model)
        return context


from django.db.models import Prefetch
from django.utils.dateparse import parse_date
from .models import ShippingLines, Ports, Operator, Cities, LocalCostLineCharge, ExchangeRate
from .forms import (LocalCostsForm, RailTariffImportForm, RailTariffExportForm,
                    DropOffForm, PickUpForm, LocalCostLineChargeForm, ExchangeRateForm,
                    ContainerOwnerForm, ContainerReleaseForm, AutoDeliveryForm)


class FilteredTariffListView(ListView):
    context_object_name = 'rates'
    paginate_by = 25
    bulk_kind = None
    related_fields = ()
    search_fields = ()
    filter_fields = ()
    date_lookups = (('date_from', 'valid_from__gte'), ('date_to', 'valid_to__lte'))
    ordering_fields = ('-valid_from', '-pk')

    def get_queryset(self):
        queryset = _visible_to(self.request, super().get_queryset().select_related(*self.related_fields))
        q = self.request.GET.get('q', '').strip()
        if q:
            search = Q()
            for field in self.search_fields:
                search |= Q(**{field + '__icontains': q})
            queryset = queryset.filter(search)
        for field in self.filter_fields:
            value = self.request.GET.get(field, '')
            if value.isascii() and value.isdecimal() and len(value) <= 19 and int(value) <= 9223372036854775807:
                queryset = queryset.filter(**{field + '_id': value})
        for param, lookup in self.date_lookups:
            try:
                value = parse_date(self.request.GET.get(param, ''))
            except ValueError:
                value = None
            if value:
                queryset = queryset.filter(**{lookup: value})
        return queryset.order_by(*self.ordering_fields)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['filter_params'] = self.request.GET
        context['ports'] = Ports.objects.order_by('sea_ports', 'country')
        if self.bulk_kind:
            context.update(build_bulk_context(self.bulk_kind))
        return context


class LocalCostsListView(FilteredTariffListView):
    model = LocalCosts
    bulk_kind = 'localcosts'
    template_name = 'rates/localcosts_list.html'
    related_fields = ('line', 'agent', 'port', 'terminal', 'container_size', 'container_type', 'currency_thc', 'currency_thc_3d_cat')
    search_fields = ('line__lines', 'agent__agents', 'port__sea_ports', 'terminal__terminal')
    filter_fields = ('line', 'port')

    def get_queryset(self):
        return super().get_queryset().prefetch_related(
            Prefetch('line_charges', queryset=LocalCostLineCharge.objects.select_related('currency'))
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['lines'] = ShippingLines.objects.order_by('lines')
        return context


class RailTariffListView(FilteredTariffListView):
    related_fields = ('operator', 'port', 'city', 'station', 'container_size', 'container_type', 'rate_currency', 'security_currency')
    search_fields = ('operator__name', 'port__sea_ports', 'city__name', 'station__station')
    filter_fields = ('operator', 'port', 'city')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['operators'] = Operator.objects.all()
        context['cities'] = Cities.objects.all()
        return context


class RailTariffImportListView(RailTariffListView):
    bulk_kind = 'railimport'
    related_fields = RailTariffListView.related_fields + ('terminal',)
    search_fields = RailTariffListView.search_fields + ('terminal__terminal',)
    model = RailTariffImport
    template_name = 'rates/railimport_list.html'


class RailTariffExportListView(RailTariffListView):
    bulk_kind = 'railexport'
    model = RailTariffExport
    template_name = 'rates/railexport_list.html'


class TariffFormViewMixin(SuccessMessageMixin):
    template_name = 'rates/tariff_form.html'
    success_message = 'Запись сохранена.'

    def get_initial(self):
        initial = super().get_initial()
        # ?copy_from=<pk> — предзаполнение формы копией существующей записи.
        pk = self.request.GET.get('copy_from')
        if pk:
            try:
                source = self.model.objects.get(pk=pk)
            except (self.model.DoesNotExist, ValueError, TypeError):
                return initial
            for field in source._meta.fields:
                if field.primary_key:
                    continue
                # Ключ initial — имя поля формы (для FK оно != attname).
                initial[field.name] = getattr(source, field.name)
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['list_url'] = self.list_url
        context['page_title'] = self.page_title
        return context


class TariffDeleteViewMixin:
    template_name = 'rates/tariff_confirm_delete.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['list_url'] = self.list_url
        return context


class ScheduleListView(FilteredTariffListView):
    model = VesselSchedule
    bulk_kind = 'schedule'
    template_name = 'rates/schedule_list.html'
    related_fields = ('line', 'pol', 'pod', 'departure_terminal', 'arrival_terminal')
    search_fields = ('vessel', 'line__lines', 'pol__sea_ports', 'pod__sea_ports',
                     'departure_terminal__terminal', 'arrival_terminal__terminal', 'comments')
    filter_fields = ('line', 'pol', 'pod')
    date_lookups = (('date_from', 'etd__gte'), ('date_to', 'etd__lte'))
    ordering_fields = ('etd', 'pk')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['lines'] = ShippingLines.objects.order_by('lines')
        return context


class ScheduleFormMixin(TariffFormViewMixin):
    model = VesselSchedule
    form_class = VesselScheduleForm
    list_url = 'rates:schedule_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Судозаход'


class ScheduleCreateView(ScheduleFormMixin, CreateView):
    pass


class ScheduleUpdateView(ScheduleFormMixin, UpdateView):
    pass


class ScheduleDeleteView(TariffDeleteViewMixin, DeleteView):
    model = VesselSchedule
    list_url = 'rates:schedule_list'
    success_url = reverse_lazy(list_url)


class LocalCostsCreateView(TariffFormViewMixin, CreateView):
    model = LocalCosts
    form_class = LocalCostsForm
    list_url = 'rates:localcosts_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Локальные сборы'


class LocalCostsUpdateView(TariffFormViewMixin, UpdateView):
    model = LocalCosts
    form_class = LocalCostsForm
    list_url = 'rates:localcosts_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Локальные сборы' 


class LocalCostsDeleteView(TariffDeleteViewMixin, DeleteView):
    model = LocalCosts
    list_url = 'rates:localcosts_list'
    success_url = reverse_lazy(list_url)


class RailImportCreateView(TariffFormViewMixin, CreateView):
    model = RailTariffImport
    form_class = RailTariffImportForm
    list_url = 'rates:railimport_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Ж/Д тариф (импорт)'


class RailImportUpdateView(TariffFormViewMixin, UpdateView):
    model = RailTariffImport
    form_class = RailTariffImportForm
    list_url = 'rates:railimport_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Ж/Д тариф (импорт)'


class RailImportDeleteView(TariffDeleteViewMixin, DeleteView):
    model = RailTariffImport
    list_url = 'rates:railimport_list'
    success_url = reverse_lazy(list_url)


class RailExportCreateView(TariffFormViewMixin, CreateView):
    model = RailTariffExport
    form_class = RailTariffExportForm
    list_url = 'rates:railexport_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Ж/Д тариф (экспорт)'


class RailExportUpdateView(TariffFormViewMixin, UpdateView):
    model = RailTariffExport
    form_class = RailTariffExportForm
    list_url = 'rates:railexport_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Ж/Д тариф (экспорт)'


class RailExportDeleteView(TariffDeleteViewMixin, DeleteView):
    model = RailTariffExport
    list_url = 'rates:railexport_list'
    success_url = reverse_lazy(list_url)


class DropOffListView(FilteredTariffListView):
    model = DropOff
    bulk_kind = 'dropoff'
    template_name = 'rates/dropoff_list.html'
    related_fields = ('line', 'city', 'container_size', 'container_type')
    search_fields = ('line__lines', 'city__name')
    filter_fields = ('line', 'city')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['lines'] = ShippingLines.objects.order_by('lines')
        context['cities'] = Cities.objects.all()
        return context


class DropOffCreateView(TariffFormViewMixin, CreateView):
    model = DropOff
    form_class = DropOffForm
    list_url = 'rates:dropoff_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Стоимость Drop-off'


class DropOffUpdateView(TariffFormViewMixin, UpdateView):
    model = DropOff
    form_class = DropOffForm
    list_url = 'rates:dropoff_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Стоимость Drop-off'


class DropOffDeleteView(TariffDeleteViewMixin, DeleteView):
    model = DropOff
    list_url = 'rates:dropoff_list'
    success_url = reverse_lazy(list_url)


class PickUpListView(FilteredTariffListView):
    model = PickUp
    bulk_kind = 'pickup'
    template_name = 'rates/pickup_list.html'
    related_fields = ('line', 'city', 'container_size', 'container_type')
    search_fields = ('line__lines', 'city__name')
    filter_fields = ('line', 'city')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['lines'] = ShippingLines.objects.order_by('lines')
        context['cities'] = Cities.objects.all()
        return context


class PickUpCreateView(TariffFormViewMixin, CreateView):
    model = PickUp
    form_class = PickUpForm
    list_url = 'rates:pickup_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Стоимость Pick-up'


class PickUpUpdateView(TariffFormViewMixin, UpdateView):
    model = PickUp
    form_class = PickUpForm
    list_url = 'rates:pickup_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Стоимость Pick-up'


class PickUpDeleteView(TariffDeleteViewMixin, DeleteView):
    model = PickUp
    list_url = 'rates:pickup_list'
    success_url = reverse_lazy(list_url)


class LocalCostLineChargeListView(FilteredTariffListView):
    model = LocalCostLineCharge
    template_name = 'rates/linecharge_list.html'
    related_fields = ('currency', 'local_cost__line', 'local_cost__port',
                      'local_cost__terminal', 'local_cost__agent',
                      'local_cost__container_size', 'local_cost__container_type')
    search_fields = ('charge_name', 'local_cost__line__lines', 'local_cost__port__sea_ports',
                     'local_cost__terminal__terminal', 'local_cost__agent__agents')
    filter_fields = ('local_cost',)
    date_lookups = (('date_from', 'local_cost__valid_from__gte'),
                    ('date_to', 'local_cost__valid_to__lte'))
    ordering_fields = ('-local_cost__valid_from', '-pk')

    def get_queryset(self):
        queryset = super().get_queryset()
        for param in ('line', 'port'):
            value = self.request.GET.get(param, '')
            if value.isascii() and value.isdecimal() and len(value) <= 19 and int(value) <= 9223372036854775807:
                queryset = queryset.filter(**{'local_cost__' + param + '_id': value})
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['lines'] = ShippingLines.objects.order_by('lines')
        return context


class LineChargeCreateView(TariffFormViewMixin, CreateView):
    model = LocalCostLineCharge
    form_class = LocalCostLineChargeForm
    list_url = 'rates:linecharge_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Дополнительный сбор линии'

    def get_initial(self):
        initial = super().get_initial()
        value = self.request.GET.get('local_cost', '')
        if value.isascii() and value.isdecimal() and len(value) <= 19 and int(value) <= 9223372036854775807:
            if LocalCosts.objects.filter(pk=value).exists():
                initial['local_cost'] = value
        return initial


class LineChargeUpdateView(TariffFormViewMixin, UpdateView):
    model = LocalCostLineCharge
    form_class = LocalCostLineChargeForm
    list_url = 'rates:linecharge_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Дополнительный сбор линии'


class LineChargeDeleteView(TariffDeleteViewMixin, DeleteView):
    model = LocalCostLineCharge
    list_url = 'rates:linecharge_list'
    success_url = reverse_lazy(list_url)


class ExchangeRateListView(ListView):
    model = ExchangeRate
    template_name = 'rates/exchange_rate_list.html'
    context_object_name = 'exchange_rates'
    paginate_by = 25

    def get_queryset(self):
        return super().get_queryset().select_related('from_currency', 'to_currency')


class ExchangeRateCreateView(TariffFormViewMixin, CreateView):
    model = ExchangeRate
    form_class = ExchangeRateForm
    list_url = 'rates:exchange_rate_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Курс валюты'


class ExchangeRateUpdateView(TariffFormViewMixin, UpdateView):
    model = ExchangeRate
    form_class = ExchangeRateForm
    list_url = 'rates:exchange_rate_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Курс валюты'


class ExchangeRateDeleteView(TariffDeleteViewMixin, DeleteView):
    model = ExchangeRate
    list_url = 'rates:exchange_rate_list'
    success_url = reverse_lazy(list_url)


from django import forms
from django.db import IntegrityError
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods, require_GET


class ExcelUploadForm(forms.Form):
    excel_file = forms.FileField(
        label='Файл Excel (.xlsx)',
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.xlsx'}),
    )


@require_http_methods(['GET', 'POST'])
def excel_import(request, kind='freight'):
    from .excel_import import import_rows, workbook_rows
    from .tariff_excel import SPECS, import_tariffs

    spec = SPECS[kind] if kind != 'freight' else None
    form = ExcelUploadForm(request.POST, request.FILES) if request.method == 'POST' else ExcelUploadForm()
    result = None
    if request.method == 'POST' and form.is_valid():
        try:
            rows = workbook_rows(form.cleaned_data['excel_file'], spec.columns if spec else None)
            result = import_tariffs(rows, spec) if spec else import_rows(rows)
        except ValueError as exc:
            form.add_error('excel_file', str(exc))
        except IntegrityError:
            form.add_error('excel_file', 'Импорт отменён: данные конфликтуют с ограничениями базы или с параллельным изменением. Ни одна строка не сохранена.')
    return render(request, 'rates/freight_excel_import.html', {
        'form': form, 'result': result, 'spec': spec,
        'template_url': f'rates:{kind}_excel_template',
        'list_url': f'rates:{kind}_list' if spec else 'rates:freightrate_list',
    })


@require_GET
def excel_template(request, kind='freight'):
    from .excel_import import template_bytes
    from .tariff_excel import SPECS

    if kind == 'freight':
        content = template_bytes()
        filename = 'freight_rates_template.xlsx'
    else:
        spec = SPECS[kind]
        content = template_bytes(spec.columns, spec.title)
        filename = f'{kind}_template.xlsx'
    response = HttpResponse(content, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@require_http_methods(['GET', 'POST'])
def route_calculator(request):
    from .route_calculator import RouteSearchForm, build_routes
    form = RouteSearchForm(request.POST if request.method == 'POST' else request.GET or None,
                          exclude_hidden=not request.can_edit)
    rows, truncated = None, False
    if form.is_bound and form.is_valid():
        rows, truncated = build_routes(form.cleaned_data, request.POST if request.method == 'POST' else None,
                                      exclude_hidden=not request.can_edit)
        if request.method == 'POST' and request.POST.get('action') == 'export':
            if any(row['opts']['errors'] for row in rows):
                form.add_error(None, 'Исправьте ошибки стоимости авто перед выгрузкой.')
            elif truncated:
                form.add_error(None, 'Уточните маршрут: количество вариантов превышает допустимый предел для экспорта.')
            else:
                return route_calculator_excel(form.cleaned_data, rows)
    return render(request, 'rates/route_calculator.html', {'form': form, 'rows': rows, 'truncated': truncated})


def route_calculator_excel(search, rows):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    def safe(value):
        value = str(value or '')
        # Excel treats untrusted text starting with these as a formula.
        return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value

    book = Workbook()
    sheet = book.active
    sheet.title = 'Расчёт маршрутов'
    headers = ['POL', 'POD', 'Фрахт', 'Валюта фрахта', 'Линия', 'Контейнер', 'Город назначения',
               'Ставка ЖД', 'Валюта ЖД', 'Оператор', 'Станция', 'Вес', 'Охрана включена',
               'Стоимость охраны', 'Валюта охраны', 'Drop-off', 'Ставка авто', 'Валюта авто',
               'Итог USD', 'Итог RUB', 'Статус и предупреждения', 'Доставка от порта', 'Дата расчёта',
               'Терминал POD', 'Выход (ETD)', 'Судно', 'Места', 'Контейнеры', 'Cut-off', 'ETA',
               'Город отправления', 'Адрес отправления', 'Финальный адрес', 'Спец. ставка', 'Контейнер SOC']
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='1F4E78')
        cell.alignment = Alignment(wrap_text=True)
    for row in rows:
        freight, rail, opt = row['freight'], row['rail'], row['opts']
        container = f'{freight.container_size.size}/{freight.container_type.type}/{freight.container_ownership or "—"}'
        values = [safe(freight.pol.sea_ports), safe(freight.pod.sea_ports), row['calculation']['total'],
                  safe(freight.currency.currency), safe(freight.shipping_line.lines), safe(container), safe(row['city'].name if row['city'] else ''),
                  rail.rate if rail else None, safe(rail.rate_currency.currency) if rail else '',
                  safe(rail.operator.name) if rail else '', safe(rail.station.station) if rail else '',
                  safe(rail.get_weight_choice_display()) if rail else '', 'Да' if opt['security'] and rail else 'Нет',
                  rail.security_cost if rail and opt['security'] else None,
                  safe(rail.security_currency.currency) if rail and opt['security'] else '',
                  'Уже включён' if freight.drop_off_included else ('Да' if opt['drop'] else 'Нет'),
                  (row['auto_final'].delivery_cost
                   if row.get('auto_final') and not opt.get('manual') else opt.get('auto_amount')),
                  (row['auto_final'].currency.currency
                   if row.get('auto_final') and not opt.get('manual')
                   else (opt['auto_currency'] if opt.get('auto_amount') is not None else '')),
                  row['total_usd'], row['total_rub'], safe('; '.join(row['warnings']) or 'Полный итог'),
                  'Авто от порта' if row['opts'].get('auto_port') else 'Ж/Д', search['date']]
        sailings = row['sailings']
        values.extend([
            safe(row['arrival'].terminal) if row['arrival'] else '',
            '\n'.join(s.etd.strftime('%d.%m.%Y') for s in sailings),
            '\n'.join(safe(s.vessel) for s in sailings),
            '\n'.join(s.get_space_available_display() for s in sailings),
            '\n'.join(s.get_containers_available_display() for s in sailings),
            '\n'.join(s.cut_off.strftime('%d.%m.%Y') for s in sailings),
            '\n'.join(s.eta.strftime('%d.%m.%Y') for s in sailings),
        ])
        origin_city = search.get('origin_city')
        values.extend([
            safe(origin_city.name) if origin_city else '',
            safe(search.get('origin_address')),
            safe(row.get('final_address')),
            safe(freight.special_rate_note),
            (f"{row['soc']['amount']} {row['soc']['currency'].currency} · {row['soc']['release'].owner}"
             if row.get('soc') else ''),
        ])
        sheet.append(values)
        for cell in sheet[sheet.max_row][-6:]:
            cell.alignment = Alignment(wrap_text=True, vertical='top')
        if row['is_best']:
            for cell in sheet[sheet.max_row]:
                cell.fill = PatternFill('solid', fgColor='C6EFCE')
    sheet.freeze_panes = 'A2'
    sheet.auto_filter.ref = sheet.dimensions
    for index in range(1, len(headers) + 1):
        sheet.column_dimensions[get_column_letter(index)].width = 24 if index != 21 else 60
    for cell in sheet[get_column_letter(headers.index('Дата расчёта') + 1)][1:]:
        cell.number_format = 'DD.MM.YYYY'
    out = BytesIO()
    book.save(out)
    response = HttpResponse(out.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="route_calculation.xlsx"'
    return response


class ContainerOwnerListView(ListView):
    model = ContainerOwner
    template_name = 'rates/containerowner_list.html'
    context_object_name = 'owners'
    paginate_by = 25

    def get_queryset(self):
        queryset = super().get_queryset()
        q = self.request.GET.get('q', '').strip()
        return queryset.filter(name__icontains=q) if q else queryset


class ContainerOwnerCreateView(TariffFormViewMixin, CreateView):
    model = ContainerOwner
    form_class = ContainerOwnerForm
    list_url = 'rates:containerowner_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Владелец контейнера'


class ContainerOwnerUpdateView(TariffFormViewMixin, UpdateView):
    model = ContainerOwner
    form_class = ContainerOwnerForm
    list_url = 'rates:containerowner_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Владелец контейнера'


class ContainerOwnerDeleteView(TariffDeleteViewMixin, DeleteView):
    model = ContainerOwner
    list_url = 'rates:containerowner_list'
    success_url = reverse_lazy(list_url)


class ContainerReleaseListView(FilteredTariffListView):
    model = ContainerRelease
    bulk_kind = 'containerrelease'
    template_name = 'rates/containerrelease_list.html'
    related_fields = ('owner', 'container_size', 'container_type', 'currency',
                      'issue_port', 'issue_city', 'return_port', 'return_city')
    search_fields = ('owner__name', 'issue_port__sea_ports', 'issue_city__name',
                     'return_port__sea_ports', 'return_city__name')
    filter_fields = ('owner',)
    date_lookups = ()
    ordering_fields = ('owner__name', 'pk')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['owners'] = ContainerOwner.objects.all()
        return context


class ContainerReleaseCreateView(TariffFormViewMixin, CreateView):
    model = ContainerRelease
    form_class = ContainerReleaseForm
    list_url = 'rates:containerrelease_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Ставка выдачи контейнера'


class ContainerReleaseUpdateView(TariffFormViewMixin, UpdateView):
    model = ContainerRelease
    form_class = ContainerReleaseForm
    list_url = 'rates:containerrelease_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Ставка выдачи контейнера'


class ContainerReleaseDeleteView(TariffDeleteViewMixin, DeleteView):
    model = ContainerRelease
    list_url = 'rates:containerrelease_list'
    success_url = reverse_lazy(list_url)


class AutoDeliveryListView(FilteredTariffListView):
    model = AutoDelivery
    bulk_kind = 'autodelivery'
    template_name = 'rates/autodelivery_list.html'
    related_fields = ('container_size', 'container_type', 'loading_port',
                      'loading_city', 'loading_station')
    search_fields = ('loading_port__sea_ports', 'loading_city__name',
                     'loading_station__station', 'unloading_place', 'comments')
    filter_fields = ()
    date_lookups = ()
    ordering_fields = ('-pk',)


class AutoDeliveryCreateView(TariffFormViewMixin, CreateView):
    model = AutoDelivery
    form_class = AutoDeliveryForm
    list_url = 'rates:autodelivery_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Авто доставка'


class AutoDeliveryUpdateView(TariffFormViewMixin, UpdateView):
    model = AutoDelivery
    form_class = AutoDeliveryForm
    list_url = 'rates:autodelivery_list'
    success_url = reverse_lazy(list_url)
    page_title = 'Авто доставка'


class AutoDeliveryDeleteView(TariffDeleteViewMixin, DeleteView):
    model = AutoDelivery
    list_url = 'rates:autodelivery_list'
    success_url = reverse_lazy(list_url)


def directory_views(model, prefix, page_title, search_fields=(), detail_field=None):
    """List/create/update/delete pages for a simple reference table."""
    form_class = make_directory_form(model)
    list_name, create_name = f'rates:{prefix}_list', f'rates:{prefix}_create'
    update_name, delete_name = f'rates:{prefix}_update', f'rates:{prefix}_delete'
    fields = [field for field in model._meta.fields if not field.primary_key]
    detail_name = f'rates:{prefix}_detail' if detail_field else None
    detail_index = [field.name for field in fields].index(detail_field) if detail_field else None
    ordering = model._meta.ordering or ('pk',)

    class DirectoryListView(ListView):
        template_name = 'rates/directory_list.html'
        paginate_by = 25

        def get_queryset(self):
            queryset = super().get_queryset().order_by(*ordering)
            q = self.request.GET.get('q', '').strip()
            if q and search_fields:
                search = Q()
                for field in search_fields:
                    search |= Q(**{field + '__icontains': q})
                queryset = queryset.filter(search)
            return queryset

        def get_context_data(self, **kwargs):
            context = super().get_context_data(**kwargs)
            context.update(
                page_title=page_title, list_name=list_name, create_name=create_name,
                update_name=update_name, delete_name=delete_name,
                detail_name=detail_name, detail_index=detail_index,
                columns=[field.verbose_name for field in fields],
                entries=[{'pk': obj.pk, 'values': [getattr(obj, field.name) for field in fields]}
                         for obj in context['object_list']],
            )
            return context

    class DirectoryCreateView(TariffFormViewMixin, CreateView):
        pass

    class DirectoryUpdateView(TariffFormViewMixin, UpdateView):
        pass

    class DirectoryDeleteView(TariffDeleteViewMixin, DeleteView):
        pass

    DirectoryListView.model = model
    for cls, base_list_url, title in (
            (DirectoryCreateView, list_name, page_title),
            (DirectoryUpdateView, list_name, page_title),
            (DirectoryDeleteView, list_name, page_title)):
        cls.model = model
        cls.list_url = base_list_url
        cls.success_url = reverse_lazy(base_list_url)
        cls.page_title = title
    DirectoryCreateView.form_class = form_class
    DirectoryUpdateView.form_class = form_class
    return DirectoryListView, DirectoryCreateView, DirectoryUpdateView, DirectoryDeleteView


PortsListView, PortsCreateView, PortsUpdateView, PortsDeleteView = directory_views(
    Ports, 'ports', 'Порт', search_fields=('sea_ports', 'country'))
TerminalsListView, TerminalsCreateView, TerminalsUpdateView, TerminalsDeleteView = directory_views(
    Terminals, 'terminals', 'Терминал', search_fields=('terminal', 'port__sea_ports'),
    detail_field='terminal')
CitiesListView, CitiesCreateView, CitiesUpdateView, CitiesDeleteView = directory_views(
    Cities, 'cities', 'Город', search_fields=('name',))
ShippingLinesListView, ShippingLinesCreateView, ShippingLinesUpdateView, ShippingLinesDeleteView = directory_views(
    ShippingLines, 'lines', 'Морская линия', search_fields=('lines',), detail_field='lines')
AgentsListView, AgentsCreateView, AgentsUpdateView, AgentsDeleteView = directory_views(
    Agents, 'agents', 'Агент линии', search_fields=('agents', 'line__lines'))
OperatorsListView, OperatorsCreateView, OperatorsUpdateView, OperatorsDeleteView = directory_views(
    Operator, 'railoperators', 'Оператор Ж/Д', search_fields=('name',))
RailStationsListView, RailStationsCreateView, RailStationsUpdateView, RailStationsDeleteView = directory_views(
    RailStations, 'railstations', 'Железнодорожная станция', search_fields=('station', 'city__name'),
    detail_field='station')


# ---- Хранение и demurrage: строки-интервалы (прогрессивные ставки) ----
from django.contrib import messages
from django.forms import modelformset_factory
from .models import StorageDemurrage

StorageDemurrageForm = make_directory_form(StorageDemurrage)
StorageDemurrageFormSet = modelformset_factory(
    StorageDemurrage, form=StorageDemurrageForm, extra=3, can_delete=False,
)


class StorageDemurrageListView(ListView):
    model = StorageDemurrage
    template_name = 'rates/storagedemurrage_list.html'
    paginate_by = 25

    def get_queryset(self):
        queryset = StorageDemurrage.objects.select_related(
            'line', 'terminal__port', 'station__city', 'currency',
        ).order_by('days_from', 'pk')
        direction = self.request.GET.get('direction', '')
        if direction in ('Импорт', 'Экспорт'):
            queryset = queryset.filter(direction=direction)
        q = self.request.GET.get('q', '').strip()
        if q:
            queryset = queryset.filter(
                Q(line__lines__icontains=q) | Q(terminal__terminal__icontains=q)
                | Q(station__station__icontains=q) | Q(comments__icontains=q)
            )
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['filter_params'] = self.request.GET.dict()
        return context


class StorageDemurrageAddView(View):
    """Массовое добавление интервалов: динамические строки на одной странице."""
    template_name = 'rates/storagedemurrage_formset.html'

    def get(self, request):
        formset = StorageDemurrageFormSet(queryset=StorageDemurrage.objects.none())
        return render(request, self.template_name, {'formset': formset})

    def post(self, request):
        formset = StorageDemurrageFormSet(data=request.POST, queryset=StorageDemurrage.objects.none())
        context = {'formset': formset}
        if formset.is_valid():
            saved = formset.save()
            if saved:
                messages.success(request, f'Сохранено интервалов: {len(saved)}.')
                return redirect('rates:storagedemurrage_list')
            context['form_error'] = 'Добавьте хотя бы один интервал.'
        return render(request, self.template_name, context)


class StorageDemurrageUpdateView(TariffFormViewMixin, UpdateView):
    model = StorageDemurrage
    form_class = StorageDemurrageForm
    list_url = 'rates:storagedemurrage_list'
    success_url = reverse_lazy('rates:storagedemurrage_list')
    page_title = 'Хранение и demurrage'
    success_message = 'Интервал сохранён.'


class StorageDemurrageDeleteView(TariffDeleteViewMixin, DeleteView):
    model = StorageDemurrage
    list_url = 'rates:storagedemurrage_list'
    success_url = reverse_lazy('rates:storagedemurrage_list')
    page_title = 'Хранение и demurrage'
