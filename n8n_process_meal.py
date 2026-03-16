import os
import django
import json
import re
from datetime import date, datetime
import pytz

# 1. Setup Django Environment
# Ensure these match your project structure
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'calai_project.settings')
django.setup()

from bot.models import UserProfile, MealLog, ChatHistory, UserPreference
from bot.openai_service import analyze_food_image, estimate_meal_from_text, chat_with_ai, generate_meal_plan

def _get_local_date():
    return datetime.now(pytz.timezone('Asia/Karachi')).date()

def _get_meal_type_by_time():
    hour = datetime.now(pytz.timezone('Asia/Karachi')).hour
    if 4 <= hour < 11: return 'breakfast'
    if 11 <= hour < 16: return 'lunch'
    if 16 <= hour < 22: return 'dinner'
    return 'snack'

def _generate_meal_response(meal, analysis, user):
    today_local = _get_local_date()
    today_meals = MealLog.objects.filter(user=user, date=today_local)
    total_calories = sum(m.calories for m in today_meals)
    total_protein = sum(m.protein for m in today_meals)
    
    cal_target = user.calorie_target or 2000
    prot_target = user.protein_target or 100
    
    remaining_cal = max(0, cal_target - total_calories)
    remaining_prot = max(0, prot_target - total_protein)
    
    food_name = meal.meal_description.capitalize()
    
    if meal.calorie_min and meal.calorie_max:
        cal_range = f"{meal.calorie_min}–{meal.calorie_max}"
    else:
        cal_range = f"{int(meal.calories*0.85)}–{int(meal.calories*1.15)}"

    res = f"{food_name}\n"
    res += f"Logged: {cal_range} kcal | Protein ~{meal.protein}g ({meal.confidence})\n"
    res += f"Today: {total_calories:,} / {cal_target:,} kcal\n"
    
    if total_calories >= cal_target:
        res += f"⚠️ *You are out of limit!* (Reached daily goal)\n"
    else:
        res += f"Remaining: {remaining_cal:,} kcal | {remaining_prot:,}g protein\n"
        
    res += f"\nAdjust: half | restaurant | extra oil\n\n"
    
    health_effect = analysis.get('health_effect')
    if health_effect:
        res += f"💡 *Health Effect*: {health_effect}"
        
    return res

def _handle_chat_response(text, user):
    """Helper for chat response to avoid code duplication in n8n"""
    try:
        # 1. Fetch recent history (Last 15 interactions for deep memory)
        recent_chats = list(ChatHistory.objects.filter(user=user).order_by('-created_at')[:15])
        
        messages = []
        # 2. Add History Context
        for chat in reversed(recent_chats):
            messages.append({'role': 'user', 'content': chat.message})
            messages.append({'role': 'assistant', 'content': chat.response})
        
        # 3. Add Current Message
        messages.append({'role': 'user', 'content': text})
        
        # 4. Call AI with history!
        ai_response = chat_with_ai(messages, user)
        
        if not ai_response or ai_response.get('type') != 'text':
                response_text = "I'm not sure how to help. Try describing your meal!"
        else:
                response_text = ai_response.get('content')
        
        # 5. Save THIS interaction to history
        ChatHistory.objects.create(
            user=user,
            message=text,
            response=response_text,
            message_type='text'
        )
        return response_text
    except Exception as e:
        return f"I'm here to help with your nutrition! Error: {e}"

