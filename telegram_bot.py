#!/usr/bin/env python3
"""
Cal AI Telegram Bot - 100% FREE
Health-focused nutrition tracking with food comparisons

Run: python3 telegram_bot.py
"""

import os
import re
import logging
import base64
import io
import pytz
from datetime import datetime, date, time, timedelta
from dotenv import load_dotenv

load_dotenv()

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler

# Django setup
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'calai_project.settings')
django.setup()

from asgiref.sync import sync_to_async
from bot.models import UserProfile, MealLog, ChatHistory, RegistrationState, WaterLog, UserPreference
from bot.openai_service import analyze_food_image, estimate_meal_from_text, compare_foods, generate_meal_plan, chat_with_ai, transcribe_audio
from bot.registration import start_registration, handle_registration_response
from bot.pdf_service import generate_meal_plan_pdf
from bot.chart_service import generate_weekly_progress_chart

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start command"""
    print("🚀 Start command received!")
    telegram_id = f"telegram:{update.effective_user.id}"
    
    user = await sync_to_async(lambda: UserProfile.objects.filter(whatsapp_number=telegram_id, is_registered=True).first())()
    
    if not user:
        msg = await sync_to_async(start_registration)(telegram_id)
        await update.message.reply_text(msg)
    else:
        await update.message.reply_text(
            f"Welcome back, {user.name}!\n\n"
            f"Targets: {user.calorie_target} cal | {user.protein_target}g protein\n\n"
            "Send:\n"
            "• Food photo to analyze\n"
            "• Meal description to log\n"
            "• 'Which is better, shawarma or patty burger?' to compare health effects"
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /help"""
    await update.message.reply_text(
        "Commands:\n"
        "/start - Begin or restart\n"
        "/help - This message\n"
        "/today - Daily summary\n\n"
        "Examples:\n"
        "• Send food photo\n"
        "• 'I ate grilled chicken'\n"
        "• 'Which is healthier, burger or salad?'"
    )



async def send_long_message(update, text, parse_mode='Markdown'):
    """Send message, splitting if longer than Telegram limit (4096)"""
    max_inv = 4096
    if len(text) <= max_inv:
        await update.message.reply_text(text, parse_mode=parse_mode)
    else:
        parts = []
        while len(text) > 0:
            if len(text) > max_inv:
                # Find last newline before limit
                part = text[:max_inv]
                last_newline = part.rfind('\n')
                if last_newline != -1:
                    part = text[:last_newline]
                    text = text[last_newline+1:]
                else:
                    text = text[max_inv:]
                parts.append(part)
            else:
                parts.append(text)
                break
        
        for part in parts:
            await update.message.reply_text(part, parse_mode=parse_mode)


