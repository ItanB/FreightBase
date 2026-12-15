from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from . import models
from .excel_export import excel_export
from .views import (
    FreightRatesListView, FreightRatesCreateView, excel_import, excel_template,
    route_calculator, RateDetailView,
    ScheduleListView, ScheduleCreateView, ScheduleUpdateView, ScheduleDeleteView,
    FreightRatesUpdateView, FreightRatesDeleteView,
    DropOffListView, DropOffCreateView, DropOffUpdateView, DropOffDeleteView,
    ExchangeRateListView, ExchangeRateCreateView, ExchangeRateUpdateView, ExchangeRateDeleteView,
    LocalCostLineChargeListView, LineChargeCreateView, LineChargeUpdateView, LineChargeDeleteView,
    LocalCostsListView, LocalCostsCreateView, LocalCostsUpdateView, LocalCostsDeleteView,
    RailTariffImportListView, RailImportCreateView, RailImportUpdateView, RailImportDeleteView,
    RailTariffExportListView, RailExportCreateView, RailExportUpdateView, RailExportDeleteView,
    ContainerOwnerListView, ContainerOwnerCreateView, ContainerOwnerUpdateView, ContainerOwnerDeleteView,
    ContainerReleaseListView, ContainerReleaseCreateView, ContainerReleaseUpdateView, ContainerReleaseDeleteView,
    AutoDeliveryListView, AutoDeliveryCreateView, AutoDeliveryUpdateView, AutoDeliveryDeleteView,
)

app_name = 'rates'

