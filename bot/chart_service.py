
import matplotlib
matplotlib.use('Agg') # Non-interactive backend
import matplotlib.pyplot as plt
import io
from datetime import timedelta, date
from django.utils import timezone
from .models import MealLog

def generate_weekly_progress_chart(user):
    """
    Generate a chart showing daily calories and protein for the last 7 days.
    Returns: BytesIO object of the image.
    """
    # 1. Get dates
    today = date.today()
    dates = [today - timedelta(days=i) for i in range(6, -1, -1)] # Last 7 days
    date_labels = [d.strftime('%a') for d in dates] # Mon, Tue...

    # 2. Get Data
    calories = []
    proteins = []
    
    # Target Lines
    cal_target = user.calorie_target or 2000
    prot_target = user.protein_target or 150

    for d in dates:
        logs = MealLog.objects.filter(user=user, date=d)
        daily_cal = sum(m.calories for m in logs)
        daily_prot = sum(m.protein for m in logs)
        calories.append(daily_cal)
        proteins.append(daily_prot)

    # 3. Create Plot
    fig, ax1 = plt.subplots(figsize=(10, 6))
    
    # Bar Chart for Calories
    color_cal = '#ff9f43'
    ax1.set_xlabel('Day')
    ax1.set_ylabel('Calories', color=color_cal)
    bars = ax1.bar(date_labels, calories, color=color_cal, alpha=0.6, label='Calories')
    ax1.tick_params(axis='y', labelcolor=color_cal)
    ax1.axhline(y=cal_target, color=color_cal, linestyle='--', alpha=0.8, label='Target Cal')

    # Line Chart for Protein
    ax2 = ax1.twinx()
    color_prot = '#54a0ff'
    ax2.set_ylabel('Protein (g)', color=color_prot)
    ax2.plot(date_labels, proteins, color=color_prot, marker='o', linewidth=2, label='Protein')
    ax2.tick_params(axis='y', labelcolor=color_prot)
    ax2.axhline(y=prot_target, color=color_prot, linestyle='--', alpha=0.8, label='Target Prot')
    
    # Title
    plt.title(f"Weekly Progress for {user.name}")
    fig.tight_layout()
    
    # 4. Save to buffer
    buf = io.BytesIO()
    plt.savefig(buf, format='png')
    buf.seek(0)
    plt.close(fig)
    
    return buf
