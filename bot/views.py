from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseBadRequest
from datetime import datetime, date
import logging
import traceback

from .models import UserProfile, MealLog, ChatHistory, WaterLog
from .registration import (
    is_user_registered,
    is_in_registration_flow,
    start_registration,
    handle_registration_response
)
from .openai_service import analyze_food_image, estimate_meal_from_text, chat_with_ai, compare_foods, generate_meal_plan
from .twilio_service import send_whatsapp_message, get_media_url_as_data_uri
from .security import (
    validate_twilio_signature,
    sanitize_message_body,
    validate_request_size,
    mask_phone_number,
    get_safe_log_context
)

# Set up proper logging instead of print statements
logger = logging.getLogger(__name__)

@method_decorator(csrf_exempt, name='dispatch')
class WhatsAppWebhookView(APIView):
    """
    Main webhook endpoint for receiving WhatsApp messages from Twilio
    """
    
    def post(self, request):
        """Handle incoming WhatsApp messages"""
        
        from_number = None  # Initialize for error handling
        
        try:
            # ===========================================
            # SECURITY CHECK 1: Validate Twilio Signature
            # ===========================================
            if not validate_twilio_signature(request):
                logger.warning("Rejected request: Invalid Twilio signature")
                return HttpResponseForbidden("Invalid request signature")
            
            # ===========================================
            # SECURITY CHECK 2: Validate Request Size (DoS Prevention)
            # ===========================================
            if not validate_request_size(request):
                logger.warning("Rejected request: Body too large")
                return HttpResponseBadRequest("Request too large")
            
            # ===========================================
            # SECURITY CHECK 3: Sanitize Inputs
            # ===========================================
            from_number = request.data.get('From', '')  # whatsapp:+1234567890
            message_body = sanitize_message_body(request.data.get('Body', ''))
            
            try:
                num_media = int(request.data.get('NumMedia', 0))
                # Limit media count to prevent abuse
                num_media = min(num_media, 10)
            except (ValueError, TypeError):
                num_media = 0
            
            # ===========================================
            # SAFE LOGGING: Mask phone numbers in logs
            # ===========================================
            log_context = get_safe_log_context(request)
            logger.info(f"Incoming message: from={log_context['from']}, has_media={log_context['has_media']}, msg_len={log_context['message_length']}")
            
            # Check if user is registered
            if not is_user_registered(from_number):
                # Check if in registration flow
                if is_in_registration_flow(from_number):
                    # Continue registration
                    response_msg, is_complete = handle_registration_response(
                        from_number, 
                        message_body
                    )
                    send_whatsapp_message(from_number, response_msg)
                else:
                    # Start new registration
                    welcome_msg = start_registration(from_number)
                    send_whatsapp_message(from_number, welcome_msg)
                
                return Response({'status': 'registration'}, status=status.HTTP_200_OK)
            
            # User is registered - handle normal messages
            user = UserProfile.objects.get(whatsapp_number=from_number)
            
            # Check if message contains media (image)
            if num_media > 0:
                response_msg = self.handle_image_message(request, user)
            else:
                response_msg = self.handle_text_message(message_body, user)
            
            # Send response
            send_whatsapp_message(from_number, response_msg)
            
            # Save chat history
            ChatHistory.objects.create(
                user=user,
                message=message_body or '[Image]',
                response=response_msg,
                message_type='image' if num_media > 0 else 'text'
            )
            
            return Response({'status': 'success'}, status=status.HTTP_200_OK)
        
        except Exception as e:
            # Safe logging without exposing phone numbers
            logger.error(f"Error in webhook: {e}")
            logger.error(traceback.format_exc())
            
            # Send error message to user
            try:
                if from_number:
                    send_whatsapp_message(
                        from_number,
                        "Error processing message. Please try again."
                    )
            except Exception as send_error:
                logger.error(f"Failed to send error message: {send_error}")
            
            return Response({'status': 'error', 'message': 'Internal error'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def handle_image_message(self, request, user):
        """Process image message with food analysis"""
        
        try:
            # Get media URL from first image
            media_url = request.data.get('MediaUrl0')
            media_type = request.data.get('MediaContentType0', 'image/jpeg')
            
            # Log without exposing full URL
            logger.info(f"Processing image for user: {mask_phone_number(user.whatsapp_number)}")
            
            # Convert to data URI for OpenAI Vision
            image_data_uri = get_media_url_as_data_uri(media_url, media_type)
            
            # Analyze image with OpenAI Vision
            analysis = analyze_food_image(image_data_uri, user)
            
            if not analysis:
               return "I couldn't analyze that image. Please try getting closer or better lighting."

            # Determine meal type automatically
            meal_type = self._get_meal_type_by_time()

            # Log meal
            meal = MealLog.objects.create(
                user=user,
                date=date.today(),
                meal_description=analysis.get('meal_description', 'Unknown Meal'),
                calories=analysis.get('calories', 0),
                calorie_min=analysis.get('calorie_min', 0),
                calorie_max=analysis.get('calorie_max', 0),
                protein=analysis.get('protein', 0),
                carbs=analysis.get('carbs', 0),
                fats=analysis.get('fats', 0),
                confidence=analysis.get('confidence', 'medium'),
                is_from_image=True,
                is_eating_out=analysis.get('is_eating_out', False),
                image_url=media_url,
                meal_type=meal_type
            )
            
            return self._generate_meal_response(meal, analysis, user)
        
        except Exception as e:
            logger.error(f"Error handling image: {e}")
            return "Unable to analyze image. Please try again or describe your meal as text."
    
    def handle_text_message(self, message, user):
        """Process text message"""
        
        # 1. Check Context (e.g. waiting for update input)
        if user.interaction_context:
            ctx = user.interaction_context
            action = ctx.get('action')
            
            if action == 'update_meal':
                meal_type = ctx.get('meal_type', 'meal')
                # Clear context
                user.interaction_context = {}
                user.save()
                
                # Perform Update: Delete old + Log new
                meal = MealLog.objects.filter(user=user, date=date.today(), meal_type=meal_type).last()
                if not meal and meal_type == 'meal':
                     meal = MealLog.objects.filter(user=user, date=date.today()).last()
                     
                if meal:
                    meal.delete()
                    val = self.log_meal_from_text(message, user)
                    return f"🔄 Updated {meal_type}:\n{val}"
                else:
                    return self.log_meal_from_text(message, user)

        message_lower = message.lower()
        
        # Check for specific commands
        if message_lower in ['hi', 'hello', 'hey']:
            return f"Hi {user.name}. Send a photo or description of your meal to log it."
        
        if message_lower in ['help', 'commands']:
            return self.get_help_message(user)
        
        if 'today' in message_lower or 'summary' in message_lower:
            return self.get_today_summary(user)
            
        # NEW: Weekly Summary
        if 'weekly' in message_lower or 'week' in message_lower:
            return self.get_weekly_summary(user)
            
        # NEW: Mark Done
        if 'marked' in message_lower or ('done' in message_lower and 'today' in message_lower):
             return self.mark_day_complete(user)
             
        # NEW: Update Meal
        if message_lower.startswith('update') or 'change my' in message_lower:
             # Check for one-shot "update lunch to pizza"
             if ' to ' in message_lower:
                  parts = message.split(' to ', 1)
                  target = 'meal'
                  for mt in ['breakfast', 'lunch', 'dinner', 'snack']:
                       if mt in parts[0].lower():
                           target = mt
                           break
                  
                  new_food = parts[1]
                  # Execute update
                  meal = MealLog.objects.filter(user=user, date=date.today(), meal_type=target).last()
                  if not meal and target == 'meal':
                      meal = MealLog.objects.filter(user=user, date=date.today()).last()
                      
                  if meal:
                       meal.delete()
                       res = self.log_meal_from_text(new_food, user)
                       return f"🔄 Updated {target}:\n{res}"
                  else:
                       return self.log_meal_from_text(new_food, user)
             else:
                 # Interactive Mode
                 target = 'meal'
                 if 'lunch' in message_lower: target = 'lunch'
                 elif 'dinner' in message_lower: target = 'dinner'
                 elif 'breakfast' in message_lower: target = 'breakfast'
                 elif 'snack' in message_lower: target = 'snack'
                 elif 'last' in message_lower: target = 'meal'
                 
                 user.interaction_context = {'action': 'update_meal', 'meal_type': target}
                 user.save()
                 return f"Okay, what did you actually have for {target}? ✍️"

        # Check for food comparison
        if message_lower.startswith('compare') or ' vs ' in message_lower:
            return self.handle_comparison(message, user)

        # Check for meal plan
        if 'meal plan' in message_lower or 'diet plan' in message_lower:
            return self.handle_meal_plan(message, user)
        
        # Check for water logging
        if 'water' in message_lower and any(char.isdigit() for char in message_lower):
            return self.handle_water(message, user)
            
        # Check for undo/delete
        if message_lower in ['undo', 'delete last', 'remove last']:
            return self.handle_undo(user)
            
        # Check if message looks like meal logging
        if any(word in message_lower for word in ['ate', 'eat', 'had', 'consumed', 'meal', 'breakfast', 'lunch', 'dinner', 'snack']):
            return self.log_meal_from_text(message, user)
        
        # Default: Use AI chat for general queries
        return self.chat_response(message, user)

    def handle_water(self, message, user):
        """Log water intake"""
        try:
            # Simple extraction of numbers
            import re
            numbers = re.findall(r'\d+', message)
            if not numbers:
                return "Please specify the amount (e.g., '500ml water')."
                
            amount = int(numbers[0])
            # Default to ml if small number, could be liters? 
            # If < 10, assume Liters, else ml
            if amount < 10: 
                amount = amount * 1000
            
            WaterLog.objects.create(user=user, amount_ml=amount, date=date.today())
            
            # Get daily total
            total_water = sum(w.amount_ml for w in WaterLog.objects.filter(user=user, date=date.today()))
            
            return f"🌊 Logged {amount}ml water.\nTotal today: {total_water}ml ({total_water/1000:.1f}L)"
        except Exception as e:
            return "Could not log water. Please try '500ml water'."

    def handle_undo(self, user):
        """Delete last meal log"""
        last_meal = MealLog.objects.filter(user=user).order_by('-created_at').first()
        if last_meal:
            desc = last_meal.meal_description
            last_meal.delete()
            return f"🗑️ Deleted last meal: {desc}"
        return "No meals found to delete."
    
    def log_meal_from_text(self, message, user):
        """Log meal from text description"""
        
        try:
            # Estimate nutrition from text
            analysis = estimate_meal_from_text(message, user)
            
            if not analysis:
                return "I didn't quite catch that. Could you describe the meal again?"

            # Determine meal type
            meal_type = self._get_meal_type_by_time()
            
            # Log meal
            meal = MealLog.objects.create(
                user=user,
                date=date.today(),
                meal_description=analysis.get('meal_description', message),
                calories=analysis.get('calories', 0),
                calorie_min=analysis.get('calorie_min', 0),
                calorie_max=analysis.get('calorie_max', 0),
                protein=analysis.get('protein', 0),
                carbs=analysis.get('carbs', 0),
                fats=analysis.get('fats', 0),
                confidence=analysis.get('confidence', 'medium'),
                is_from_image=False,
                is_eating_out=analysis.get('is_eating_out', False),
                meal_type=meal_type
            )
            
            return self._generate_meal_response(meal, analysis, user)
        
        except Exception as e:
            logger.error(f"Error logging meal from text: {e}")
            return "Unable to log meal. Please describe it clearly (e.g., 'grilled chicken with rice')."

    def _get_meal_type_by_time(self):
        """Auto-detect meal type based on hour"""
        hour = datetime.now().hour
        if 4 <= hour < 11: return 'breakfast'
        if 11 <= hour < 16: return 'lunch'
        if 16 <= hour < 22: return 'dinner'
        return 'snack'

    def _generate_meal_response(self, meal, analysis, user):
        """Generate rich response for logged meal"""
        
        # Calculate daily totals
        today_meals = MealLog.objects.filter(user=user, date=date.today())
        total_calories = sum(m.calories for m in today_meals)
        total_protein = sum(m.protein for m in today_meals)
        
        # Targets
        cal_target = user.calorie_target or 2000
        prot_target = user.protein_target or 150
        
        remaining_cal = cal_target - total_calories
        remaining_prot = prot_target - total_protein
        
        # Elements
        conf_icon = {'high': '✅', 'medium': '⚠️', 'low': '❓'}.get(meal.confidence, '⚠️')
        
        # Basic Info
        res = f"🍽️ **Logged ({meal.meal_type.title()}):** {meal.meal_description}\n"
        
        # Range & Confidence
        if meal.calorie_min and meal.calorie_max and (meal.calorie_max - meal.calorie_min > 50):
            res += f"🔥 **~{meal.calories} kcal** ({meal.calorie_min}–{meal.calorie_max})\n"
        else:
            res += f"🔥 **{meal.calories} kcal**\n"
            
        res += f"💪 **{meal.protein}g Protein** | {meal.carbs}g Carbs | {meal.fats}g Fats\n"
        res += f"Confidence: {conf_icon} {meal.confidence.title()}\n"
        
        # Questions if low confidence
        if meal.confidence != 'high' and analysis.get('questions'):
            request_qs = "\n".join([f"- {q}" for q in analysis['questions'][:2]])
            res += f"\n🤔 **Clarifications needed:**\n{request_qs}\n(Reply to adjust)\n"
            
        # Daily Progress
        res += f"\n📊 **Today's Progress:**\n"
        res += f"Calories: {total_calories}/{cal_target} (Left: {remaining_cal})\n"
        res += f"Protein: {total_protein}/{prot_target}g (Left: {remaining_prot}g)\n"
        
        # Warnings
        if remaining_prot > (prot_target * 0.5) and datetime.now().hour > 18:
            res += f"\n⚠️ You are behind on protein! Try a high-protein dinner.\n"
            
        return res

    def get_weekly_summary(self, user):
        """Generates a weekly summary of calories"""
        from datetime import timedelta
        
        today = date.today()
        start_date = today - timedelta(days=6)
        
        # Get meals for last 7 days including today
        meals = MealLog.objects.filter(user=user, date__range=[start_date, today])
        
        daily_cals = {}
        # Init last 7 days
        for i in range(7):
            d = start_date + timedelta(days=i)
            daily_cals[d] = 0
            
        for m in meals:
            daily_cals[m.date] += m.calories
            
        total_week_cals = sum(daily_cals.values())
        avg_cals = int(total_week_cals / 7)
        
        res = f"📊 **Weekly Report** ({start_date.strftime('%d %b')} - {today.strftime('%d %b')})\n\n"
        
        for d, cals in daily_cals.items():
            day_label = d.strftime('%a')
            icon = "✅" if user.calorie_target and cals <= user.calorie_target else "⚠️"
            if cals == 0: icon = "➖"
            
            res += f"{day_label}: {cals} kcal {icon}\n"
            
        res += f"\n**Total:** {total_week_cals} kcal\n**Daily Avg:** {avg_cals} kcal"
        if user.calorie_target:
             diff = avg_cals - user.calorie_target
             status = "Over" if diff > 0 else "Under"
             res += f" ({abs(diff)} {status})"
             
        return res

    def mark_day_complete(self, user):
        """Mark the day as done and show final summary"""
        summary = self.get_today_summary(user)
        return f"🏁 **Day Complete!**\nGood job tracking today.\n\n{summary}\n\nSee you tomorrow! 🌙"

    def handle_comparison(self, message, user):
        """Handle food comparison request"""
        try:
            # Extract foods
            # Simple parsing using 'vs' or 'and'
            original_msg = message
            message = message.lower().replace('compare', '').strip()
            
            if ' vs ' in message:
                parts = message.split(' vs ')
            elif ' and ' in message:
                parts = message.split(' and ')
            elif ' or ' in message:
                parts = message.split(' or ')
            else:
                return "Please format as: 'compare [food1] vs [food2]'"
                
            if len(parts) < 2:
                 return "Please compare exactly two foods, e.g., 'compare apple vs banana'"
                 
            food1 = parts[0].strip()
            food2 = parts[1].strip()
            
            comparison = compare_foods(food1, food2, user)
            
            if not comparison:
                return "Sorry, I couldn't compare those foods right now."
                
            # Format response
            res = f"Food Comparison: {food1.title()} VS {food2.title()}\n\n"
            res += f"🏆 **Winner: {comparison.get('winner', 'Unknown')}**\n"
            res += f"Scores: {comparison.get('health_score_food1', '?')}/10 vs {comparison.get('health_score_food2', '?')}/10\n\n"
            res += f"💡 {comparison.get('reason', '')}\n\n"
            res += f"✅ {food1.title()}: {comparison.get('food1_benefits', '')}\n"
            res += f"✅ {food2.title()}: {comparison.get('food2_benefits', '')}"
            
            return res
            
        except Exception as e:
            logger.error(f"Error in comparison: {e}")
            return "Error comparing foods. Try 'compare apple vs orange'"

    def handle_meal_plan(self, message, user):
        """Handle meal plan generation"""
        try:
            # Extract duration
            duration = "1 day" # Default
            
            if '3 day' in message: 
                duration = "3 days"
            elif '5 day' in message: 
                duration = "5 days"
            elif '7 day' in message or 'week' in message: 
                duration = "7 days"
            elif 'month' in message:
                duration = "4 weeks"
                
            # Notify user it takes time
            # send_whatsapp_message(user.whatsapp_number, "Generating your specialized meal plan... give me a moment!") 
            # Note: We can't easily send an async message here without a task queue, but we return the response synchronously.
            # If it takes too long (>15s), Twilio might timeout. OpenAI is usually fast enough for simple plans.
            
            plan = generate_meal_plan(duration, user)
            return plan
            
        except Exception as e:
            logger.error(f"Error in meal plan: {e}")
            return "Could not generate meal plan. Try 'meal plan for 3 days'."
    
    def chat_response(self, message, user):
        """General AI chat response"""
        
        try:
            # Get recent chat history for context
            recent_chats = ChatHistory.objects.filter(user=user).order_by('-created_at')[:5]
            
            messages = []
            
            # Add recent history (reversed to chronological order)
            for chat in reversed(recent_chats):
                messages.append({'role': 'user', 'content': chat.message})
                messages.append({'role': 'assistant', 'content': chat.response})
            
            # Add current message
            messages.append({'role': 'user', 'content': message})
            
            # Get AI response
            ai_response = chat_with_ai(messages, user)
            
            return ai_response.get('content', "I'm not sure how to help with that. Try asking about your meals or nutrition!")
        
        except Exception as e:
            logger.error(f"Error in chat response: {e}")
            return "I'm having trouble understanding. Try asking about your meals or type 'help' for commands!"
    
    def get_today_summary(self, user):
        """Get summary of today's meals"""
        
        today_meals = MealLog.objects.filter(user=user, date=date.today())
        
        if not today_meals.exists():
            return f"No meals logged today, {user.name}. Send your first meal when ready."
        
        total_calories = sum(m.calories for m in today_meals)
        total_protein = sum(m.protein for m in today_meals)
        total_carbs = sum(m.carbs for m in today_meals)
        total_fats = sum(m.fats for m in today_meals)
        
        response = f"""Today's summary - {user.name}

Meals logged: {today_meals.count()}

Totals:
Calories: {total_calories}/{user.calorie_target or '?'}
Protein: {total_protein}/{user.protein_target or '?'}g
Carbs: {total_carbs}g
Fat: {total_fats}g

Recent meals:
"""
        
        for meal in today_meals[:3]:
            response += f"\n• {meal.meal_description[:40]}... ({meal.calories} cal)"
        
        cal_pct = int((total_calories / user.calorie_target * 100)) if user.calorie_target else 0
        response += f"\n\nProgress: {cal_pct}% of daily calorie target"
        
        return response
    
    def get_help_message(self, user):
        """Return help message"""
        
        return f"""Available commands:

- Send a food photo for analysis
- Describe what you ate (e.g., "grilled chicken with rice")
- Type "today" for daily summary
- Ask nutrition questions

Your targets:
Calories: {user.calorie_target or 'Not set'}/day
Protein: {user.protein_target or 'Not set'}g/day"""
    
    def get_progress_message(self, current, target):
        """Get progress message based on current vs target"""
        if not target:
            return ""
        
        progress = (current / target) * 100
        
        if progress < 80:
            return "On track"
        elif progress <= 110:
            return "Target reached"
        else:
            return "Over target"


# For direct URL routing (non-DRF)


@csrf_exempt
def whatsapp_webhook(request):
    """Simple function-based view for webhook"""
    
    if request.method == 'POST':
        view = WhatsAppWebhookView.as_view()
        return view(request)
    else:
        return HttpResponse("Cal AI WhatsApp Webhook is running! 🤖", status=200)
