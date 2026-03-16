from .models import UserProfile, RegistrationState
from .twilio_service import send_whatsapp_message


def start_registration(whatsapp_number):
    """
    Start or restart registration flow for a user
    
    Returns:
        Initial welcome message
    """
    reg_state, created = RegistrationState.objects.get_or_create(
        whatsapp_number=whatsapp_number,
        defaults={'current_step': 'name', 'temp_data': {}}
    )
    
    if not created:
        reg_state.current_step = 'name'
        reg_state.temp_data = {}
        reg_state.save()
    
    welcome_msg = """Welcome to Cal - your nutrition tracking assistant.

Let's set up your profile. What's your name?"""
    
    return welcome_msg


def handle_registration_response(whatsapp_number, message):
    """
    Handle user responses during registration flow
    
    Returns:
        tuple: (next_message, is_complete)
    """
    try:
        reg_state = RegistrationState.objects.get(whatsapp_number=whatsapp_number)
    except RegistrationState.DoesNotExist:
        # User doesn't have active registration
        return start_registration(whatsapp_number), False
    
    current_step = reg_state.current_step
    
    if current_step == 'name':
        reg_state.temp_data['name'] = message.strip()
        reg_state.current_step = 'goal'
        reg_state.save()
        
        return (
            f"Thanks, {message.strip()}. What represents your goal? 🎯\n\nA) Lose Weight\nB) Gain Weight\nC) Maintain",
            False
        )

    elif current_step == 'goal':
        msg = message.lower()
        goal = 'loss' # default
        if any(w in msg for w in ['gain', 'muscle', 'bulk', 'b']):
            goal = 'gain'
        elif any(w in msg for w in ['maintain', 'same', 'c']):
            goal = 'maintain'
        
        reg_state.temp_data['goal'] = goal
        reg_state.current_step = 'diet_type'
        reg_state.save()
        
        return (
            "Got it! And what is your diet preference? 🥗\n\nA) Vegetarian\nB) Non-Vegetarian",
            False
        )

    elif current_step == 'diet_type':
        msg = message.lower()
        diet = 'non-veg' # default
        if any(w in msg for w in ['veg', 'vegetarian', 'vegan', 'a']) and 'non' not in msg:
            diet = 'veg'
            
        reg_state.temp_data['diet_type'] = diet
        reg_state.current_step = 'calorie_target'
        reg_state.save()
        
        return (
            "Noted. What's your daily calorie target? (e.g. 2000)",
            False
        )
    
    elif current_step == 'calorie_target':
        try:
            calories = int(''.join(filter(str.isdigit, message)))
            
            if calories < 1000 or calories > 5000:
                return (
                    "Please enter a calorie target between 1000-5000.",
                    False
                )
            
            reg_state.temp_data['calorie_target'] = calories
            reg_state.current_step = 'protein_target'
            reg_state.save()
            
            return (
                f"Got it. {calories} calories daily. What's your protein target (in grams)?",
                False
            )
        
        except (ValueError, TypeError):
            return (
                "Please enter a valid number for your calorie target.",
                False
            )
    
    elif current_step == 'protein_target':
        try:
            protein = int(''.join(filter(str.isdigit, message)))
            
            if protein < 50 or protein > 500:
                return (
                    "Please enter a protein target between 50-500 grams.",
                    False
                )
            
            name = reg_state.temp_data.get('name', 'User')
            calorie_target = reg_state.temp_data.get('calorie_target', 0)
            diet_type = reg_state.temp_data.get('diet_type', 'non-veg')
            goal = reg_state.temp_data.get('goal', 'loss')
            
            user_profile, created = UserProfile.objects.get_or_create(
                whatsapp_number=whatsapp_number,
                defaults={
                    'name': name,
                    'calorie_target': calorie_target,
                    'protein_target': protein,
                    'diet_type': diet_type,
                    'goal': goal,
                    'is_registered': True
                }
            )
            
            if not created:
                user_profile.name = name
                user_profile.calorie_target = calorie_target
                user_profile.protein_target = protein
                user_profile.diet_type = diet_type
                user_profile.goal = goal
                user_profile.is_registered = True
                user_profile.save()
            
            reg_state.delete()
            
            success_msg = f"""Profile complete, {name}.

Daily targets: {calorie_target} cal | {protein}g protein

To log meals:
- Send a photo of your food
- Type what you ate (e.g., "grilled chicken with rice")
- Type "today" to view your progress

Ready when you are."""
            
            return success_msg, True
        
        except (ValueError, TypeError):
            return (
                "Please enter a valid number for your protein target.",
                False
            )
    
    # Should not reach here
    return "Something went wrong. Let's start over!", False


def is_user_registered(whatsapp_number):
    """
    Check if user has completed registration
    
    Returns:
        bool
    """
    try:
        user = UserProfile.objects.get(whatsapp_number=whatsapp_number)
        return user.is_registered
    except UserProfile.DoesNotExist:
        return False


def is_in_registration_flow(whatsapp_number):
    """
    Check if user is currently in registration process
    
    Returns:
        bool
    """
    return RegistrationState.objects.filter(whatsapp_number=whatsapp_number).exists()
