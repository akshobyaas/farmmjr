from django.contrib import admin
from .models import ServicePlace


@admin.register(ServicePlace)
class ServicePlaceAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "source", "address")
    list_filter = ("source", "category")
    search_fields = ("name", "address")
