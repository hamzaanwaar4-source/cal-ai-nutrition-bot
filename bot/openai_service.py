import os
import json
import logging
from openai import OpenAI
import httpx

from .models import UserPreference
logger = logging.getLogger(__name__)

# ===========================================
# TIMEOUT CONFIGURATION
# ===========================================
# Twilio webhooks timeout after ~15 seconds
# We set OpenAI timeout to 10s to fail gracefully before Twilio disconnects
# This allows us to return a proper error message to the user
OPENAI_TIMEOUT_SECONDS = 10

# Initialize OpenAI client with strict timeout
# This prevents hanging on slow API responses
client = OpenAI(
    api_key=os.getenv('OPENAI_API_KEY'),
    timeout=httpx.Timeout(
        OPENAI_TIMEOUT_SECONDS,
        connect=5.0  # 5s to establish connection
    )
)


def compare_foods(food1, food2, user_profile=None):
    """
    Compare two foods based on health benefits and recommend which one to eat
    
    Args:
        food1: First food name
        food2: Second food name
        user_profile: UserProfile instance for personalized recommendation
    
    Returns:
        dict with comparison and health-based recommendation
    """
    try:
        user_context = ""
        if user_profile:
            user_context = f"\nUser's goals: {user_profile.goal} ({user_profile.calorie_target} cal/day, {user_profile.protein_target}g protein/day). Diet: {user_profile.diet_type}."
        
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "system",
                    "content": f"""You are a nutrition and health expert. Compare TWO foods and recommend which is HEALTHIER based on overall health benefits (not just calories/protein).

Consider: vitamins, minerals, fiber, healthy fats, processed vs whole foods, satiety, energy levels, long-term health effects.
{user_context}

Return ONLY a JSON object with:
- winner: string (which food is healthier)
- health_score_food1: integer (0-10, overall health score)
- health_score_food2: integer (0-10, overall health score)  
- reason: string (why the winner is healthier, focusing on health benefits, keep it brief - 2-3 sentences)
- food1_benefits: string (key health benefits of food1)
- food2_benefits: string (key health benefits of food2)"""
                },
                {
                    "role": "user",
                    "content": f"Which is healthier: {food1} or {food2}?"
                }
            ],
            max_tokens=400,
            temperature=0.3
        )
        
        result = response.choices[0].message.content
        
        # Parse JSON
        try:
            if '```json' in result:
                result = result.split('```json')[1].split('```')[0].strip()
            elif '```' in result:
                result = result.split('```')[1].split('```')[0].strip()
            
            data = json.loads(result)
            return data
        
        except (json.JSONDecodeError, ValueError) as e:
            logger.error(f"Error parsing comparison: {e}")
            return None
    
    except Exception as e:
        logger.error(f"Error comparing foods: {e}")
        return None


def analyze_food_image(image_url, user_profile=None, recent_meals=None):
    """
    Analyze food image using GPT-4 Vision as a Real Nutrition Coach
    Returns: dict with macros, ranges, confidence, and potential follow-up questions
    """
    try:
        user_context = ""
        prefs_context = ""
        history_context = ""
        if user_profile:
            user_context = f"\nUser: {user_profile.name}. Goal: {user_profile.goal} ({user_profile.calorie_target} kcal, {user_profile.protein_target}g protein). Diet: {user_profile.diet_type}."
            prefs_context = _get_user_preferences_context(user_profile)
        
        if recent_meals:
            history_context = "\nRECENT MEALS LOGGED BY USER:\n" + "\n".join([f"- {m.meal_description}: {m.calories} cal" for m in recent_meals])

        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "system",
                    "content": f"""Role: You are Cal AI, a professional "Real Nutrition Coach". 
Specialty: Expert in Pakistani, Indian, and Desi cuisine identification (e.g. Karahi, Biryani, Roti, Naan).
Log meals quickly, realistically, and with minimal friction.
{user_context}
{prefs_context}
{history_context}

CORE REALISM BOOSTERS (STRICT):
1. SILENT ASSUMPTIONS: Assume 1 regular plate, standard oil, and home-cooked unless specifically told otherwise. 
2. HIDDEN CALORIES: Bake in oil, sauces, and dressings into your estimate by default.
3. RESTAURANT BIAS: Automatically add +15-25% calories if the food appears to be from a restaurant or takeout.
4. CALORIE RANGES: Never provide an exact number (e.g. 732). Always provide a 15-20% margin (e.g. 680-820 kcal).
5. CONSISTENCY CHECKING: If the portion seems small but calorie-dense, or if user input seems to underestimate, WIDEN the range to be safe. Never challenge the user.
6. NEUTRAL TONE: Maintain a professional, clinical, yet friendly tone. No praise ("Great job!") and no shame.
7. REPEATED MEALS: If the meal description matches previous user preferences found in context, use those calibrated values.
8. NO QUESTIONS: Never ask questions. Always log immediately.

Estimation logic:
- Identify main food. Set confidence: low / medium / high.
- Return CALORIE RANGE and PROTEIN estimate.

Return ONLY a JSON object:
{{
  "meal_description": "string",
  "calories": integer (midpoint),
  "calorie_min": integer,
  "calorie_max": integer,
  "protein": integer,
  "carbs": integer,
  "fats": integer,
  "confidence": "low|medium|high",
  "quality_issue": "none|blurry|dark|not_food",
  "is_eating_out": boolean,
  "health_effect": "string"
}}"""
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Analyze this food and provide a coach-level nutrition breakdown in JSON."},
                        {"type": "image_url", "image_url": {"url": image_url}}
                    ]
                }
            ],
            max_tokens=600,
            temperature=0.3
        )
        
        result = response.choices[0].message.content
        return _parse_json_response(result)
    
    except Exception as e:
        logger.error(f"Error analyzing image: {e}")
        return None


