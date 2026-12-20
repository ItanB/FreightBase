from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from . import models
from .bulk import tariff_bulk
from .excel_export import excel_export
from .views import (
    FreightRatesListView, FreightRatesCreateView, excel_import, excel_template,
    route_calculator, RateDetailView,
    ScheduleListView, ScheduleCreateView, ScheduleUpdateView, ScheduleDeleteView,
    FreightRatesUpdateView, FreightRatesDeleteView,
    DropOffListView, DropOffCreateView, DropOffUpdateView, DropOffDeleteView,
    PickUpListView, PickUpCreateView, PickUpUpdateView, PickUpDeleteView,
    ExchangeRateListView, ExchangeRateCreateView, ExchangeRateUpdateView, ExchangeRateDeleteView,
    LocalCostLineChargeListView, LineChargeCreateView, LineChargeUpdateView, LineChargeDeleteView,
    LocalCostsListView, LocalCostsCreateView, LocalCostsUpdateView, LocalCostsDeleteView,
    RailTariffImportListView, RailImportCreateView, RailImportUpdateView, RailImportDeleteView,
    RailTariffExportListView, RailExportCreateView, RailExportUpdateView, RailExportDeleteView,
    ContainerOwnerListView, ContainerOwnerCreateView, ContainerOwnerUpdateView, ContainerOwnerDeleteView,
    PortsListView, PortsCreateView, PortsUpdateView, PortsDeleteView,
    TerminalsListView, TerminalsCreateView, TerminalsUpdateView, TerminalsDeleteView,
    CitiesListView, CitiesCreateView, CitiesUpdateView, CitiesDeleteView,
    ShippingLinesListView, ShippingLinesCreateView, ShippingLinesUpdateView, ShippingLinesDeleteView,
    AgentsListView, AgentsCreateView, AgentsUpdateView, AgentsDeleteView,
    OperatorsListView, OperatorsCreateView, OperatorsUpdateView, OperatorsDeleteView,
    RailStationsListView, RailStationsCreateView, RailStationsUpdateView, RailStationsDeleteView,
    ContainerReleaseListView, ContainerReleaseCreateView, ContainerReleaseUpdateView, ContainerReleaseDeleteView,
    AutoDeliveryListView, AutoDeliveryCreateView, AutoDeliveryUpdateView, AutoDeliveryDeleteView,
)

app_name = 'rates'

urlpatterns = [
    path('', FreightRatesListView.as_view(), name='home'),
    path('freight/', FreightRatesListView.as_view(), name='freightrate_list'),
    path('freight/bulk/', tariff_bulk, {'kind': 'freight'}, name='freightrate_bulk'),
    path('bulk/<kind>/', tariff_bulk, name='tariff_bulk'),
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
    path('freight/pickup_list', PickUpListView.as_view(), name='pickup_list'),
    path('freight/pickup/create/', PickUpCreateView.as_view(), name='pickup_create'),
    path('freight/pickup/<int:pk>/', RateDetailView.as_view(
        model=models.PickUp, list_url='rates:pickup_list'), name='pickup_detail'),
    path('freight/pickup/<int:pk>/edit/', PickUpUpdateView.as_view(), name='pickup_update'),
    path('freight/pickup/<int:pk>/delete/', PickUpDeleteView.as_view(), name='pickup_delete'),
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
    path('freight/ports/', PortsListView.as_view(), name='ports_list'),
    path('freight/ports/create/', PortsCreateView.as_view(), name='ports_create'),
    path('freight/ports/<int:pk>/edit/', PortsUpdateView.as_view(), name='ports_update'),
    path('freight/ports/<int:pk>/delete/', PortsDeleteView.as_view(), name='ports_delete'),
    path('freight/terminals/', TerminalsListView.as_view(), name='terminals_list'),
    path('freight/terminals/<int:pk>/', RateDetailView.as_view(
        model=models.Terminals, list_url='rates:terminals_list'), name='terminals_detail'),
    path('freight/terminals/create/', TerminalsCreateView.as_view(), name='terminals_create'),
    path('freight/terminals/<int:pk>/edit/', TerminalsUpdateView.as_view(), name='terminals_update'),
    path('freight/terminals/<int:pk>/delete/', TerminalsDeleteView.as_view(), name='terminals_delete'),
    path('freight/cities/', CitiesListView.as_view(), name='cities_list'),
    path('freight/cities/create/', CitiesCreateView.as_view(), name='cities_create'),
    path('freight/cities/<int:pk>/edit/', CitiesUpdateView.as_view(), name='cities_update'),
    path('freight/cities/<int:pk>/delete/', CitiesDeleteView.as_view(), name='cities_delete'),
    path('freight/lines/', ShippingLinesListView.as_view(), name='lines_list'),
    path('freight/lines/<int:pk>/', RateDetailView.as_view(
        model=models.ShippingLines, list_url='rates:lines_list'), name='lines_detail'),
    path('freight/lines/create/', ShippingLinesCreateView.as_view(), name='lines_create'),
    path('freight/lines/<int:pk>/edit/', ShippingLinesUpdateView.as_view(), name='lines_update'),
    path('freight/lines/<int:pk>/delete/', ShippingLinesDeleteView.as_view(), name='lines_delete'),
    path('freight/agents/', AgentsListView.as_view(), name='agents_list'),
    path('freight/agents/create/', AgentsCreateView.as_view(), name='agents_create'),
    path('freight/agents/<int:pk>/edit/', AgentsUpdateView.as_view(), name='agents_update'),
    path('freight/agents/<int:pk>/delete/', AgentsDeleteView.as_view(), name='agents_delete'),
    path('freight/rail-operators/', OperatorsListView.as_view(), name='railoperators_list'),
    path('freight/rail-operators/create/', OperatorsCreateView.as_view(), name='railoperators_create'),
    path('freight/rail-operators/<int:pk>/edit/', OperatorsUpdateView.as_view(), name='railoperators_update'),
    path('freight/rail-operators/<int:pk>/delete/', OperatorsDeleteView.as_view(), name='railoperators_delete'),
    path('freight/rail-stations/', RailStationsListView.as_view(), name='railstations_list'),
    path('freight/rail-stations/<int:pk>/', RateDetailView.as_view(
        model=models.RailStations, list_url='rates:railstations_list'), name='railstations_detail'),
    path('freight/rail-stations/create/', RailStationsCreateView.as_view(), name='railstations_create'),
    path('freight/rail-stations/<int:pk>/edit/', RailStationsUpdateView.as_view(), name='railstations_update'),
    path('freight/rail-stations/<int:pk>/delete/', RailStationsDeleteView.as_view(), name='railstations_delete'),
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

for kind in ('localcosts', 'linecharge', 'dropoff', 'pickup', 'railimport', 'railexport', 'schedule',
             'containerrelease', 'autodelivery'):
    urlpatterns += [
        path(f'{kind}/export/', excel_export, {'kind': kind}, name=f'{kind}_excel_export'),
        path(f'{kind}/import/', excel_import, {'kind': kind}, name=f'{kind}_excel_import'),
        path(f'{kind}/import/template/', excel_template, {'kind': kind}, name=f'{kind}_excel_template'),
    ]
