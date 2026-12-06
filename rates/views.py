from django.contrib.auth.models import User
from django.urls import reverse_lazy
from django.views.generic import ListView, CreateView, UpdateView, DeleteView
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Q
from .models import FreightRates, LocalCosts, DropOff, RailTariffImport, RailTariffExport
from .forms import FreightRatesForm

class FreightRatesListView(ListView):
    model = FreightRates
    template_name = 'rates/freightrate_list.html'
    context_object_name = 'rates'
    paginate_by = 25

    def get_queryset(self):
        queryset = super().get_queryset().select_related(
            'shipping_line', 'container_size', 'container_type', 'currency',
            'pol', 'pod', 'freight_terms_in_pol', 'freight_terms_in_pod',
            'terminal', 'city'
        )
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
        return queryset.order_by('-valid_from')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Передаём все справочники для выпадающих фильтров
        from .models import ShippingLines, Ports
        context['lines'] = ShippingLines.objects.all()
        context['ports'] = Ports.objects.all()
        # Сохраняем текущие параметры фильтра для отображения в форме
        context['filter_params'] = self.request.GET.dict()
        return context

class FreightRatesCreateView(SuccessMessageMixin, CreateView):
    model = FreightRates
    form_class = FreightRatesForm
    template_name = 'rates/freightrate_form.html'
    success_url = reverse_lazy('rates:freightrate_list')
    success_message = 'Ставка успешно создана.'

class FreightRatesUpdateView(SuccessMessageMixin, UpdateView):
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

class LocalCostsCreateView(SuccessMessageMixin, CreateView):
    model = LocalCosts
    template_name = 'rates/localcosts_list.html'
    success_url = reverse_lazy('rates:localcosts_list')

class DropOffCreateView(SuccessMessageMixin, CreateView):
    model = DropOff
    template_name = 'rates/dropoff_list.html'
    success_url = reverse_lazy('rates:dropoff_list')

class RailTariffImport(SuccessMessageMixin, CreateView):
    model = RailTariffImport
    template_name = 'rates/railimport_list.html'
    success_url = reverse_lazy('rates:railimport_list')

class RailTariffIExport(SuccessMessageMixin, CreateView):
    model = RailTariffExport
    template_name = 'rates/railexport_list.html'
    success_url = reverse_lazy('rates:railexport_list')

class Login (SuccessMessageMixin, CreateView):
    model = User
    template_name = 'rates/login.html'
    success_url = reverse_lazy('rates:login')

class Logout (SuccessMessageMixin, DeleteView):
    model = User
    template_name = 'rates/logout.html'
    success_url = reverse_lazy('rates:login')
