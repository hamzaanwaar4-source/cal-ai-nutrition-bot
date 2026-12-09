from django.db import IntegrityError
from django.test import TestCase

from .models import MealLog, UserPreference, UserProfile, WaterLog


class BotModelsTestCase(TestCase):
    """Unit tests for core nutrition tracking models."""

    def setUp(self):
        self.user = UserProfile.objects.create(
            whatsapp_number="tg_123456",
            name="Hamza",
            calorie_target=2000,
            protein_target=150,
            is_registered=True,
        )

    def test_user_profile_str_and_defaults(self):
        self.assertEqual(str(self.user), "Hamza (tg_123456)")
        self.assertEqual(self.user.diet_type, "non-veg")
        self.assertEqual(self.user.goal, "loss")

    def test_user_profile_unique_number(self):
        with self.assertRaises(IntegrityError):
            UserProfile.objects.create(whatsapp_number="tg_123456", name="Duplicate")

    def test_meal_log_creation_and_str(self):
        meal = MealLog.objects.create(
            user=self.user,
            meal_description="Grilled chicken breast with rice",
            meal_type="lunch",
            calories=520,
            protein=45,
            carbs=50,
            fats=12,
            confidence="high",
        )
        self.assertIn("Hamza - Grilled chicken breast with rice", str(meal))
        self.assertEqual(self.user.meals.count(), 1)

    def test_water_log_creation(self):
        water = WaterLog.objects.create(user=self.user, amount_ml=500)
        self.assertEqual(water.amount_ml, 500)
        self.assertEqual(self.user.water_logs.count(), 1)

    def test_user_preference_unique_per_user_and_key(self):
        UserPreference.objects.create(
            user=self.user,
            key="roti",
            value={"calories": 150, "protein": 5},
        )
        with self.assertRaises(IntegrityError):
            UserPreference.objects.create(
                user=self.user,
                key="roti",
                value={"calories": 160, "protein": 5},
            )