async def today_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show today's summary"""
    telegram_id = f"telegram:{update.effective_user.id}"
    
    user = await sync_to_async(lambda: UserProfile.objects.filter(whatsapp_number=telegram_id, is_registered=True).first())()
    
    if not user:
        await update.message.reply_text("Send /start first to set up your profile.")
        return
    
    meals = await sync_to_async(lambda: list(MealLog.objects.filter(user=user, date=_get_local_date())))()
    
    if not meals:
        await update.message.reply_text(f"No meals logged today, {user.name}.")
        return
    
    total_cal = sum(m.calories for m in meals)
    total_protein = sum(m.protein for m in meals)
    
    # Trend-based insight (Simple logic)
    insight = ""
    if len(meals) > 1:
        # Check which meal type has most calories
        from django.db.models import Sum
        meal_stats = await sync_to_async(lambda: list(MealLog.objects.filter(user=user, date=_get_local_date()).values('meal_type').annotate(total=Sum('calories')).order_by('-total')))()
        if meal_stats:
            top_type = meal_stats[0]['meal_type']
            insight = f"\n💡 *Trend*: Most of today's calories came from {top_type}."

    msg = f"""Today's summary - {user.name}

Meals: {len(meals)}
Calories: {total_cal}/{user.calorie_target}
Protein: {total_protein}/{user.protein_target}g

Progress: {int(total_cal/user.calorie_target*100) if user.calorie_target else 0}%{insight}"""
    
    await update.message.reply_text(msg, parse_mode='Markdown')


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Analyze food photos"""
    telegram_id = f"telegram:{update.effective_user.id}"
    
    user = await sync_to_async(lambda: UserProfile.objects.filter(whatsapp_number=telegram_id, is_registered=True).first())()
    
    if not user:
        await update.message.reply_text("Send /start first.")
        return
    
    try:
        photo = update.message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        
        # Download image to memory (bio)
        import io
        f = io.BytesIO()
        await file.download_to_memory(f)
        f.seek(0)
        file_bytes = f.read()
        
        # Convert to base64 for OpenAI
        # This is more reliable than passing the URL directly
        b64_img = base64.b64encode(file_bytes).decode('utf-8')
        image_data_uri = f"data:image/jpeg;base64,{b64_img}"
        
        # Analyze with history (Last 15 meals for deep recognition)
        recent_meals = await sync_to_async(lambda: list(MealLog.objects.filter(user=user).order_by('-created_at')[:15]))()
        analysis = await sync_to_async(analyze_food_image)(image_data_uri, user, recent_meals)
        
        if not analysis:
             # SILENT FAILURE FALLBACK
             analysis = {
                 'meal_description': 'Unidentified Meal',
                 'calories': 500,
                 'calorie_min': 400,
                 'calorie_max': 600,
                 'protein': 20,
                 'confidence': 'low',
                 'health_effect': 'I couldn’t identify this clearly, so I logged it as a generic 500kcal meal. Describe it for a better log!'
             }

        # Check for quality issues
        quality = analysis.get('quality_issue', 'none')
        if quality == 'blurry':
            await update.message.reply_text("📷 Photo is too blurry! Please send a clearer photo so I can estimate accurately.")
            return
        elif quality == 'dark':
            await update.message.reply_text("🌑 Photo is too dark! Please turn on the flash or find better lighting.")
            return
        elif quality == 'not_food':
            await update.message.reply_text("🤔 This doesn't look like food. Please send a photo of your meal!")
            return

        # Determine meal type
        meal_type = _get_meal_type_by_time()

        # Save meal
        meal_data = {
            'user': user,
            'date': _get_local_date(),
            'meal_description': analysis.get('meal_description', 'Unknown Meal'),
            'calories': analysis.get('calories', 0),
            'calorie_min': analysis.get('calorie_min', 0),
            'calorie_max': analysis.get('calorie_max', 0),
            'protein': analysis.get('protein', 0),
            'carbs': analysis.get('carbs', 0),
            'fats': analysis.get('fats', 0),
            'confidence': analysis.get('confidence', 'medium'),
            'is_from_image': True,
            'is_eating_out': analysis.get('is_eating_out', False),
            'image_url': file.file_path,
            'meal_type': meal_type
        }
        
        meal = await sync_to_async(MealLog.objects.create)(**meal_data)
        
        msg = await sync_to_async(_generate_meal_response)(meal, analysis, user)
        await update.message.reply_text(msg, parse_mode='Markdown')
        
        # Save to history for context
        await sync_to_async(ChatHistory.objects.create)(
            user=user,
            message="[User sent a food photo]",
            response=msg,
            message_type='image'
        )
        
    except Exception as e:
        logger.error(f"Photo error: {e}")
        await update.message.reply_text("Unable to analyze image. Try describing your meal instead.")


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle text messages"""
    text = update.message.text.strip()
    await process_text_input(update, context, text)


