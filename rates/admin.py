from django.contrib import admin

from .models import ContainerOwner, ContainerRelease, AutoDelivery, VesselSchedule, ShippingLines, Agents, Ports, Terminals, ContainerSizesTypes, Currencies, FreightTerms, LocalCosts, LocalCostLineCharge, FreightRates, FreightTerm, Cities, RailStations, DropOff, Operator, RailTariffImport, RailTariffExport, PickUp, StorageDemurrage

admin.site.register(ShippingLines)
admin.site.register(Agents)
admin.site.register(Ports)
admin.site.register(Terminals)
admin.site.register(ContainerSizesTypes)
admin.site.register(Currencies)
admin.site.register(FreightTerms)
admin.site.register(LocalCosts)
admin.site.register(LocalCostLineCharge)
admin.site.register(FreightRates)
admin.site.register(FreightTerm)
admin.site.register(Cities)
admin.site.register(RailStations)
admin.site.register(DropOff)
admin.site.register(PickUp)
admin.site.register(Operator)
admin.site.register(RailTariffImport)
admin.site.register(RailTariffExport)
from .models import ExchangeRate
admin.site.register(ExchangeRate)
admin.site.register(VesselSchedule)
admin.site.register(StorageDemurrage)
admin.site.register(ContainerOwner)
admin.site.register(ContainerRelease)
admin.site.register(AutoDelivery)
