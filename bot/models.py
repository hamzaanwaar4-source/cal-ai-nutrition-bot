from django.db import models
from django.utils import timezone


class UserProfile(models.Model):
    """WhatsApp/Telegram user profile for Cal AI bot"""
    
    whatsapp_number = models.CharField(max_length=50, unique=True, db_index=True)
    name = models.CharField(max_length=100, blank=True)
    calorie_target = models.IntegerField(null=True, blank=True)
    protein_target = models.IntegerField(null=True, blank=True)
    is_registered = models.BooleanField(default=False)
    timezone = models.CharField(max_length=50, default='UTC')
    timezone = models.CharField(max_length=50, default='UTC')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    # New fields
    diet_type = models.CharField(max_length=20, default='non-veg', choices=[('veg', 'Vegetarian'), ('non-veg', 'Non-Vegetarian')])
    goal = models.CharField(max_length=20, default='loss', choices=[('loss', 'Weight Loss'), ('gain', 'Weight Gain'), ('maintain', 'Maintain')])
    interaction_context = models.JSONField(default=dict, blank=True)
    
    class Meta:
        db_table = 'user_profiles'
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.name or 'Unknown'} ({self.whatsapp_number})"


class MealLog(models.Model):
    """Meal logging with macro nutrients and confidence data"""
    
    MEAL_TYPES = [
        ('breakfast', 'Breakfast'),
        ('lunch', 'Lunch'),
        ('dinner', 'Dinner'),
        ('snack', 'Snack'),
        ('beverage', 'Beverage'),
    ]
    
    CONFIDENCE_LEVELS = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
    ]
    
    user = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='meals')
    date = models.DateField(default=timezone.now)
    meal_description = models.TextField()
    meal_type = models.CharField(max_length=20, choices=MEAL_TYPES, default='snack')
    
    # Nutritional Data
    calories = models.IntegerField(default=0)
    calorie_min = models.IntegerField(default=0, help_text="Min end of calorie range")
    calorie_max = models.IntegerField(default=0, help_text="Max end of calorie range")
    protein = models.IntegerField(default=0)
    carbs = models.IntegerField(default=0)
    fats = models.IntegerField(default=0)
    
    # Metadata
    confidence = models.CharField(max_length=10, choices=CONFIDENCE_LEVELS, default='medium')
    is_eating_out = models.BooleanField(default=False)
    is_from_image = models.BooleanField(default=False)
    image_url = models.URLField(max_length=500, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'meal_logs'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'date']),
            models.Index(fields=['-created_at']),
        ]
    
    def __str__(self):
        return f"{self.user.name} - {self.meal_description[:50]} ({self.date})"


class WaterLog(models.Model):
    """Track water intake"""
    user = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='water_logs')
    date = models.DateField(default=timezone.now)
    amount_ml = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'water_logs'
        ordering = ['-created_at']


class UserPreference(models.Model):
    """Store personal portion memory (e.g. 'my usual roti' = 150 cal)"""
    user = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='preferences')
    key = models.CharField(max_length=100) # e.g. "roti"
    value = models.JSONField() # e.g. {"calories": 150, "protein": 5, "description": "1 medium roti"}
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'user_preferences'
        unique_together = ('user', 'key')


class ChatHistory(models.Model):
    """Conversation history for context memory"""
    
    user = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='chats')
    message = models.TextField()
    response = models.TextField()
    message_type = models.CharField(
        max_length=20,
        choices=[
            ('text', 'Text Message'),
            ('image', 'Image Message'),
            ('registration', 'Registration Flow'),
            ('clarification', 'Clarification Question'),
        ],
        default='text'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'chat_history'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', '-created_at']),
        ]


class RegistrationState(models.Model):
    """Track user registration progress"""
    
    whatsapp_number = models.CharField(max_length=50, unique=True)
    current_step = models.CharField(
        max_length=20,
        choices=[
            ('name', 'Collecting Name'),
            ('goal', 'Collecting Goal'),
            ('diet_type', 'Collecting Diet Type'),
            ('calorie_target', 'Collecting Calorie Target'),
            ('protein_target', 'Collecting Protein Target'),
            ('complete', 'Registration Complete'),
        ],
        default='name'
    )
    temp_data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'registration_states'