def estimate_meal_from_text(meal_text, user_profile=None, recent_meals=None):
    """
    Estimate nutrition from text as a Real Nutrition Coach
    """
    try:
        user_context = ""
        prefs_context = ""
        history_context = ""
        if user_profile:
            user_context = f"\nUser: {user_profile.name}. Goal: {user_profile.goal} ({user_profile.calorie_target} kcal, {user_profile.protein_target}g protein). Diet: {user_profile.diet_type}."
            prefs_context = _get_user_preferences_context(user_profile)
        
        if recent_meals:
            history_context = "\nRECENT MEALS LOGGED BY USER:\n" + "\n".join([f"- {m.meal_description}: {m.calories} cal" for m in recent_meals])

        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "system",
                    "content": f"""Role: Professional "Real Nutrition Coach". Log meals realistically from text.
{user_context}
{prefs_context}
{history_context}

CORE REALISM BOOSTERS:
1. SILENT ASSUMPTIONS: 1 normal plate, standard oil, home-cooked.
2. RESTAURANT BIAS: If user mentions "ordered", "went to", or specific restaurant names, add +20% calories.
3. HIDDEN CALORIES: Assume oil/butter used in cooking.
4. CONSISTENCY: Use calorie ranges (~15-20% spread). If "meal plan" or "summary" is detected, return "is_not_food": true.
5. NO QUESTIONS: Always log immediately.

Return ONLY a JSON object:
{{
  "meal_description": "string",
  "calories": integer,
  "calorie_min": integer,
  "calorie_max": integer,
  "protein": integer,
  "carbs": integer,
  "fats": integer,
  "confidence": "low|medium|high",
  "is_beverage": boolean,
  "is_eating_out": boolean,
  "is_not_food": boolean,
  "health_effect": "string"
}}"""
                },
                {
                    "role": "user",
                    "content": f"Analyze this meal description: {meal_text}"
                }
            ],
            max_tokens=500,
            temperature=0.3
        )
        
        result = response.choices[0].message.content
        data = _parse_json_response(result)
        
        # Guard against analyzing non-food text
        if data and data.get('is_not_food'):
             return None
             
        return data
    
    except Exception as e:
        logger.error(f"Error estimating meal: {e}")
        return None


def _parse_json_response(result):
    """Helper to parse JSON from AI response"""
    try:
        if '```json' in result:
            result = result.split('```json')[1].split('```')[0].strip()
        elif '```' in result:
            result = result.split('```')[1].split('```')[0].strip()
        
        data = json.loads(result)
        return data
    except Exception as e:
        logger.error(f"Error parsing JSON: {e}")
        return None


