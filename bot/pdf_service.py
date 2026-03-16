from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether, Image
from reportlab.lib.units import inch
from reportlab.lib.enums import TA_CENTER, TA_LEFT
import re
import io

def generate_meal_plan_pdf(text, user_name="User"):
    """
    Generate a professional, stylish PDF from the meal plan text.
    Returns bytes of the PDF.
    """
    buffer = io.BytesIO()
    
    # Page Setup
    doc = SimpleDocTemplate(
        buffer, 
        pagesize=A4,
        rightMargin=50, 
        leftMargin=50, 
        topMargin=50, 
        bottomMargin=50
    )
    
    styles = getSampleStyleSheet()
    
    # --- Custom Styles ---
    
    # Main Title
    title_style = ParagraphStyle(
        'MainTitle',
        parent=styles['Heading1'],
        fontSize=28,
        fontName='Helvetica-Bold',
        textColor=colors.HexColor('#2E7D32'), # Dark Green
        alignment=TA_CENTER,
        spaceAfter=10
    )
    
    # Subtitle
    subtitle_style = ParagraphStyle(
        'SubTitle',
        parent=styles['Normal'],
        fontSize=14,
        fontName='Helvetica',
        textColor=colors.HexColor('#555555'),
        alignment=TA_CENTER,
        spaceAfter=30
    )

    # Day Header (e.g., Day 1)
    day_header_style = ParagraphStyle(
        'DayHeader',
        parent=styles['Heading2'],
        fontSize=18,
        fontName='Helvetica-Bold',
        textColor=colors.white,
        backColor=colors.HexColor('#388E3C'), # Green Background
        borderPadding=(10, 5, 10, 5), # Top, Right, Bottom, Left
        spaceBefore=20,
        spaceAfter=10,
        alignment=TA_LEFT,
        borderRadius=5
    )
    
    # Meal Name (Breakfast, Lunch...)
    meal_type_style = ParagraphStyle(
        'MealType',
        parent=styles['Heading3'],
        fontSize=14,
        fontName='Helvetica-Bold',
        textColor=colors.HexColor('#1565C0'), # Blue
        spaceBefore=10,
        spaceAfter=5
    )
    
    # Content Text
    content_style = ParagraphStyle(
        'Content',
        parent=styles['Normal'],
        fontSize=11,
        fontName='Helvetica',
        leading=15,
        textColor=colors.HexColor('#333333'),
        spaceAfter=2
    )
    
    # Footer
    footer_style = ParagraphStyle(
        'Footer',
        parent=styles['Normal'],
        fontSize=9,
        textColor=colors.grey,
        alignment=TA_CENTER,
        spaceBefore=30
    )

    # --- Story Construction ---
    story = []
    
    # 1. Header Section
    story.append(Paragraph("🌿 Personalized Nutrition Plan", title_style))
    story.append(Paragraph(f"Prepared for: <b>{user_name}</b>", subtitle_style))
    story.append(Spacer(1, 10))
    
    # Draw a horizontal line
    story.append(Table([['']], colWidths=[450], style=[
        ('LINEBELOW', (0,0), (-1,-1), 1, colors.lightgrey)
    ]))
    story.append(Spacer(1, 20))

    # --- Data Parsing for Grid Layout ---
    parsed_days = [] # List of dicts: {'day': 'Monday', 'breakfast': '...', 'lunch': '...', 'dinner': '...'}
    
    # Simple state machine parser
    current_day = None
    current_meal = None
    days_data = {} # { 'Day 1': { 'Breakfast': [], 'Lunch': [], 'Dinner': [] } }
    
    # Common headers to map
    meal_map = {
        'breakfast': 'Breakfast',
        'lunch': 'Lunch',
        'dinner': 'Dinner',
        'snack': 'Snack' # Snacks might be appended to breakfast or treated separately? Reference image has 3 cols.
                         # We'll append snacks to the previous meal or ignore for grid simplicity?
                         # Let's put Snacks in a separate listing or append to Lunch/Dinner if space permits?
                         # Reference image ONLY has B/L/D. Let's stick to B/L/D columns. 
                         # We can append Snack to Dinner or exclude. Let's append to Dinner for now.
    }
    
    lines = text.split('\n')
    active_day_key = None
    active_meal_key = None
    
    for line in lines:
        line = line.strip()
        if not line: continue
        
        # We allow emojis now as per user request (might render as squares on some viewers but we preserve data)
        
        # 1. Check Day
        day_match = re.search(r'(Day\s+\d+|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)', line, re.IGNORECASE)
        # Only treat as Day Header if it's prominent or strictly 'Day X...'
        if day_match:
             # Check if this looks like a header line or embedded
             # If line is short (< 30 chars), assume it's primarily a header
             # Or if it starts with the day
             active_day_key = day_match.group(1).title()
             if active_day_key not in days_data:
                 days_data[active_day_key] = {'Breakfast': [], 'Lunch': [], 'Dinner': []}
             active_meal_key = None # Reset meal context on new day
             
             # Remove the day string from line to see if there's more
             # e.g. "Day 1 Breakfast" -> " Breakfast"
             line = line.replace(day_match.group(0), '', 1).strip()
             line = line.replace(':', '').replace('-', '').strip() # Cleanup common separators
        
        if not line: continue # It was just "Day 1"

        # 2. Check Meal Keyword
        found_meal_in_this_line = False
        for k, v in meal_map.items():
            if k in line.lower():
                # We found a meal keyword
                # Is the line JUST the keyword? e.g. "Breakfast" or "**Breakfast**"
                # Or "Breakfast: Eggs"
                
                # Update context
                active_meal_key = v
                found_meal_in_this_line = True
                
                # Determine where the content starts
                # Find the index of the keyword
                idx = line.lower().find(k)
                # content is everything after the keyword
                # e.g. "Breakfast: Eggs" -> ": Eggs"
                potential_content = line[idx+len(k):].strip()
                # Clean leading colon/dash
                potential_content = re.sub(r'^[:\-\s]+', '', potential_content)
                
                if potential_content:
                    # If there is content on the SAME line, log it immediately
                    line = potential_content
                    # Don't continue, let the "Add Content" block handle 'line'
                else:
                    # It was just a header "Breakfast"
                    line = "" # Clear line so we don't add "Breakfast" as content
                break
        
        if not line: continue

        # 3. Add Content
        if active_day_key and active_meal_key:
            # Clean content
            content = line.replace('*', '').replace('#', '').strip()
            
            # If it's a snack, maybe append to dinner?
            target_key = active_meal_key
            if target_key == 'Snack': target_key = 'Dinner' 
            
            if target_key in days_data[active_day_key]:
                days_data[active_day_key][target_key].append(content)

    # --- PDF Generation (Grid or Fallback) ---
    
    # Check if we successfully parsed structure
    if not days_data:
        # FALLBACK to Linear Stream (Old method)
        # ... (Re-inserting strictly the linear logic if parsing fails is complex in one replacement,
        # so I will assume parsing mostly works for generated plans or I will force linear if dict is empty)
        story.append(Paragraph("Could not format as grid. Showing list view:", subtitle_style))
        for line in lines:
             story.append(Paragraph(line, content_style))
        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()

    # --- GRID LAYOUT CONSTRUCTION ---
    
    # 1. Header Section
    story.append(Paragraph("Weekly Meal Plan", title_style))
    story.append(Paragraph(f"Prepared for: <b>{user_name}</b>", subtitle_style))
    story.append(Spacer(1, 20))

    # 2. Table Header
    # Cols: [Day (Vertical), Breakfast, Lunch, Dinner]
    # Widths: A4 width is ~595 pts. Margins 50+50=100. Usable = 495.
    # Day: 40, B: 150, L: 150, D: 150
    
    # Header Row with Colors
    header_data = [
        [
            Paragraph("<b>DAY</b>", ParagraphStyle('H_Day', textColor=colors.white, alignment=TA_CENTER)),
            Paragraph("<b>BREAKFAST</b>", ParagraphStyle('H_B', textColor=colors.white, alignment=TA_CENTER)),
            Paragraph("<b>LUNCH</b>", ParagraphStyle('H_L', textColor=colors.white, alignment=TA_CENTER)),
            Paragraph("<b>DINNER</b>", ParagraphStyle('H_D', textColor=colors.white, alignment=TA_CENTER))
        ]
    ]
    
    # 3. Build Rows
    table_data = header_data[:]
    
    row_styles = [] # List of ('BACKGROUND', (col, row), (col, row), color)
    
    # Header Colors
    # [Gray, Orange, Green, Red]
    # We apply these via TableStyle
    
    idx = 1 # Start after header
    for day, meals in days_data.items():
        # Format cell content
        b_text = "<br/>".join(meals['Breakfast'])
        l_text = "<br/>".join(meals['Lunch'])
        d_text = "<br/>".join(meals['Dinner'])

        # Create Paragraphs
        p_day = Paragraph(f"<b>{day}</b>", ParagraphStyle('Cell_Day', alignment=TA_CENTER, textColor=colors.white))
        p_b = Paragraph(b_text, content_style)
        p_l = Paragraph(l_text, content_style)
        p_d = Paragraph(d_text, content_style)
        
        table_data.append([p_day, p_b, p_l, p_d])
        idx += 1

    # 4. Styling
    # Modern Attractive Color Palette 🎨
    col_day_bg = colors.HexColor('#00897B')   # Teal 600
    col_brk_bg = colors.HexColor('#FFB74D')   # Orange 300
    col_lun_bg = colors.HexColor('#81C784')   # Green 300
    col_din_bg = colors.HexColor('#E57373')   # Red 300
    
    t_style = TableStyle([
        ('BACKGROUND', (0,0), (0,0), col_day_bg),      # Day Header
        ('BACKGROUND', (1,0), (1,0), col_brk_bg),      # Brk Header
        ('BACKGROUND', (2,0), (2,0), col_lun_bg),      # Lun Header
        ('BACKGROUND', (3,0), (3,0), col_din_bg),      # Din Header
        
        ('GRID', (0,0), (-1,-1), 0.5, colors.lightgrey),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
    ])
    
    # Apply Row Colors (Alternating vertical day strip?)
    # The reference has the 'Day' column colored for EACH row.
    # So for every row i from 1 to end:
    for i in range(1, len(table_data)):
        t_style.add('BACKGROUND', (0, i), (0, i), col_day_bg)

    # Create Table
    # Widths
    # Total available: ~500
    t = Table(table_data, colWidths=[60, 145, 145, 145])
    t.setStyle(t_style)
    
    story.append(t)
    
    # 5. Footer
    story.append(Spacer(1, 40))
    story.append(Paragraph("Generated by Antigravity Nutrition Coach 🚀", footer_style))
    story.append(Paragraph("Stay consistent. Stay healthy.", footer_style))

    # Build
    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()
