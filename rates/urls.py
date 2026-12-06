from django.urls import path
from .views import (
    FreightRatesListView, FreightRatesCreateView,
    FreightRatesUpdateView, FreightRatesDeleteView,
    LocalCostsListView, LocalCostsCreateView, LocalCostsUpdateView, LocalCostsDeleteView,
    RailTariffImportListView, RailImportCreateView, RailImportUpdateView, RailImportDeleteView,
    RailTariffExportListView, RailExportCreateView, RailExportUpdateView, RailExportDeleteView
)

app_name = 'rates'

urlpatterns = [
    path('freight/', FreightRatesListView.as_view(), name='freightrate_list'),
    path('freight/create/', FreightRatesCreateView.as_view(), name='freightrate_create'),
    path('freight/<int:pk>/edit/', FreightRatesUpdateView.as_view(), name='freightrate_update'),
    path('freight/<int:pk>/delete/', FreightRatesDeleteView.as_view(), name='freightrate_delete'),
    path('freight/localcosts_list', LocalCostsListView.as_view(), name='localcosts_list'),
    path('freight/localcosts/create/', LocalCostsCreateView.as_view(), name='localcosts_create'),
    path('freight/localcosts/<int:pk>/edit/', LocalCostsUpdateView.as_view(), name='localcosts_update'),
    path('freight/localcosts/<int:pk>/delete/', LocalCostsDeleteView.as_view(), name='localcosts_delete'),
    path('freight/dropoff_list', FreightRatesListView.as_view(), name='dropoff_list'),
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