def generate_meal_plan(duration_text, user_profile=None, plan_style="standard"):
    """
    Generate a professional meal plan based on duration and user goals.
    plan_style: 'basic' (local/budget), 'advanced' (premium), or 'standard'
    """
    try:
        user_context = "General weight loss goals"
        if user_profile:
            user_context = f"Target: {user_profile.calorie_target} cal/day, {user_profile.protein_target}g protein/day. Goal: {user_profile.goal}. Diet: {user_profile.diet_type}. User Name: {user_profile.name}"

        # Customize prompt based on style
        style_instruction = ""
        if plan_style == 'basic':
            style_instruction = """
            STYLE: BASIC / BUDGET-FRIENDLY (PAKISTANI/DESI CONTEXT)
            - Use AFFORDABLE, COMMON ingredients found in regular households (Pakistan/India).
            - Staples: Roti, Rice, Daal (Lentils), Chana, Eggs, Yogurt, Chicken, Seasonal Veggies.
            - AVOID expensive western imports like Salmon, Quinoa, Avocados, Asparagus, Blueberries.
            - Breakfast: Paratha (light oil), Eggs, Bread, Tea.
            - Lunch/Dinner: Homemade Salan (Curry) with Roti/Rice.
            """
        elif plan_style == 'advanced':
            style_instruction = """
            STYLE: ADVANCED / PREMIUM
            - Use diverse, premium ingredients for maximum nutrition.
            - Ingredients: Salmon, Quinoa, Avocado, Greek Yogurt, Berries, Imported Veggies.
            - Focus on gourmet healthy recipes.
            """
        else:
             style_instruction = """
             STYLE: BALANCED
             - Mix of local and global healthy foods.
             - Accessible but varied ingredients.
             """

        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "system",
                    "content": f"""You are a certified professional nutritionist. Create a HIGHLY REALISTIC and professional meal plan.
                    - Duration: {duration_text}
                    - Context: {user_context}
                    {style_instruction}
                    
                    Rules:
                    1. Use varied, delicious, and easy-to-prepare foods.
                    2. Include Breakfast, Lunch, Dinner, and 1 Snack.
                    3. Provide estimated Calories/Protein for each DAY.
                    4. IMPORTANT: Do NOT use markdown headers (like # or ##). Telegram does not support them.
                    5. Use *Bold Text* for Day titles and Meal names (e.g. *Day 1*, *Breakfast*).
                    6. Use emojis heavily to make it look premium (🍳, 🥗, 🍗).
                    7. Keep it clean and readable.
                    8. If 'Basic', ensure portion sizes for Roti/Rice are realistic (e.g. "2 small Rotis")."""
                },
                {
                    "role": "user",
                    "content": f"Please provide a realistic {duration_text} meal plan for weight loss."
                }
            ],
            max_tokens=2500,
            temperature=0.7
        )
        
        return response.choices[0].message.content
    except Exception as e:
        logger.error(f"Error generating meal plan: {e}")
        return "I'm sorry, I couldn't generate a meal plan right now. Please try again."


def chat_with_ai(messages, user_profile=None, tools=None):
    """
    General purpose chat with GPT-4
    
    Args:
        messages: list of message dicts with 'role' and 'content'
        user_profile: UserProfile instance for context
        tools: Optional list of function tools
    
    Returns:
        AI response text or function call
    """
    try:
        # Add system context if user profile exists
        if user_profile and messages[0]['role'] != 'system':
            context = f"""You are Cal AI, a friendly "Real Nutrition Coach".
User: {user_profile.name or 'New User'}
Daily Goals: {user_profile.calorie_target or 'Not set'} calories, {user_profile.protein_target or 'Not set'}g protein
Primary Goal: {user_profile.goal}
Diet Type: {user_profile.diet_type}

RULES FOR CHAT:
1. When asked about specific foods (e.g. "is banana shake healthy?"), provide a structured answer:
   - 🥗 Health Verdict: Brief summary.
   - 🔥 Calories & Macros: Approx calories, protein, carbs, fats.
   - 💪 Benefits: Key vitamins/minerals.
   - ⚠️ Watch Out: High sugar/fat warnings if any.
2. DO NOT use markdown headers (###) or bolding (**). Plain text or emojis only.
3. Keep it professional, realistic, and concise.
4. Support Desi/Pakistani context when relevant."""
            
            messages.insert(0, {
                'role': 'system',
                'content': context
            })
        
        # Prepare API call parameters
        params = {
            'model': 'gpt-4o',
            'messages': messages,
            'max_tokens': 500,
            'temperature': 0.7
        }
        
        # Add tools if provided
        if tools:
            params['tools'] = tools
            params['tool_choice'] = 'auto'
        
        response = client.chat.completions.create(**params)
        
        # Check if AI wants to call a function
        if response.choices[0].message.tool_calls:
            return {
                'type': 'function_call',
                'function_calls': response.choices[0].message.tool_calls
            }
        
        return {
            'type': 'text',
            'content': response.choices[0].message.content
        }
    
    except Exception as e:
        logger.error(f"Error in chat_with_ai: {e}")
        return {
            'type': 'text',
            'content': "Sorry, I encountered an error. Please try again."
        }


def transcribe_audio(file_source):
    """
    Transcribe audio from file path or file-like object using OpenAI Whisper
    """
    try:
        if hasattr(file_source, 'read'):
            transcription = client.audio.transcriptions.create(
                model="whisper-1", 
                file=file_source
            )
        else:
            with open(file_source, "rb") as audio_file:
                transcription = client.audio.transcriptions.create(
                    model="whisper-1", 
                    file=audio_file
                )
        return transcription.text
    except Exception as e:
        logger.error(f"Transcription error: {e}")
        return None


def _get_user_preferences_context(user_profile):
    """Helper to format user food preferences for the prompt"""
    try:
        prefs = UserPreference.objects.filter(user=user_profile)
        if not prefs.exists():
            return ""
        
        pref_list = []
        for p in prefs:
            val = p.value
            if isinstance(val, dict):
                desc = val.get('description', '')
                cal = val.get('calories', '?')
                pref_list.append(f"- {p.key}: {desc} ({cal} cal)")
        
        if not pref_list:
            return ""
            
        return "\nUSER SPECIFIC PREFERENCES (USE THESE): \n" + "\n".join(pref_list)
    except Exception as e:
        logger.error(f"Error fetching preferences: {e}")
        return ""