# 2. n8n Entry Point
# n8n passes data in a list called 'items'
# Each item has a 'json' key
def process_item(item):
    data = item.get('json', {})
    text = data.get('text', '')
    telegram_id = f"telegram:{data.get('user_id')}"
    image_url = data.get('image_url') # n8n should provide the file URL or b64
    
    # Get user
    user = UserProfile.objects.filter(whatsapp_number=telegram_id, is_registered=True).first()
    if not user:
        return {"response": "User not found. Please register via Telegram first."}

    text_lower = text.lower()

    # --- Feature: Conditional Diet Plan Activation ---
    # Matches "start plan", "start diet plan", "i am following"
    if 'start' in text_lower and ('diet' in text_lower or 'plan' in text_lower) and 'following' in text_lower or ('start' in text_lower and 'plan' in text_lower):
         UserPreference.objects.update_or_create(
             user=user, 
             key='is_on_diet_plan',
             defaults={'value': {'enabled': True}}
         )
         return {"response": "✅ Great! You've started your diet plan.\n\nI'll now remind you 3 times a day (Breakfast, Lunch, Dinner) to log your meals and track your stats. Good luck! 🚀"}

    # --- Feature: Meal Plan Generation ---
    # Triggers: 'plan', 'diet', 'menu', 'advance', 'basic'
    plan_triggers = ['plan', 'diet', 'menu', 'routine']
    style_triggers = ['basic', 'advanced', 'advance', 'premium', 'desi']
    is_style_only = any(text_lower == s for s in style_triggers)
    
    if any(word in text_lower for word in plan_triggers) or is_style_only:
        # Default
        duration = "7-day"
        style = None
        
        # Parse duration
        day_match = re.search(r'(\d+)\s*day', text_lower)
        if day_match: duration = f"{day_match.group(1)}-day"
        elif 'week' in text_lower: duration = "1-week"
        
        # Determine style
        if any(w in text_lower for w in ['basic', 'simple', 'budget', 'cheap', 'desi']):
            style = 'basic'
        elif any(w in text_lower for w in ['advanced', 'advance', 'premium', 'complex', 'western']):
            style = 'advanced'
            
        if not style:
             return {"response": "📋 **Choose your Meal Plan Style:**\n\n1️⃣ **Basic / Desi Plan** 🇵🇰\n(Affordable, local ingredients)\n\n2️⃣ **Advanced / Premium Plan** 🥑\n(Western style)\n\n👇 **Reply with 'Basic' or 'Advanced' to generate!**"}

        # Generate Plan
        try:
             plan = generate_meal_plan(text, user, style)
             # Note: PDF generation requires binary handling which n8n handles differently.
             # We return the text plan first.
             return {"response": f"Generating your {duration} {style} plan...\n\n{plan}"}
        except Exception as e:
             return {"response": "Error generating plan. Please try again."}

    # --- Feature: Meal Logging & Chat ---

    # Fetch history for context
    recent_meals = list(MealLog.objects.filter(user=user).order_by('-created_at')[:15])

    # Safeguard keywords
    system_keywords = ['basic', 'advanced', 'advance', 'premium', 'desi', 'plan', 'chart', 'show', 'pdf', 'generate', 'create']
    closing_keywords = ['ok', 'okay', 'thanks', 'thank', 'thnaks', 'fine', 'good', 'bye', 'yes', 'no']
    greeting_keywords = ['hi', 'hello', 'hey', 'start']

    if text_lower in greeting_keywords:
         return {"response": f"Hi {user.name}, I'm your personal nutrition coach.\n\nSend a meal photo 📸 or just type what you ate ✍️."}

    # --- Feature: Weekly Summary ---
    if 'weekly' in text_lower or 'week' in text_lower:
        from datetime import date, timedelta
        today = date.today()
        start = today - timedelta(days=6)
        meals = MealLog.objects.filter(user=user, date__range=[start, today])
        
        daily = {start + timedelta(days=i): 0 for i in range(7)}
        for m in meals:
            daily[m.date] += m.calories
            
        total = sum(daily.values())
        avg = int(total / 7)
        
        res = f"📊 **Weekly Report**\n\n"
        for d, cals in daily.items():
            res += f"{d.strftime('%a')}: {cals} kcal\n"
            
        res += f"\nTotal: {total} kcal\nAvg: {avg} kcal/day"
        return {"response": res}

    # --- Feature: Mark Today Done ---
    if 'marked' in text_lower or ('done' in text_lower and 'today' in text_lower):
        today_meals = MealLog.objects.filter(user=user, date=date.today())
        total_cals = sum(m.calories for m in today_meals)
        return {"response": f"🏁 **Day Complete!**\n\nTotal: {total_cals} kcal.\nSee you tomorrow! 🌙"}

    # --- Feature: Update Meal ---
    if user.interaction_context and user.interaction_context.get('action') == 'update_meal':
        ctx = user.interaction_context
        meal_type = ctx.get('meal_type', 'meal')
        user.interaction_context = {}
        user.save()
        
        meal = MealLog.objects.filter(user=user, date=date.today(), meal_type=meal_type).last()
        if not meal and meal_type == 'meal':
            meal = MealLog.objects.filter(user=user, date=date.today()).last()
            
        if meal: meal.delete()
        # Proceed to log new text

    if text_lower.startswith('update') or 'change my' in text_lower:
        if ' to ' in text_lower:
            parts = text.split(' to ', 1)
            target = 'meal'
            for mt in ['breakfast', 'lunch', 'dinner', 'snack']:
                if mt in parts[0].lower(): target = mt; break
            
            new_text = parts[1]
            meal = MealLog.objects.filter(user=user, date=date.today(), meal_type=target).last()
            if not meal and target == 'meal': meal = MealLog.objects.filter(user=user, date=date.today()).last()
            if meal: meal.delete()
            text = new_text
            text_lower = text.lower()
        else:
            target = 'meal'
            if 'lunch' in text_lower: target = 'lunch'
            elif 'dinner' in text_lower: target = 'dinner'
            elif 'breakfast' in text_lower: target = 'breakfast'
            
            user.interaction_context = {'action': 'update_meal', 'meal_type': target}
            user.save()
            return {"response": f"Okay, what did you actually have for {target}? ✍️"}

    if any(k in text_lower for k in closing_keywords) and len(text.split()) < 3:
         return {"response": "You're welcome! Stay healthy! 💪"}
         
    if any(k in text_lower for k in system_keywords) and len(text.split()) < 3:
        return {"response": "Refused to log conversation as meal."}

    # Food Processing
    if image_url:
        analysis = analyze_food_image(image_url, user, recent_meals)
    else:
        # Check if text is just a chat
        analysis = estimate_meal_from_text(text, user, recent_meals)

    # Smart Fallback (New Logic)
    # If analysis says it's not food, or analysis failed for text input -> Treat as CHAT
    if not image_url and (not analysis or analysis.get('is_not_food', False)):
         chat_response = _handle_chat_response(text, user)
         return {"response": chat_response}

    # If it WAS a meal but analysis failed silently
    if not analysis:
         analysis = {
             'meal_description': text[:30] if text else 'Unidentified Meal',
             'calories': 500,
             'calorie_min': 400,
             'calorie_max': 600,
             'protein': 20,
             'confidence': 'low',
             'health_effect': 'Logged as generic meal.'
         }

    # Save to DB
    meal = MealLog.objects.create(
        user=user,
        date=_get_local_date(),
        meal_description=analysis.get('meal_description', 'Meal'),
        calories=analysis.get('calories', 0),
        calorie_min=analysis.get('calorie_min', 0),
        calorie_max=analysis.get('calorie_max', 0),
        protein=analysis.get('protein', 0),
        confidence=analysis.get('confidence', 'medium'),
        meal_type=_get_meal_type_by_time(),
        is_eating_out=analysis.get('is_eating_out', False)
    )

    response_text = _generate_meal_response(meal, analysis, user)
    
    return {
        "response": response_text,
        "meal_id": meal.id,
        "today_total": meal.calories # and more...
    }

# Main n8n loop
# In n8n "Code" node, you would use:
# return [{"json": process_item(item)} for item in items]
