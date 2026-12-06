from django.urls import path
from .views import (
    FreightRatesListView, FreightRatesCreateView,
    FreightRatesUpdateView, FreightRatesDeleteView, LocalCosts
)

app_name = 'rates'

urlpatterns = [
    path('freight/', FreightRatesListView.as_view(), name='freightrate_list'),
    path('freight/create/', FreightRatesCreateView.as_view(), name='freightrate_create'),
    path('freight/<int:pk>/edit/', FreightRatesUpdateView.as_view(), name='freightrate_update'),
    path('freight/<int:pk>/delete/', FreightRatesDeleteView.as_view(), name='freightrate_delete'),
    path('freight/localcosts_list', FreightRatesListView.as_view(), name='localcosts_list'),
    path('freight/dropoff_list', FreightRatesListView.as_view(), name='dropoff_list'),
    path('freight/railimport_list', FreightRatesListView.as_view(), name='railimport_list'),
    path('freight/railexport_list', FreightRatesListView.as_view(), name='railexport_list'),
    path('freight/login', FreightRatesListView.as_view(), name='login'),
    path('freight/logout', FreightRatesListView.as_view(), name='logout'),
    # аналогично для остальных моделей...
]