from django.contrib import admin
from .models import UserProfile, MealLog, ChatHistory, RegistrationState, WaterLog, UserPreference


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ['name', 'whatsapp_number', 'calorie_target', 'protein_target', 'is_registered', 'created_at']
    list_filter = ['is_registered', 'created_at']
    search_fields = ['name', 'whatsapp_number']
    readonly_fields = ['created_at', 'updated_at']


@admin.register(MealLog)
class MealLogAdmin(admin.ModelAdmin):
    list_display = ['user', 'date', 'meal_description', 'calories', 'protein', 'meal_type', 'confidence', 'is_from_image', 'created_at']
    list_filter = ['date', 'meal_type', 'confidence', 'is_from_image', 'created_at']
    search_fields = ['user__name', 'meal_description']
    readonly_fields = ['created_at']
    date_hierarchy = 'date'


@admin.register(WaterLog)
class WaterLogAdmin(admin.ModelAdmin):
    list_display = ['user', 'date', 'amount_ml', 'created_at']
    list_filter = ['date', 'created_at']
    search_fields = ['user__name']


@admin.register(UserPreference)
class UserPreferenceAdmin(admin.ModelAdmin):
    list_display = ['user', 'key', 'value', 'created_at']
    search_fields = ['user__name', 'key']


@admin.register(ChatHistory)
class ChatHistoryAdmin(admin.ModelAdmin):
    list_display = ['user', 'message_type', 'message', 'created_at']
    list_filter = ['message_type', 'created_at']
    search_fields = ['user__name', 'message', 'response']
    readonly_fields = ['created_at']
    date_hierarchy = 'created_at'


@admin.register(RegistrationState)
class RegistrationStateAdmin(admin.ModelAdmin):
    list_display = ['whatsapp_number', 'current_step', 'created_at']
    list_filter = ['current_step', 'created_at']
    search_fields = ['whatsapp_number']
    readonly_fields = ['created_at', 'updated_at']
