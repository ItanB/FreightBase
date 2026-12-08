from django.urls import path
from .views import (
    FreightRatesListView, FreightRatesCreateView, freight_excel_import, freight_excel_template,
    route_calculator,
    FreightRatesUpdateView, FreightRatesDeleteView,
    DropOffListView, DropOffCreateView, DropOffUpdateView, DropOffDeleteView,
    ExchangeRateListView, ExchangeRateCreateView, ExchangeRateUpdateView, ExchangeRateDeleteView,
    LocalCostLineChargeListView, LineChargeCreateView, LineChargeUpdateView, LineChargeDeleteView,
    LocalCostsListView, LocalCostsCreateView, LocalCostsUpdateView, LocalCostsDeleteView,
    RailTariffImportListView, RailImportCreateView, RailImportUpdateView, RailImportDeleteView,
    RailTariffExportListView, RailExportCreateView, RailExportUpdateView, RailExportDeleteView
)

app_name = 'rates'

urlpatterns = [
    path('freight/', FreightRatesListView.as_view(), name='freightrate_list'),
    path('calculator/', route_calculator, name='route_calculator'),
    path('freight/create/', FreightRatesCreateView.as_view(), name='freightrate_create'),
    path('freight/import/', freight_excel_import, name='freight_excel_import'),
    path('freight/import/template/', freight_excel_template, name='freight_excel_template'),
    path('freight/<int:pk>/edit/', FreightRatesUpdateView.as_view(), name='freightrate_update'),
    path('freight/<int:pk>/delete/', FreightRatesDeleteView.as_view(), name='freightrate_delete'),
    path('freight/localcosts_list', LocalCostsListView.as_view(), name='localcosts_list'),
    path('freight/localcosts/create/', LocalCostsCreateView.as_view(), name='localcosts_create'),
    path('freight/localcosts/<int:pk>/edit/', LocalCostsUpdateView.as_view(), name='localcosts_update'),
    path('freight/localcosts/<int:pk>/delete/', LocalCostsDeleteView.as_view(), name='localcosts_delete'),
    path('freight/exchange-rates/', ExchangeRateListView.as_view(), name='exchange_rate_list'),
    path('freight/exchange-rates/create/', ExchangeRateCreateView.as_view(), name='exchange_rate_create'),
    path('freight/exchange-rates/<int:pk>/edit/', ExchangeRateUpdateView.as_view(), name='exchange_rate_update'),
    path('freight/exchange-rates/<int:pk>/delete/', ExchangeRateDeleteView.as_view(), name='exchange_rate_delete'),
    path('freight/dropoff_list', DropOffListView.as_view(), name='dropoff_list'),
    path('freight/dropoff/create/', DropOffCreateView.as_view(), name='dropoff_create'),
    path('freight/dropoff/<int:pk>/edit/', DropOffUpdateView.as_view(), name='dropoff_update'),
    path('freight/dropoff/<int:pk>/delete/', DropOffDeleteView.as_view(), name='dropoff_delete'),
    path('freight/linecharges/', LocalCostLineChargeListView.as_view(), name='linecharge_list'),
    path('freight/linecharges/create/', LineChargeCreateView.as_view(), name='linecharge_create'),
    path('freight/linecharges/<int:pk>/edit/', LineChargeUpdateView.as_view(), name='linecharge_update'),
    path('freight/linecharges/<int:pk>/delete/', LineChargeDeleteView.as_view(), name='linecharge_delete'),
    path('freight/railimport_list', RailTariffImportListView.as_view(), name='railimport_list'),
    path('freight/railimport/create/', RailImportCreateView.as_view(), name='railimport_create'),
    path('freight/railimport/<int:pk>/edit/', RailImportUpdateView.as_view(), name='railimport_update'),
    path('freight/railimport/<int:pk>/delete/', RailImportDeleteView.as_view(), name='railimport_delete'),
    path('freight/railexport_list', RailTariffExportListView.as_view(), name='railexport_list'),
    path('freight/railexport/create/', RailExportCreateView.as_view(), name='railexport_create'),
    path('freight/railexport/<int:pk>/edit/', RailExportUpdateView.as_view(), name='railexport_update'),
    path('freight/railexport/<int:pk>/delete/', RailExportDeleteView.as_view(), name='railexport_delete'),
    path('freight/login', FreightRatesListView.as_view(), name='login'),
    path('freight/logout', FreightRatesListView.as_view(), name='logout'),
    # аналогично для остальных моделей...
]