urlpatterns = [
    path('', FreightRatesListView.as_view(), name='home'),
    path('freight/', FreightRatesListView.as_view(), name='freightrate_list'),
    path('schedule/', ScheduleListView.as_view(), name='schedule_list'),
    path('schedule/create/', ScheduleCreateView.as_view(), name='schedule_create'),
    path('schedule/<int:pk>/', RateDetailView.as_view(
        model=models.VesselSchedule, list_url='rates:schedule_list'), name='schedule_detail'),
    path('schedule/<int:pk>/edit/', ScheduleUpdateView.as_view(), name='schedule_update'),
    path('schedule/<int:pk>/delete/', ScheduleDeleteView.as_view(), name='schedule_delete'),
    path('calculator/', route_calculator, name='route_calculator'),
    path('freight/create/', FreightRatesCreateView.as_view(), name='freightrate_create'),
    path('export/all/', excel_export, name='all_excel_export'),
    path('freight/export/', excel_export, {'kind': 'freight'}, name='freight_excel_export'),
    path('freight/import/', excel_import, name='freight_excel_import'),
    path('freight/import/template/', excel_template, name='freight_excel_template'),
    path('freight/<int:pk>/', RateDetailView.as_view(
        model=models.FreightRates, list_url='rates:freightrate_list'), name='freightrate_detail'),
    path('freight/<int:pk>/edit/', FreightRatesUpdateView.as_view(), name='freightrate_update'),
    path('freight/<int:pk>/delete/', FreightRatesDeleteView.as_view(), name='freightrate_delete'),
    path('freight/localcosts_list', LocalCostsListView.as_view(), name='localcosts_list'),
    path('freight/localcosts/create/', LocalCostsCreateView.as_view(), name='localcosts_create'),
    path('freight/localcosts/<int:pk>/', RateDetailView.as_view(
        model=models.LocalCosts, list_url='rates:localcosts_list'), name='localcosts_detail'),
    path('freight/localcosts/<int:pk>/edit/', LocalCostsUpdateView.as_view(), name='localcosts_update'),
    path('freight/localcosts/<int:pk>/delete/', LocalCostsDeleteView.as_view(), name='localcosts_delete'),
    path('freight/exchange-rates/', ExchangeRateListView.as_view(), name='exchange_rate_list'),
    path('freight/exchange-rates/create/', ExchangeRateCreateView.as_view(), name='exchange_rate_create'),
    path('freight/exchange-rates/<int:pk>/', RateDetailView.as_view(
        model=models.ExchangeRate, list_url='rates:exchange_rate_list'), name='exchange_rate_detail'),
    path('freight/exchange-rates/<int:pk>/edit/', ExchangeRateUpdateView.as_view(), name='exchange_rate_update'),
    path('freight/exchange-rates/<int:pk>/delete/', ExchangeRateDeleteView.as_view(), name='exchange_rate_delete'),
    path('freight/dropoff_list', DropOffListView.as_view(), name='dropoff_list'),
    path('freight/dropoff/create/', DropOffCreateView.as_view(), name='dropoff_create'),
    path('freight/dropoff/<int:pk>/', RateDetailView.as_view(
        model=models.DropOff, list_url='rates:dropoff_list'), name='dropoff_detail'),
    path('freight/dropoff/<int:pk>/edit/', DropOffUpdateView.as_view(), name='dropoff_update'),
    path('freight/dropoff/<int:pk>/delete/', DropOffDeleteView.as_view(), name='dropoff_delete'),
    path('freight/linecharges/', LocalCostLineChargeListView.as_view(), name='linecharge_list'),
    path('freight/linecharges/create/', LineChargeCreateView.as_view(), name='linecharge_create'),
    path('freight/linecharges/<int:pk>/', RateDetailView.as_view(
        model=models.LocalCostLineCharge, list_url='rates:linecharge_list'), name='linecharge_detail'),
    path('freight/linecharges/<int:pk>/edit/', LineChargeUpdateView.as_view(), name='linecharge_update'),
    path('freight/linecharges/<int:pk>/delete/', LineChargeDeleteView.as_view(), name='linecharge_delete'),
    path('freight/railimport_list', RailTariffImportListView.as_view(), name='railimport_list'),
    path('freight/railimport/create/', RailImportCreateView.as_view(), name='railimport_create'),
    path('freight/railimport/<int:pk>/', RateDetailView.as_view(
        model=models.RailTariffImport, list_url='rates:railimport_list'), name='railimport_detail'),
    path('freight/railimport/<int:pk>/edit/', RailImportUpdateView.as_view(), name='railimport_update'),
    path('freight/railimport/<int:pk>/delete/', RailImportDeleteView.as_view(), name='railimport_delete'),
    path('freight/railexport_list', RailTariffExportListView.as_view(), name='railexport_list'),
    path('freight/railexport/create/', RailExportCreateView.as_view(), name='railexport_create'),
    path('freight/railexport/<int:pk>/', RateDetailView.as_view(
        model=models.RailTariffExport, list_url='rates:railexport_list'), name='railexport_detail'),
    path('freight/railexport/<int:pk>/edit/', RailExportUpdateView.as_view(), name='railexport_update'),
    path('freight/railexport/<int:pk>/delete/', RailExportDeleteView.as_view(), name='railexport_delete'),
    path('containers/', ContainerReleaseListView.as_view(), name='containerrelease_list'),
    path('containers/create/', ContainerReleaseCreateView.as_view(), name='containerrelease_create'),
    path('containers/<int:pk>/', RateDetailView.as_view(
        model=models.ContainerRelease, list_url='rates:containerrelease_list'), name='containerrelease_detail'),
    path('containers/<int:pk>/edit/', ContainerReleaseUpdateView.as_view(), name='containerrelease_update'),
    path('containers/<int:pk>/delete/', ContainerReleaseDeleteView.as_view(), name='containerrelease_delete'),
    path('containers/owners/', ContainerOwnerListView.as_view(), name='containerowner_list'),
    path('containers/owners/create/', ContainerOwnerCreateView.as_view(), name='containerowner_create'),
    path('containers/owners/<int:pk>/edit/', ContainerOwnerUpdateView.as_view(), name='containerowner_update'),
    path('containers/owners/<int:pk>/delete/', ContainerOwnerDeleteView.as_view(), name='containerowner_delete'),
    path('auto-delivery/', AutoDeliveryListView.as_view(), name='autodelivery_list'),
    path('auto-delivery/create/', AutoDeliveryCreateView.as_view(), name='autodelivery_create'),
    path('auto-delivery/<int:pk>/', RateDetailView.as_view(
        model=models.AutoDelivery, list_url='rates:autodelivery_list'), name='autodelivery_detail'),
    path('auto-delivery/<int:pk>/edit/', AutoDeliveryUpdateView.as_view(), name='autodelivery_update'),
    path('auto-delivery/<int:pk>/delete/', AutoDeliveryDeleteView.as_view(), name='autodelivery_delete'),
    path('freight/login', LoginView.as_view(template_name='rates/login.html'), name='login'),
    path('freight/logout', LogoutView.as_view(), name='logout'),
]

for kind in ('localcosts', 'linecharge', 'dropoff', 'railimport', 'railexport', 'schedule',
             'containerrelease', 'autodelivery'):
    urlpatterns += [
        path(f'{kind}/export/', excel_export, {'kind': kind}, name=f'{kind}_excel_export'),
        path(f'{kind}/import/', excel_import, {'kind': kind}, name=f'{kind}_excel_import'),
        path(f'{kind}/import/template/', excel_template, {'kind': kind}, name=f'{kind}_excel_template'),
    ]