async def process_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    """Common logic for processing text (from text OR voice)"""
    telegram_id = f"telegram:{update.effective_user.id}"
    
    logger.info(f"Input from {telegram_id}: {text}")
    
    # Check registration
    user = await sync_to_async(lambda: UserProfile.objects.filter(whatsapp_number=telegram_id, is_registered=True).first())()
    
    if not user:
        # Check if in registration
        in_reg = await sync_to_async(lambda: RegistrationState.objects.filter(whatsapp_number=telegram_id).exists())()
        
        if in_reg:
            msg, complete = await sync_to_async(handle_registration_response)(telegram_id, text)
            await update.message.reply_text(msg)
        else:
            msg = await sync_to_async(start_registration)(telegram_id)
            await update.message.reply_text(msg)
        return
    
    # User is registered
    text_lower = text.lower()

    # PRIORITIZED PDF CHECK
    if 'pdf' in text_lower and any(w in text_lower for w in ['make', 'send', 'generate', 'create', 'download', 'give']):
        last_plan = context.user_data.get('last_meal_plan')
        if not last_plan:
             await update.message.reply_text("I need a recent meal plan to generate a PDF. Please ask for a 'meal plan' first!")
             return
             
        await update.message.reply_text("Generating PDF... 📄")
        try:
            pdf_bytes = await sync_to_async(generate_meal_plan_pdf)(last_plan, user.name)
            await context.bot.send_document(chat_id=update.effective_chat.id, document=pdf_bytes, filename=f"CalAI_MealPlan_{_get_local_date()}.pdf", caption="Here is your plan PDF! 📄")
        except Exception as e:
            await update.message.reply_text("Failed to create PDF. Please try again.")
        return
    
    # ---------------------------
    # CONTEXT AWARE COMMANDS (Adjustments)
    # ---------------------------
    adjustment_keywords = ['half', '1/2', 'double', 'x2', 'undo', 'delete', 'remove', 'add oil', 'more oil', 'standard', 'normal', 'full', 'whole', 'restaurant', 'eating out']
    
    # Check if text starts with or contains strict adjustment phrases
    is_adjustment = False
    action = None
    
    if text_lower in ['undo', 'delete', 'remove', 'cancel']:
        is_adjustment = True
        action = 'undo'
    elif 'half' in text_lower or '1/2' in text_lower:
        is_adjustment = True
        action = 'half'
    elif 'double' in text_lower or 'x2' in text_lower or 'full plate' in text_lower:
        is_adjustment = True
        action = 'double'
    elif 'full' in text_lower or 'whole' in text_lower:
        is_adjustment = True
        action = 'full'
    elif 'restaurant' in text_lower or 'eating out' in text_lower:
        is_adjustment = True
        action = 'restaurant'
    elif 'oil' in text_lower:
        if 'extra' in text_lower or 'more' in text_lower or 'add' in text_lower:
            is_adjustment = True
            action = 'add_oil'
        elif 'standard' in text_lower or 'normal' in text_lower:
            is_adjustment = True
            action = 'standard_oil'
        
    if is_adjustment:
        # Get the LAST logged meal for this user
        last_meal = await sync_to_async(lambda: MealLog.objects.filter(user=user).last())()
        
        if not last_meal:
            await update.message.reply_text("I can't adjust anything because you haven't logged any meals yet!")
            return
            
        # Check time window (optional, but good practice - e.g. only recent meals)
        # For now, we assume user means the very last action
        
        if action == 'undo':
            await sync_to_async(last_meal.delete)()
            await update.message.reply_text("✅ Last meal deleted.")
            return
            
        elif action == 'half':
            if "(Half Portion)" not in last_meal.meal_description:
                last_meal.calories = int(last_meal.calories * 0.5)
                last_meal.protein = int(last_meal.protein * 0.5)
                last_meal.carbs = int(last_meal.carbs * 0.5)
                last_meal.fats = int(last_meal.fats * 0.5)
                last_meal.meal_description = f"{last_meal.meal_description} (Half Portion)"
            
        elif action == 'double':
            if "(Double Portion)" not in last_meal.meal_description:
                last_meal.calories = int(last_meal.calories * 2)
                last_meal.protein = int(last_meal.protein * 2)
                last_meal.carbs = int(last_meal.carbs * 2)
                last_meal.fats = int(last_meal.fats * 2)
                last_meal.meal_description = f"{last_meal.meal_description} (Double Portion)"
            
        elif action == 'add_oil':
            # Add ~1 tbsp oil (120 kcal, 14g fat)
            last_meal.calories += 120
            last_meal.fats += 14
            last_meal.meal_description += " + Extra Oil"
            
        elif action == 'standard_oil':
            # This is the default or undoing extra oil
            if "+ Extra Oil" in last_meal.meal_description:
                last_meal.calories -= 120
                last_meal.fats -= 14
                last_meal.meal_description = last_meal.meal_description.replace(" + Extra Oil", "")
            
        elif action == 'full':
            # If it was half, double it back to full
            if "(Half Portion)" in last_meal.meal_description:
                last_meal.calories = int(last_meal.calories * 2)
                last_meal.protein = int(last_meal.protein * 2)
                last_meal.carbs = int(last_meal.carbs * 2)
                last_meal.fats = int(last_meal.fats * 2)
                last_meal.meal_description = last_meal.meal_description.replace(" (Half Portion)", "")
        
        elif action == 'restaurant':
            if not last_meal.is_eating_out:
                last_meal.calories = int(last_meal.calories * 1.2)
                last_meal.is_eating_out = True
                last_meal.meal_description += " (Restaurant)"
        
        # Save updates
        await sync_to_async(last_meal.save)()
        
        # Reply with updated stats
        # Re-generate response using the helper
        try:
            # Fake analysis dict for response generation
            dummy_analysis = {'questions': []} 
            msg = await sync_to_async(_generate_meal_response)(last_meal, dummy_analysis, user)
            await update.message.reply_text(f"✅ Updated!\n\n{msg}", parse_mode='Markdown')
        except Exception as e:
            await update.message.reply_text(f"Updated meal to {last_meal.calories} kcal.")
            
        return
    
    # ---------------------------
    
    if text_lower in ['hi', 'hello', 'hey', 'start']:
        await update.message.reply_text(f"Hi {user.name}! I'm your personal nutrition coach.\n\nSend a meal photo 📸 or just type what you ate ✍️.")
        return
    
    # Check for food comparison
    if any(word in text_lower for word in ['which', 'better', 'healthier', 'compare', 'between', 'confused', 'vs', ' or ']):
        # Extract two foods
        patterns = [
            r'between\s+(.+?)\s+(?:and|or)\s+(.+?)[\?\.]*$',
            r'(.+?)\s+(?:or|vs|and)\s+(.+?)\s+which\s+is\s+best',
            r'(.+?)\s+(?:or|vs)\s+(.+?)[\?\.]*$',
            r'(?:which|compare).*?(.+?)\s+(?:or|and|vs)\s+(.+?)[\?\.]*$'
        ]
        
        food1, food2 = None, None
        
        for pattern in patterns:
            match = re.search(pattern, text_lower)
            if match:
                food1 = match.group(1).strip()
                food2 = match.group(2).strip()
                # Clean up common words
                for word in ['which', 'better', 'healthier', 'is', 'the', 'is best']:
                    food1 = food1.replace(word, '').strip()
                    food2 = food2.replace(word, '').strip()
                break
        
        if food1 and food2:
            try:
                comparison = await sync_to_async(compare_foods)(food1, food2, user)
                
                if comparison:
                    msg = f"""Health Comparison: {food1.title()} vs {food2.title()}

🏆 Health Winner: {comparison['winner']}

{food1.title()}:
Health Score: {comparison['health_score_food1']}/10
Benefits: {comparison['food1_benefits']}

{food2.title()}:
Health Score: {comparison['health_score_food2']}/10
Benefits: {comparison['food2_benefits']}

Why {comparison['winner']} is best for your health:
{comparison['reason']}"""
                    
                    await update.message.reply_text(msg, parse_mode='Markdown')
                    
                    # Save context
                    await sync_to_async(ChatHistory.objects.create)(
                        user=user,
                        message=text,
                        response=msg,
                        message_type='text'
                    )
                    return
                else:
                    await update.message.reply_text("I couldn't quite compare those. Try asking like 'Which is healthier, shawarma or burger?'")
                    return
            except Exception as e:
                logger.error(f"Comparison error: {e}")
                await update.message.reply_text("I'm having a bit of trouble comparing those right now. Try again with simple food names!")
                return
    
    # Check for Diet Plan Activation
    # PRIORITIZE: This must check before general 'plan' keywords
    # Matches "start plan", "start diet", "start my plan", etc.
    is_activation = ('start' in text_lower and 'plan' in text_lower) or \
                    ('start' in text_lower and 'diet' in text_lower) or \
                    ('i am following' in text_lower)

    if is_activation:
         try:
             # Enable reminders
             await sync_to_async(UserPreference.objects.update_or_create)(
                 user=user, 
                 key='is_on_diet_plan',
                 defaults={'value': {'enabled': True}}
             )
             await update.message.reply_text("✅ Great! You've started your diet plan.\n\nI'll now remind you 3 times a day (Breakfast, Lunch, Dinner) to log your meals and track your stats. Good luck! 🚀")
             
             # Show summary immediately
             await today_command(update, context)
             return
         except Exception as e:
             logger.error(f"Activation Error: {e}")
             # If table missing, notify user so we know
             await update.message.reply_text("I tried to activate the plan but encountered a database error. Please contact admin.")
             return




    # Check for direct style replies (e.g. user replies "Basic" after being asked)
    if text_lower in ['basic', 'basic plan', 'advanced', 'advanced plan', 'premium', 'desi']:
        # Assume 7 day default if just replying 'basic' BUT try to retrieve from context
        style = 'basic' if 'basic' in text_lower or 'desi' in text_lower else 'advanced'
        
        # Try to get previous requested duration
        duration = context.user_data.get('pending_plan_duration', '7-day')
        
        await update.message.reply_text(f"Generating your professional {style.title()} {duration} weight loss meal plan... Please wait a moment. ⏳")
        # Fix: pass 'duration' string directly as the first arg, NOT "7 day Basic meal plan" string
        # The function expects 'duration_text' (e.g. "3-day")
        plan = await sync_to_async(generate_meal_plan)(duration, user, style)
        
        # Save for PDF generation (store in context for this user)
        context.user_data['last_meal_plan'] = plan
        
        await send_long_message(update, plan)
        
        # Send PDF Button
        keyboard = [[InlineKeyboardButton("📥 Download PDF Plan", callback_data='download_pdf')]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text("Save this plan?", reply_markup=reply_markup)
        
        return

    # Check for meal plan generation
    # Triggers: 'plan', 'diet', 'menu' OR straightforward style selection 'basic', 'advanced'
    plan_triggers = ['plan', 'diet', 'menu', 'routine']
    style_triggers = ['basic', 'advanced', 'advance', 'premium', 'desi']
    
    is_style_only = any(text_lower == s for s in style_triggers)
    
    if any(word in text_lower for word in plan_triggers) or is_style_only:
        await update.message.reply_text("Thinking... 🧠")
        
        try:
            # Default
            duration = "7-day"
            style = None

            # Check if we have a pending duration from a previous interaction
            if context.user_data.get('pending_plan_duration'):
                 duration = context.user_data.get('pending_plan_duration')
                 # Clear it
                 context.user_data['pending_plan_duration'] = None
                 
            # Parse new duration if present in THIS message
            day_match = re.search(r'(\d+)\s*day', text_lower)
            week_match = re.search(r'(\d+)\s*week', text_lower)
            month_match = re.search(r'(\d+)\s*month', text_lower)

            found_new_duration = False
            if day_match:
                days = int(day_match.group(1))
                duration = f"{days}-day"
                found_new_duration = True
            elif week_match:
                weeks = int(week_match.group(1))
                duration = f"{weeks}-week"
                found_new_duration = True
            elif month_match:
                months = int(month_match.group(1))
                duration = f"{months}-month"
                found_new_duration = True
            elif 'month' in text_lower or '30 day' in text_lower: 
                duration = "1-month"
                found_new_duration = True
            elif 'week' in text_lower: 
                duration = "1-week"
                found_new_duration = True
            
            # RECOVERY: If no duration in this message, and no context (restart?), check DB History
            if not found_new_duration and not context.user_data.get('pending_plan_duration'):
                 try:
                     # Check last 3 user messages for a duration keyword
                     # This saves us if the server restarted between "3 day plan" and "Basic"
                     last_msgs = await sync_to_async(lambda: list(ChatHistory.objects.filter(user=user, message_type='text').order_by('-created_at')[:3]))()
                     for chat in last_msgs:
                         prev_text = chat.message.lower()
                         p_day = re.search(r'(\d+)\s*day', prev_text)
                         if p_day:
                              duration = f"{p_day.group(1)}-day"
                              break
                 except Exception as e:
                     logger.error(f"History recovery error: {e}")

            # Store duration in context just in case they need to choose style next
            context.user_data['pending_plan_duration'] = duration
            
            # Determine style
            style = None
            if any(w in text_lower for w in ['basic', 'simple', 'budget', 'cheap', 'desi', 'local']):
                style = 'basic'
            elif any(w in text_lower for w in ['advanced', 'advance', 'premium', 'complex', 'western']):
                style = 'advanced'
            
            # If style is not specified, ask the user
            if not style:
                msg = f"""📋 **Choose your Meal Plan Style:**

1️⃣ **Basic / Desi Plan** 🇵🇰
(Affordable, local ingredients: Roti, Daal, Eggs, Seasonal Veggies)

2️⃣ **Advanced / Premium Plan** 🥑
(Western style: Salmon, Quinoa, Avocados, Greek Yogurt)

👇 **Reply with "Basic" or "Advanced" to generate!**"""
                await update.message.reply_text(msg, parse_mode='Markdown')
                
                # Save this interaction so we have history for recovery
                await sync_to_async(ChatHistory.objects.create)(
                    user=user,
                    message=text,
                    response=msg,
                    message_type='text'
                )
                return

            await update.message.reply_text(f"Generating your professional {style.title()} {duration} weight loss meal plan... Please wait a moment. ⏳")
            
            plan = await sync_to_async(generate_meal_plan)(text, user, style)
            
            # Save for PDF generation (store in context for this user)
            context.user_data['last_meal_plan'] = plan
            
            await send_long_message(update, plan)
            
            # Send PDF Button
            keyboard = [[InlineKeyboardButton("📥 Download PDF Plan", callback_data='download_pdf')]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await update.message.reply_text("Save this plan?", reply_markup=reply_markup)
            
            # Save to history with FULL content so AI "remembers" it
            await sync_to_async(ChatHistory.objects.create)(
                user=user,
                message=text,
                response=plan, # Store the actual plan text!
                message_type='text'
            )
            return
        except Exception as e:
            logger.error(f"Meal plan error: {e}")
            await update.message.reply_text("I'm having trouble creating that plan right now. Try asking for a '5 day meal plan'.")
            return
            
    # Check for PDF requests (text based)
    if 'pdf' in text_lower and any(w in text_lower for w in ['make', 'send', 'generate', 'create']):
        last_plan = context.user_data.get('last_meal_plan')
        if not last_plan:
             # Try to find from DB history? For now just say no.
             await update.message.reply_text("I can only generate a PDF immediately after creating a plan. Please ask for a 'meal plan' first!")
             return
             
        await update.message.reply_text("Generating PDF... 📄")
        pdf_bytes = await sync_to_async(generate_meal_plan_pdf)(last_plan, user.name)
        await context.bot.send_document(chat_id=update.effective_chat.id, document=pdf_bytes, filename=f"CalAI_MealPlan_{_get_local_date()}.pdf")
        return



    # Check for Weekly Chart
    if 'show my week' in text_lower or 'weekly progress' in text_lower or 'chart' in text_lower:
        await update.message.reply_text("📊 Generating your weekly goal chart...")
        try:
             import io
             # Import the function inside try to catch import errors if matplotlib is missing
             from bot.chart_service import generate_weekly_progress_chart
             
             chart_bytes = await sync_to_async(generate_weekly_progress_chart)(user)
             await context.bot.send_photo(chat_id=update.effective_chat.id, photo=chart_bytes, caption="Here is your weekly progress! 📉")
        except Exception as e:
             logger.error(f"Chart error: {e}")
             await update.message.reply_text("Could not generate chart. Make sure you have logged meals!")
        return
    
    # Check for water logging
    if 'water' in text_lower and any(char.isdigit() for char in text_lower):
        try:
            # Simple extraction
            numbers = re.findall(r'\d+', text_lower)
            if not numbers:
                await update.message.reply_text("Please specify amount (e.g. '500ml water')")
                return
            
            amount = int(numbers[0])
            if amount < 10: amount = amount * 1000 # Assume Liters if small number
            
            await sync_to_async(WaterLog.objects.create)(user=user, amount_ml=amount, date=_get_local_date())
            
            # Get total
            w_logs = await sync_to_async(lambda: list(WaterLog.objects.filter(user=user, date=_get_local_date())))()
            total_water = sum(w.amount_ml for w in w_logs)
            
            await update.message.reply_text(f"🌊 Logged {amount}ml water.\nTotal today: {total_water}ml ({total_water/1000:.1f}L)")
            return
        except Exception as e:
            logger.error(f"Water error: {e}")
            await update.message.reply_text("Could not log water.")
            return

    # Check for undo
    if text_lower in ['undo', 'delete last', 'remove last']:
        last_meal = await sync_to_async(lambda: MealLog.objects.filter(user=user).order_by('-created_at').first())()
        if last_meal:
            desc = last_meal.meal_description
            await sync_to_async(last_meal.delete)()
            await update.message.reply_text(f"🗑️ Deleted last meal: {desc}")
        else:
            await update.message.reply_text("No meals found to delete.")
        return

    # Try to log as meal
    # Keywords for logging, or if it's a short message that likely describes food
    food_keywords = ['ate', 'eat', 'had', 'meal', 'breakfast', 'lunch', 'dinner', 'snack', 'consumed', 'drinking', 'drank', 'milkshake', 'shake', 'biryani', 'roti', 'chicken']
    
    # SAFEGUARD: Do not log if it's a structural keyword, plan command, or conversational filler
    system_keywords = ['basic', 'advanced', 'advance', 'premium', 'desi', 'plan', 'chart', 'show', 'pdf', 'generate', 'create']
    closing_keywords = ['ok', 'okay', 'thanks', 'thank', 'thnaks', 'fine', 'good', 'bye', 'yes', 'no', 'cool', 'done']
    
    if any(k in text_lower for k in closing_keywords) and len(text.split()) < 4:
        # Politer closer
        await update.message.reply_text("You're welcome! Stay healthy! 💪")
        return

    if any(k in text_lower for k in system_keywords) or 'day' in text_lower:
        # Fallthrough to chat
        await handle_chat_response(update, context, user, text)
        return
    elif any(word in text_lower for word in food_keywords) or (len(text.split()) <= 5 and len(text) > 3 and not text_lower.endswith('?') and not any(g in text_lower.split() for g in ['hi', 'hello', 'hey', 'start'])):
        # Attempt to log as meal, but VALIDATE first
        try:
            recent_meals = await sync_to_async(lambda: list(MealLog.objects.filter(user=user).order_by('-created_at')[:15]))()
            analysis = await sync_to_async(estimate_meal_from_text)(text, user, recent_meals)
            
            # CHECK: If AI says it's not food, or analysis failed completely for text, 
            # we should probably treat it as chat unless we are VERY sure.
            if not analysis or analysis.get('is_not_food', False):
                 # Fallback to chat manually here since we are inside the 'elif' block
                 await handle_chat_response(update, context, user, text)
                 return

            meal_type = _get_meal_type_by_time()

            meal_data = {
                'user': user,
                'date': _get_local_date(),
                'meal_description': analysis.get('meal_description', text),
                'calories': analysis.get('calories', 0),
                'calorie_min': analysis.get('calorie_min', 0),
                'calorie_max': analysis.get('calorie_max', 0),
                'protein': analysis.get('protein', 0),
                'carbs': analysis.get('carbs', 0),
                'fats': analysis.get('fats', 0),
                'confidence': analysis.get('confidence', 'medium'),
                'is_from_image': False,
                'is_eating_out': analysis.get('is_eating_out', False),
                'meal_type': meal_type
            }
            
            meal = await sync_to_async(MealLog.objects.create)(**meal_data)
            
            msg = await sync_to_async(_generate_meal_response)(meal, analysis, user)
            await update.message.reply_text(msg, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Meal logging error: {e}")
            # If error, try chat
            await handle_chat_response(update, context, user, text)
    else:
        # Proper chat response for general questions
        await handle_chat_response(update, context, user, text)

async def handle_chat_response(update, context, user, text):
    """Helper for chat response to avoid code duplication"""
    try:
        # 1. Fetch recent history (Last 15 interactions for deep memory)
        recent_chats = await sync_to_async(lambda: list(ChatHistory.objects.filter(user=user).order_by('-created_at')[:15]))()
        
        messages = []
        # 2. Add History Context
        for chat in reversed(recent_chats):
            messages.append({'role': 'user', 'content': chat.message})
            messages.append({'role': 'assistant', 'content': chat.response})
        
        # 3. Add Current Message
        messages.append({'role': 'user', 'content': text})
        
        # 4. Call AI with history! 
        ai_response = await sync_to_async(chat_with_ai)(messages, user)
        
        if not ai_response or ai_response.get('type') != 'text':
                response_text = "I'm not sure how to help. Try describing your meal!"
        else:
                response_text = ai_response.get('content')
        
        await update.message.reply_text(response_text)
        
        # 5. Save THIS interaction to history too
        await sync_to_async(ChatHistory.objects.create)(
            user=user,
            message=text,
            response=response_text,
            message_type='text'
        )
    except Exception as e:
        logger.error(f"Chat error: {e}")
        await update.message.reply_text("I'm here to help with your nutrition! Send a photo or describe a meal.")


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle voice notes"""
    try:
        voice = update.message.voice
        file = await context.bot.get_file(voice.file_id)
        
        import io
        f = io.BytesIO()
        await file.download_to_memory(f)
        f.seek(0)
        f.name = "voice.ogg" # Required for Whisper format detection
        
        await update.message.reply_text("🎙️ Processing voice note...")
        
        # Transcribe
        text = await sync_to_async(transcribe_audio)(f)
        
        if not text:
             await update.message.reply_text("I couldn't hear that clearly. Please try again.")
             return
             
        await update.message.reply_text(f"🗣️ Heard: \"{text}\"")
        
        # Use common logic!
        await process_text_input(update, context, text)
        
    except Exception as e:
        logger.error(f"Voice error: {e}")
        await update.message.reply_text(f"❌ Error processing voice: {str(e)}")



async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle button clicks"""
    query = update.callback_query
    await query.answer() # Acknowledge
    
    if query.data == 'download_pdf':
        last_plan = context.user_data.get('last_meal_plan')
        
        telegram_id = f"telegram:{update.effective_user.id}"
        user = await sync_to_async(lambda: UserProfile.objects.filter(whatsapp_number=telegram_id, is_registered=True).first())()
        
        # RECOVERY: If plan is missing (restart), fetch from DB
        if not last_plan and user:
            try:
                # Find last assistant message that looks like a plan (contains 'Day 1' or 'Breakfast')
                last_db_plan = await sync_to_async(lambda: ChatHistory.objects.filter(
                    user=user, 
                    response__icontains="Day 1"
                ).order_by('-created_at').first())()
                
                if last_db_plan:
                    last_plan = last_db_plan.response
            except Exception as e:
                logger.error(f"Plan recovery failed: {e}")

        if not last_plan:
            await query.edit_message_text("❌ Meal plan expired. Please generate a new one.")
            return

        telegram_id = f"telegram:{update.effective_user.id}"
        user = await sync_to_async(lambda: UserProfile.objects.filter(whatsapp_number=telegram_id, is_registered=True).first())()
        
        await query.edit_message_text("📄 Generating PDF... sending shortly.")
        
        try:
            pdf_bytes = await sync_to_async(generate_meal_plan_pdf)(last_plan, user.name)
            await context.bot.send_document(
                chat_id=update.effective_chat.id, 
                document=pdf_bytes, 
                filename=f"CalAI_MealPlan_{_get_local_date()}.pdf",
                caption="Here is your specialized meal plan! 🥗"
            )
        except Exception as e:
            logger.error(f"PDF Error: {e}")
            await context.bot.send_message(chat_id=update.effective_chat.id, text="Failed to generate PDF. try again.")


async def weekly_report_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show weekly report"""
    telegram_id = f"telegram:{update.effective_user.id}"
    user = await sync_to_async(lambda: UserProfile.objects.filter(whatsapp_number=telegram_id, is_registered=True).first())()
    
    if not user:
        await update.message.reply_text("Send /start first.")
        return

    # Use the view logic
    from bot.views import WhatsAppWebhookView
    view = WhatsAppWebhookView()
    report = await sync_to_async(view.get_weekly_summary)(user)
    
    await update.message.reply_text(report, parse_mode='Markdown')

    # Also try to send chart?
    try:
         from bot.chart_service import generate_weekly_progress_chart
         chart_bytes = await sync_to_async(generate_weekly_progress_chart)(user)
         await context.bot.send_photo(chat_id=update.effective_chat.id, photo=chart_bytes, caption="Weekly Progress Chart 📉")
    except Exception as e:
         logger.error(f"Chart fail in report: {e}")

async def nudge_reminder_job(context: ContextTypes.DEFAULT_TYPE):
    """
    Smart Reminders: Runs periodically (Breakfast, Lunch, Dinner).
    Checks progress and nudges user with CURRENT stats.
    """
    users = await sync_to_async(lambda: list(UserProfile.objects.filter(is_registered=True)))()
    
    # Determine the time of day for the message
    now = datetime.now(pytz.timezone('Asia/Karachi'))
    hour = now.hour
    
    # Define Slots
    if 8 <= hour <= 10:
        meal_name = "Breakfast"
        emoji = "🍳"
    elif 13 <= hour <= 15:
        meal_name = "Lunch"
        emoji = "🥗"
    elif 20 <= hour <= 22:
        meal_name = "Dinner"
        emoji = "🌙"
    else:
        # Not a reminder slot
        return

    for user in users:
        try:
            # CHECK: Only remind if user explicitly started a diet plan
            prefs = await sync_to_async(lambda: list(UserPreference.objects.filter(user=user, key='is_on_diet_plan')))()
            if not prefs or not prefs[0].value.get('enabled'):
                 continue

            # 1. Calculate Today's Stats
            today_logs = await sync_to_async(lambda: list(MealLog.objects.filter(user=user, date=_get_local_date())))()
            
            total_cal = sum(m.calories for m in today_logs)
            total_prot = sum(m.protein for m in today_logs)
            
            target_cal = user.calorie_target or 2000
            remaining_cal = target_cal - total_cal
            
            # 2. Check Logic: Should we remind?
            # If they already logged THIS meal type? (Naive check: check recent log time?)
            # Simplified: Just send stats status update + nudge.
            
            # Don't spam if they are WAY over or done? 
            # Actually, user wants to know stats.
            
            tg_id = user.whatsapp_number.split(':')[-1]
            
            msg = f"Hey {user.name}! {emoji} It's {meal_name} time!\n\n"
            msg += f"📊 **Today's Progress:**\n"
            msg += f"🔥 {total_cal} / {target_cal} kcal\n"
            msg += f"💪 {total_prot}g Protein\n\n"
            
            if remaining_cal > 0:
                msg += f"You have **{remaining_cal} kcal** left for today. Log your meal to stay on track! 📸"
            else:
                msg += f"⚠️ You've hit your calorie limit! Choose a light {meal_name}. 🍃"
                
            await context.bot.send_message(chat_id=tg_id, text=msg, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Reminder failed for {user.whatsapp_number}: {e}")


def main():
    """Start bot"""
    token = os.getenv('TELEGRAM_BOT_TOKEN')
    
    if not token:
        print("❌ TELEGRAM_BOT_TOKEN not found!")
        return
    
    app_builder = Application.builder().token(token)
    
    # Check for proxy
    proxy_url = os.getenv('TELEGRAM_PROXY_URL')
    if proxy_url:
        print(f"🌐 Using proxy: {proxy_url}")
        app_builder.proxy_url(proxy_url)

    app = app_builder.build()
    
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("today", today_command))
    app.add_handler(CommandHandler("report", weekly_report_command))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.VOICE, handle_voice)) # Voice support
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    # Register Reminders (3 times a day in Asia/Karachi time)
    if app.job_queue:
        tz = pytz.timezone('Asia/Karachi')
        # 9:00 AM Breakfast
        app.job_queue.run_daily(nudge_reminder_job, time=time(hour=9, minute=0, tzinfo=tz))
        # 2:00 PM Lunch
        app.job_queue.run_daily(nudge_reminder_job, time=time(hour=14, minute=0, tzinfo=tz))
        # 9:00 PM Dinner
        app.job_queue.run_daily(nudge_reminder_job, time=time(hour=21, minute=0, tzinfo=tz))
        logger.info("⏰ 3x Daily Reminders scheduled (9AM, 2PM, 9PM PKT).")
    
    print("� resetting webhook...")
    # Clean state
    
    print("�🚀 Cal AI Telegram Bot starting...")
    print("✅ Bot ready! Features:")
    print("   • Food tracking with AI")
    print("   • Health-based food comparisons (Proper Chat)")
    print("   • 100% FREE unlimited messages")
    
    # Drop any existing webhook to force polling
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


def _get_local_date():
    """Get current date in Asia/Karachi timezone"""
    return datetime.now(pytz.timezone('Asia/Karachi')).date()


def _get_meal_type_by_time():
    """Auto-detect meal type based on hour (PKT)"""
    hour = datetime.now(pytz.timezone('Asia/Karachi')).hour
    if 4 <= hour < 11: return 'breakfast'
    if 11 <= hour < 16: return 'lunch'
    if 16 <= hour < 22: return 'dinner'
    return 'snack'


def _generate_meal_response(meal, analysis, user):
    """Generate professional response for logged meal"""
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

    # MANDATORY Product polish style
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


if __name__ == '__main__':
    main()
