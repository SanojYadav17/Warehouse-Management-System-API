from django.contrib import admin
from warehouse.models import (
    DailyOccupancyHistory,
    Location,
    Pallet,
    Shuttle,
    UserProfile,
)

admin.site.register(UserProfile)
admin.site.register(Location)
admin.site.register(Pallet)
admin.site.register(Shuttle)
admin.site.register(DailyOccupancyHistory)
