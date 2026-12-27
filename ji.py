import streamlit as st
import json
import os
import re
import random
from datetime import datetime, timedelta
import plotly.express as px
import pandas as pd

# ==============================================================================
# 🎛️ MASTER CONFIGURATION — FIXED COLOR PALETTE (FROM color.avif)
# ==============================================================================
APP_CONFIG = {
    "app_title": "FoodLink",
    "app_icon": "🍅",
    "tagline": "Intelligent Surplus Prediction & Zero-Waste Food Rescue Network",
    "description": "Bridging Bengaluru event organizers and verified NGOs in real time with AI triage, split-claiming, cold-chain logs, and dispatch logistics.",
    "surplus_threshold": 50,
    "heading_font": "Playfair Display",
    "body_font": "Plus Jakarta Sans",
    "theme": {
        "bg_gradient": "linear-gradient(135deg, #EBECE7 0%, #ECE0C9 55%, #F48C6D 100%)",
        "sidebar_gradient": "linear-gradient(180deg, #1E1E1E 0%, #FF2B2B 100%)",
        "header_bg": "#1E1E1E",
        "primary": "#FF2B2B",
        "accent": "#FA6125",
        "yellow": "#F4C20D",
        "sage": "#94AC62",
        "coral": "#F48C6D",
        "cream": "#ECE0C9",
        "off_white": "#EBECE7",
        "chart_colors": ["#FF2B2B", "#FA6125", "#F48C6D", "#F4C20D", "#94AC62"]
    }
}

T = APP_CONFIG["theme"]
live_title = APP_CONFIG["app_title"]
live_tagline = APP_CONFIG["tagline"]

# Zone Coordinates for Distance & ETA Calculation (Bengaluru Hubs)
ZONE_COORDS = {
    "Central / MG Road": {"lat": 12.9756, "lon": 77.6066},
    "North / Hebbal & Yelahanka": {"lat": 13.0358, "lon": 77.5970},
    "South / Jayanagar & BTM": {"lat": 12.9250, "lon": 77.5938},
    "East / Indiranagar & Whitefield": {"lat": 12.9784, "lon": 77.6408},
    "West / Rajajinagar & Malleshwaram": {"lat": 12.9982, "lon": 77.5530}
}

# ----------------------------------
# AI TRIAGE, MATCHING, ETA & NLP HELPERS
# ----------------------------------
def estimate_zone_transit(origin_zone: str, dest_zone: str) -> tuple[float, int]:
    """Computes approximate road distance (km) and drive time (mins) between Bengaluru zones."""
    c_orig = ZONE_COORDS.get(origin_zone, ZONE_COORDS["Central / MG Road"])
    c_dest = ZONE_COORDS.get(dest_zone, ZONE_COORDS["Central / MG Road"])
    if origin_zone == dest_zone:
        est_km = 3.5
    else:
        deg_dist = ((c_orig["lat"] - c_dest["lat"]) ** 2 + (c_orig["lon"] - c_dest["lon"]) ** 2) ** 0.5
        est_km = round(deg_dist * 111 * 1.35, 1)
    est_mins = max(12, int(est_km * 3.4))
    return est_km, est_mins

def compute_priority_score(item: dict) -> int:
    """Computes a 0-100 Rescue Priority Score based on shelf life, perishability, and volume."""
    shelf_hrs = item.get("shelf_life_hrs", 4)
    category = item.get("food_category", "Hot Cooked Meal")
    remaining = item.get("remaining_plates", item.get("predicted_surplus", 50))

    if shelf_hrs <= 2:
        urgency_pts = 50
    elif shelf_hrs <= 4:
        urgency_pts = 38
    elif shelf_hrs <= 8:
        urgency_pts = 22
    else:
        urgency_pts = 10

    cat_pts = {"Hot Cooked Meal": 25, "Baked / Dry Goods": 15, "Packaged / Beverages": 8}.get(category, 15)
    vol_pts = min(25, int((remaining / 300) * 25))

    return min(100, urgency_pts + cat_pts + vol_pts)

def compute_ngo_match_score(donation: dict, ngo_profile: dict) -> tuple[int, list[str]]:
    """Calculates multi-factor compatibility % between a donation and an NGO."""
    score = 40
    reasons = []

    don_diet = donation.get("diet_type", "Pure Veg")
    ngo_diet = ngo_profile.get("diet_pref", "Any")
    if ngo_diet == "Any" or don_diet == ngo_diet or don_diet == "Pure Veg":
        score += 25
        reasons.append(f"Dietary match ({don_diet})")
    else:
        score -= 20
        reasons.append("Dietary mismatch")

    temp_status = donation.get("temp_status", "Hot-Held (>60°C)")
    has_cold_storage = ngo_profile.get("cold_storage", True)
    if "Chilled" in temp_status and not has_cold_storage:
        score -= 15
        reasons.append("Needs cold storage")
    else:
        score += 20
        reasons.append("Storage compatible")

    if donation.get("zone") == ngo_profile.get("zone"):
        score += 15
        reasons.append("Same zone (< 5 km)")
    else:
        reasons.append("Cross-zone (~8-15 km)")

    return max(10, min(100, score)), reasons

def extract_nlp_badges(comments: list[str]) -> list[str]:
    """Extracts quality trust badges from NGO review comments via keyword NLP."""
    combined = " ".join(comments).lower()
    badges = []
    if any(k in combined for k in ["clean", "hygien", "sanit", "safe", "neat"]):
        badges.append("🛡️ Hygiene Champion")
    if any(k in combined for k in ["time", "prompt", "quick", "fast", "punctual", "ready"]):
        badges.append("⏱️ On-Time Handover")
    if any(k in combined for k in ["pack", "box", "seal", "container", "spill", "foil"]):
        badges.append("📦 Leak-Proof Packaging")
    if any(k in combined for k in ["fresh", "hot", "warm", "taste", "delicious", "quality"]):
        badges.append("🍲 Fresh & Warm Quality")
    return badges

# ----------------------------------
# BENGALURU 20-RECORD REALISTIC DATA GENERATOR
# ----------------------------------
def generate_bengaluru_seed_data():
    rng = random.Random(42)
    bengaluru_scenarios = [
        ("Palace Grounds Royal Banquet", "donor1", "Grand Wedding Reception", "Central / MG Road", "Gate 4, Palace Grounds, Vasanth Nagar, Bengaluru", "Bisibele Bath, Veg Pulao & Boondi", "Hot Cooked Meal", "Pure Veg", "Hot-Held (>60°C)", ["Dairy", "Nuts"], 3, 240, 0, "Akshaya Annapurna Trust", 5, "Piping hot Bisibele bath sealed cleanly in food-grade foil containers. Handover at Gate 4 was prompt and hygienic."),
        ("MTR Heritage Catering", "chef", "Corporate Summit Lunch", "South / Jayanagar & BTM", "Lalbagh Main Rd, Mavalli, Jayanagar, Bengaluru", "Mini Idli, Sambar, Khara Bath & Kesari", "Hot Cooked Meal", "Pure Veg", "Hot-Held (>60°C)", ["None"], 3, 180, 0, "Jayanagar Seva Kitchen", 5, "Spotless hygiene and leak-proof sambar drums ready right on time. Volunteers loaded everything in 10 minutes."),
        ("ITPL Tech Park Cafeteria", "donor1", "AI Hackathon Dinner", "East / Indiranagar & Whitefield", "ITPB Main Rd, Pattandur Agrahara, Whitefield, Bengaluru", "Paneer Tikka Masala, Jeera Rice & Phulka", "Hot Cooked Meal", "Pure Veg", "Hot-Held (>60°C)", ["Dairy", "Gluten"], 4, 210, 60, "Whitefield Roti Bank", 5, "Very warm food packed neatly in labeled boxes. Security clearance at ITPL gate was smooth and punctual."),
        ("Malleshwaram Brahmins Tiffin", "chef", "Temple Festival Annadanam", "West / Rajajinagar & Malleshwaram", "8th Cross, Sampige Rd, Malleshwaram, Bengaluru", "Puliyogare, Curd Rice & Sweet Pongal", "Hot Cooked Meal", "Pure Veg", "Ambient / Room Temp", ["Dairy", "Nuts"], 4, 160, 0, "Malleshwaram Care Collective", 5, "Fresh and delicious curd rice and puliyogare. Clean steel vessels and fast handover near Sampige Road."),
        ("Manyata Tech Convention", "donor1", "Annual Developer Conclave", "North / Hebbal & Yelahanka", "Outer Ring Rd, Nagavara, Hebbal, Bengaluru", "Hyderabadi Veg Dum Biryani & Mirchi Salan", "Hot Cooked Meal", "Pure Veg", "Hot-Held (>60°C)", ["None"], 3, 300, 110, "Hebbal Hope Foundation", 4, "Good quality biryani still warm on pickup. Slight 10-min gate wait at Manyata, but packaging had zero spills."),
        ("Indiranagar 100ft Bistro", "chef", "Product Launch Mixer", "East / Indiranagar & Whitefield", "100 Feet Rd, HAL 2nd Stage, Indiranagar, Bengaluru", "Focaccia Sandwiches, Croissants & Muffins", "Baked / Dry Goods", "Pure Veg", "Ambient / Room Temp", ["Gluten", "Dairy"], 8, 95, 0, "Helping Hands NGO", 5, "Freshly baked batch sealed in clean kraft boxes. Ready promptly at 10 PM closing time."),
        ("Koramangala Startup Hub", "donor1", "Founder Demo Day", "South / Jayanagar & BTM", "80 Feet Rd, 4th Block, Koramangala, Bengaluru", "Chicken Biryani, Kebabs & Raita", "Hot Cooked Meal", "Contains Non-Veg / Egg", "Hot-Held (>60°C)", ["Dairy"], 2, 145, 0, "Care Foundation", 5, "Hygienic separation of veg and non-veg containers. Piping hot and delivered to our BTM shelter in 15 mins."),
        ("UB City Skydeck Events", "donor1", "Luxury Brand Gala", "Central / MG Road", "Vittal Mallya Rd, Ashok Nagar, Bengaluru", "Grilled Veg Skewers, Pasta & Tiramisu", "Hot Cooked Meal", "Pure Veg", "Chilled (<5°C)", ["Dairy", "Gluten"], 4, 110, 45, "Hope Kitchen", 5, "Cold-chain logs verified below 4°C. Immaculately packed gourmet trays and prompt valet loading."),
        ("Yelahanka New Town Club", "chef", "Silver Jubilee Dinner", "North / Hebbal & Yelahanka", "Sector A, Yelahanka New Town, Bengaluru", "Dal Tadka, Aloo Gobi, Chapati & Gulab Jamun", "Hot Cooked Meal", "Pure Veg", "Hot-Held (>60°C)", ["Gluten", "Dairy"], 3, 190, 0, "Yelahanka Community Pantry", 4, "Fresh chapatis wrapped in foil stayed soft and warm. Very cooperative kitchen staff."),
        ("Rajajinagar Kalyana Mantapa", "chef", "Muhurtham Wedding Feast", "West / Rajajinagar & Malleshwaram", "Dr Rajkumar Rd, 2nd Block, Rajajinagar, Bengaluru", "Vangi Bath, Kosambari, Payasa & Holige", "Hot Cooked Meal", "Pure Veg", "Hot-Held (>60°C)", ["Nuts", "Gluten"], 3, 275, 85, "West Bengaluru Hunger Relief", 5, "Authentic festive meal in spotless, leak-proof containers. Ready on time right after the afternoon batch."),
        ("Electronic City Phase 1 Hub", "donor1", "Townhall Buffet", "South / Jayanagar & BTM", "Hosur Rd, Electronic City Phase 1, Bengaluru", "Veg Fried Rice, Gobi Manchurian & Noodles", "Hot Cooked Meal", "Pure Veg", "Hot-Held (>60°C)", ["Soy", "Gluten"], 3, 220, 0, "BTM Youth Food Rescue", 4, "Warm food packed in sturdy tubs with zero spill. Great coordination from the facilities team."),
        ("Church Street Artisanal Bakery", "chef", "Evening Closing Surplus", "Central / MG Road", "Church St, Shanthala Nagar, Bengaluru", "Sourdough Loaves, Cinnamon Rolls & Brownies", "Baked / Dry Goods", "Pure Veg", "Ambient / Room Temp", ["Gluten", "Dairy", "Nuts"], 12, 80, 0, "Hope Kitchen", 5, "Clean, individually wrapped baked goods. Punctual handover every single time."),
        ("Bellandur ORR Tech Campus", "donor1", "Global Engineering Summit", "East / Indiranagar & Whitefield", "Sarjapur - Marathahalli ORR, Bellandur, Bengaluru", "Rajma Chawal, Steamed Rice & Papad", "Hot Cooked Meal", "Pure Veg", "Hot-Held (>60°C)", ["None"], 4, 260, 120, "Whitefield Roti Bank", 5, "High-volume batch organized cleanly by tray count. Hot and hygienic for immediate distribution."),
        ("Basavanagudi Vidyarthi Bhavan", "chef", "Cultural Fest Breakfast", "South / Jayanagar & BTM", "Gandhi Bazaar Main Rd, Basavanagudi, Bengaluru", "Masala Dosa Batter, Chutney & Kesari Bath", "Hot Cooked Meal", "Pure Veg", "Chilled (<5°C)", ["None"], 6, 130, 0, "Jayanagar Seva Kitchen", 5, "Chilled containers kept under 5°C with clean sealing. Staff helped load our van quickly."),
        ("Sadashivanagar Club", "donor1", "Charity Golf Luncheon", "Central / MG Road", "4th Main Rd, Sadashivanagar, Bengaluru", "Paneer Butter Masala, Naan & Fruit Custard", "Hot Cooked Meal", "Pure Veg", "Hot-Held (>60°C)", ["Dairy", "Gluten"], 3, 140, 0, "Akshaya Annapurna Trust", 5, "Fresh, warm, and packed in spill-proof aluminum pans. Outstanding hygiene standards."),
        ("HSR Layout Sector 2 Kitchen", "chef", "Cloud Kitchen Batch Surplus", "South / Jayanagar & BTM", "27th Main Rd, Sector 2, HSR Layout, Bengaluru", "Lemon Rice, Tamarind Rice & Buttermilk Packs", "Packaged / Beverages", "Pure Veg", "Chilled (<5°C)", ["Dairy"], 6, 175, 55, "Care Foundation", 4, "Sealed buttermilk pouches and neat meal boxes. Prompt pickup from HSR 27th Main."),
        ("Marathahalli Spice Garden", "chef", "Corporate Team Outing", "East / Indiranagar & Whitefield", "Varthur Main Rd, Marathahalli, Bengaluru", "Egg Biryani, Veg Kurma & Parotta", "Hot Cooked Meal", "Contains Non-Veg / Egg", "Hot-Held (>60°C)", ["Gluten"], 3, 155, 0, "Helping Hands NGO", 4, "Clearly labeled allergen and diet tags. Warm food delivered safely to beneficiaries."),
        ("Vijayanagar Convention Hall", "donor1", "Engagement Ceremony Lunch", "West / Rajajinagar & Malleshwaram", "Chord Rd, RPC Layout, Vijayanagar, Bengaluru", "Akki Rotti, Chutney, Pulao & Mysore Pak", "Hot Cooked Meal", "Pure Veg", "Hot-Held (>60°C)", ["Dairy"], 4, 205, 70, "Malleshwaram Care Collective", 5, "Clean packaging and fresh sweets. Handover was smooth and right on schedule."),
        ("Sahakarnagar Banquet Suites", "chef", "Alumni Reunion Dinner", "North / Hebbal & Yelahanka", "60 Feet Rd, Sahakarnagar, Bengaluru", "Dal Makhani, Veg Kolhapuri & Jeera Rice", "Hot Cooked Meal", "Pure Veg", "Hot-Held (>60°C)", ["Dairy"], 3, 165, 0, "Hebbal Hope Foundation", 5, "Piping hot curries in leak-proof buckets. Very hygienic kitchen handover."),
        ("Residency Road Executive Hotel", "donor1", "Banking Conference High-Tea", "Central / MG Road", "Residency Rd, Ashok Nagar, Bengaluru", "Paneer Puffs, Samosas & Tetrapak Juices", "Packaged / Beverages", "Pure Veg", "Ambient / Room Temp", ["Gluten", "Dairy"], 6, 125, 40, "Hope Kitchen", 5, "Crisp snacks packed neatly in ventilated food boxes with sealed juice packs. Super fast pickup.")
    ]

    donations = []
    reviews = []
    base_time = datetime(2026, 12, 15, 17, 30)

    for idx, sc in enumerate(bengaluru_scenarios, start=1):
        (donor_name, d_user, event_name, zone, location, food_item,
         food_cat, diet, temp, allergens, shelf_hrs, pred_surplus,
         rem_plates, ngo_name, stars, comment) = sc

        ts = (base_time - timedelta(hours=idx * 2, minutes=rng.randint(0, 45))).strftime("%d-%m-%Y %H:%M")
        claimed_plates = pred_surplus - rem_plates
        pin = str(1000 + ((idx * 379) % 8999))
        is_fully_claimed = (rem_plates == 0)

        claims = []
        if claimed_plates > 0:
            claims.append({
                "ngo": ngo_name,
                "plates": claimed_plates,
                "pin": pin,
                "reviewed": is_fully_claimed,
                "delivered": is_fully_claimed
            })

        donations.append({
            "id": idx,
            "event_name": event_name,
            "donor_name": donor_name,
            "donor_username": d_user,
            "contact": f"+91 98450 {10000 + idx * 137}",
            "zone": zone,
            "location": location,
            "food_item": food_item,
            "food_category": food_cat,
            "diet_type": diet,
            "temp_status": temp,
            "allergens": allergens,
            "shelf_life_hrs": shelf_hrs,
            "predicted_surplus": pred_surplus,
            "remaining_plates": rem_plates,
            "claims": claims,
            "status": "Claimed" if is_fully_claimed else "Partially Claimed",
            "timestamp": ts
        })

        if is_fully_claimed:
            reviews.append({
                "donation_id": idx,
                "donor_name": donor_name,
                "ngo_name": ngo_name,
                "food_item": food_item,
                "rating": stars,
                "comment": comment,
                "timestamp": ts
            })

    return {
        "donations": donations,
        "reviews": reviews,
        "donor_profiles": {
            "donor1": {
                "donor_name": "Palace Grounds Royal Banquet",
                "contact": "+91 98450 10137",
                "zone": "Central / MG Road",
                "location": "Gate 4, Palace Grounds, Vasanth Nagar, Bengaluru"
            },
            "chef": {
                "donor_name": "MTR Heritage Catering",
                "contact": "+91 98450 10274",
                "zone": "South / Jayanagar & BTM",
                "location": "Lalbagh Main Rd, Mavalli, Jayanagar, Bengaluru"
            }
        },
        "ngo_requests": [
            {"ngo": "Hope Kitchen", "food": "Rice & Baked Goods", "quantity": 120, "zone": "Central / MG Road", "diet_pref": "Pure Veg", "cold_storage": True},
            {"ngo": "Care Foundation", "food": "Biryani & Meals", "quantity": 150, "zone": "South / Jayanagar & BTM", "diet_pref": "Any", "cold_storage": True},
            {"ngo": "Helping Hands NGO", "food": "Curry & Snacks", "quantity": 90, "zone": "East / Indiranagar & Whitefield", "diet_pref": "Pure Veg", "cold_storage": False},
            {"ngo": "Akshaya Annapurna Trust", "food": "South Indian Meals", "quantity": 200, "zone": "Central / MG Road", "diet_pref": "Pure Veg", "cold_storage": True},
            {"ngo": "Whitefield Roti Bank", "food": "North Indian Meals", "quantity": 180, "zone": "East / Indiranagar & Whitefield", "diet_pref": "Pure Veg", "cold_storage": True},
        ],
        "users": {
            "donors": {
                "donor1": {"password": "123", "org_name": "Palace Grounds Royal Banquet"},
                "chef": {"password": "123", "org_name": "MTR Heritage Catering"}
            },
            "ngos": {
                "ngo1": {"password": "123", "org_name": "Hope Kitchen", "zone": "Central / MG Road", "diet_pref": "Pure Veg", "cold_storage": True},
                "rescue": {"password": "123", "org_name": "Helping Hands NGO", "zone": "East / Indiranagar & Whitefield", "diet_pref": "Pure Veg", "cold_storage": False}
            }
        }
    }

# ----------------------------------
# PAGE CONFIG
# ----------------------------------
st.set_page_config(
    page_title=f"{APP_CONFIG['app_title']} | Surplus Food Rescue",
    page_icon=APP_CONFIG["app_icon"],
    layout="wide",
    initial_sidebar_state="expanded"
)

# ----------------------------------
# PERSISTENT AUTOSAVE STORAGE
# ----------------------------------
DATA_FILE = "foodlink_data.json"

def load_data():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if len(data.get("donations", [])) >= 20:
                    return data
        except Exception:
            pass
    seed = generate_bengaluru_seed_data()
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(seed, f, indent=4)
    return seed

def save_data():
    data = {
        "donations": st.session_state.donations,
        "reviews": st.session_state.reviews,
        "donor_profiles": st.session_state.donor_profiles,
        "ngo_requests": st.session_state.ngo_requests,
        "users": st.session_state.users
    }
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)

saved = load_data()
for key in ["donations", "reviews", "donor_profiles", "ngo_requests", "users"]:
    if key not in st.session_state:
        st.session_state[key] = saved[key]

if "auth" not in st.session_state:
    st.session_state.auth = {
        "logged_in": False,
        "role": None,
        "username": None,
        "org_name": None
    }

# Fixed light-mode contrast colors matching the fixed palette
AUTO_FONT_COLOR = "#111827"
AUTO_CARD_BG = "rgba(255, 255, 255, 0.96)"
INPUT_BG = "#FFFFFF"
INPUT_TEXT = "#111827"
PLACEHOLDER_COLOR = "#6B7280"
H_FONT = APP_CONFIG["heading_font"]
B_FONT = APP_CONFIG["body_font"]

# ----------------------------------
# FIXED HIGH-CONTRAST CSS ENGINE (color.avif PALETTE)
# ----------------------------------
st.markdown(f"""
<style>
    @import url('https://fonts.googleapis.com/css2?family={H_FONT.replace(" ", "+")}:wght@700;800&family={B_FONT.replace(" ", "+")}:wght@400;500;600;700&display=swap');

    html, body, [class*="css"], .stApp {{
        font-family: '{B_FONT}', sans-serif !important;
        color: {AUTO_FONT_COLOR} !important;
    }}

    .stApp {{
        background: {T['bg_gradient']} !important;
    }}

    header[data-testid="stHeader"],
    [data-testid="stToolbar"],
    [data-testid="stDecoration"] {{
        background-color: {T['header_bg']} !important;
        border-bottom: 3px solid {T['primary']} !important;
        visibility: visible !important;
    }}
    header[data-testid="stHeader"] *,
    [data-testid="stToolbar"] * {{
        color: #FFFFFF !important;
        fill: #FFFFFF !important;
    }}

    .blue-header-bar {{
        background: linear-gradient(90deg, {T['primary']} 0%, {T['accent']} 100%) !important;
        color: #FFFFFF !important;
        padding: 0.9rem 1.2rem;
        border-radius: 12px;
        margin-bottom: 1rem;
        box-shadow: 0 4px 12px rgba(255, 43, 43, 0.25);
    }}
    .blue-header-bar *,
    .blue-header-bar h1, .blue-header-bar h2, .blue-header-bar h3, .blue-header-bar h4,
    .blue-header-bar p, .blue-header-bar span, .blue-header-bar strong {{
        color: #FFFFFF !important;
    }}

    h1, h2, h3, h4, h5, h6 {{
        font-family: '{H_FONT}', serif !important;
        color: {AUTO_FONT_COLOR} !important;
        font-weight: 800 !important;
    }}

    .stMain p, .stMain span, .stMain label, .stMain li,
    .stMain .stMarkdown, .stMain [data-testid="stWidgetLabel"] p,
    .stMain [data-baseweb="radio"] label div,
    .stMain [data-baseweb="checkbox"] label div {{
        color: {AUTO_FONT_COLOR} !important;
    }}

    .stMain [data-testid="stCaptionContainer"] p {{
        color: #374151 !important;
        font-weight: 500 !important;
    }}

    .stMain [data-testid="stAlert"],
    .stMain div[role="alert"] {{
        background-color: #1E1E1E !important;
        border: 1.5px solid {T['accent']} !important;
        border-radius: 10px !important;
    }}
    .stMain [data-testid="stAlert"] *,
    .stMain [data-testid="stAlert"] p,
    .stMain [data-testid="stAlert"] span,
    .stMain [data-testid="stAlert"] strong,
    .stMain [data-testid="stAlert"] div,
    .stMain div[role="alert"] * {{
        color: #FFFFFF !important;
        fill: #FFFFFF !important;
    }}

    .stMain code {{
        background-color: #1E1E1E !important;
        color: #FFFFFF !important;
        padding: 2px 7px !important;
        border-radius: 5px !important;
        font-weight: 700 !important;
    }}

    [data-testid="stSidebar"] {{
        background: {T['sidebar_gradient']} !important;
    }}
    [data-testid="stSidebar"] *,
    [data-testid="stSidebar"] p,
    [data-testid="stSidebar"] span,
    [data-testid="stSidebar"] label {{
        color: #FFFFFF !important;
    }}
    [data-testid="stSidebar"] input, [data-testid="stSidebar"] [data-baseweb="select"] > div {{
        background-color: rgba(255, 255, 255, 0.16) !important;
        color: #FFFFFF !important;
        border: 1px solid rgba(255, 255, 255, 0.4) !important;
    }}

    .stMain input, .stMain textarea, .stMain [data-baseweb="select"] > div,
    .stMain [data-baseweb="base-input"] {{
        background-color: {INPUT_BG} !important;
        color: {INPUT_TEXT} !important;
        border: 1.5px solid {T['primary']} !important;
        border-radius: 8px !important;
    }}
    .stMain input::placeholder, .stMain textarea::placeholder {{
        color: {PLACEHOLDER_COLOR} !important;
        opacity: 1 !important;
    }}

    ul[data-baseweb="menu"] {{
        background-color: {INPUT_BG} !important;
    }}
    ul[data-baseweb="menu"] li {{
        color: {INPUT_TEXT} !important;
    }}

    .stMain [data-testid="stExpander"] {{
        background-color: {AUTO_CARD_BG} !important;
        border: 1.5px solid {T['accent']} !important;
        border-radius: 12px !important;
    }}
    .stMain [data-testid="stExpander"] summary p {{
        color: {AUTO_FONT_COLOR} !important;
        font-weight: 700 !important;
    }}

    .hero-card {{
        background: {AUTO_CARD_BG};
        backdrop-filter: blur(12px);
        border-radius: 20px;
        padding: 2rem;
        border: 1.5px solid {T['coral']};
        box-shadow: 0 10px 30px rgba(0, 0, 0, 0.12);
        display: flex;
        align-items: center;
        gap: 24px;
        margin-bottom: 1.5rem;
    }}

    .glass-card {{
        background: {AUTO_CARD_BG};
        backdrop-filter: blur(10px);
        border-radius: 16px;
        padding: 1.3rem;
        border: 1.5px solid {T['coral']};
        box-shadow: 0 6px 20px rgba(0, 0, 0, 0.08);
        margin-bottom: 1rem;
    }}
    .glass-card strong, .glass-card p, .glass-card h4 {{
        color: {AUTO_FONT_COLOR} !important;
    }}

    .kanban-header {{
        background: linear-gradient(90deg, {T['primary']} 0%, {T['accent']} 100%) !important;
        border-radius: 12px;
        padding: 0.85rem 1rem;
        border-top: 4px solid {T['yellow']};
        margin-bottom: 0.9rem;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
    }}
    .kanban-header *,
    .kanban-header h4 {{
        color: #FFFFFF !important;
    }}

    .badge-pill {{
        display: inline-block;
        padding: 4px 11px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 700;
        background-color: {T['primary']} !important;
        color: #FFFFFF !important;
        margin-right: 6px;
        margin-top: 4px;
    }}

    [data-testid="stMetric"] {{
        background: {AUTO_CARD_BG};
        padding: 15px 20px;
        border-radius: 14px;
        border-left: 5px solid {T['primary']};
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08);
    }}
    [data-testid="stMetricLabel"] p {{
        color: #374151 !important;
    }}
    [data-testid="stMetricValue"] div {{
        color: {AUTO_FONT_COLOR} !important;
        font-weight: 800 !important;
    }}

    .stButton > button, .stFormSubmitButton > button, .stDownloadButton > button {{
        background: linear-gradient(90deg, {T['primary']} 0%, {T['accent']} 100%) !important;
        color: #FFFFFF !important;
        border: none !important;
        border-radius: 10px !important;
        padding: 0.55rem 1.25rem !important;
        font-weight: 700 !important;
        transition: all 0.2s ease;
    }}
    .stButton > button *, .stFormSubmitButton > button *, .stDownloadButton > button * {{
        color: #FFFFFF !important;
    }}
    .stButton > button:hover, .stFormSubmitButton > button:hover, .stDownloadButton > button:hover {{
        transform: translateY(-2px);
        box-shadow: 0 6px 15px rgba(255, 43, 43, 0.35);
    }}

    button[data-baseweb="tab"] p {{
        color: {AUTO_FONT_COLOR} !important;
        font-weight: 600 !important;
    }}
    button[data-baseweb="tab"][aria-selected="true"] p {{
        color: {T['primary']} !important;
        font-weight: 800 !important;
    }}
    button[data-baseweb="tab"][aria-selected="true"] {{
        border-bottom-color: {T['primary']} !important;
    }}

    .stMain .csr-cert-card,
    .stMain .csr-cert-card h1,
    .stMain .csr-cert-card h2,
    .stMain .csr-cert-card p,
    .stMain .csr-cert-card b,
    .stMain .csr-cert-card strong,
    .stMain .csr-cert-card span {{
        color: #111827 !important;
    }}
    .stMain .csr-cert-card .cert-title {{
        color: {T['primary']} !important;
    }}
    .stMain .csr-cert-card .cert-muted {{
        color: #4B5563 !important;
    }}

    /* Rounded polished images across the entire site */
    [data-testid="stImage"] img {{
        border-radius: 16px !important;
        box-shadow: 0 8px 22px rgba(0, 0, 0, 0.12) !important;
        border: 2px solid {T['coral']} !important;
        object-fit: cover !important;
    }}

    /* Subtle hover lift on cards & metrics */
    .glass-card, [data-testid="stMetric"] {{
        transition: transform 0.2s ease, box-shadow 0.2s ease !important;
    }}
    .glass-card:hover, [data-testid="stMetric"]:hover {{
        transform: translateY(-4px) !important;
        box-shadow: 0 12px 26px rgba(255, 43, 43, 0.18) !important;
    }}
</style>
""", unsafe_allow_html=True)

# ----------------------------------
# DYNAMIC SVG LOGO GENERATOR
# ----------------------------------
def render_logo_hero():
    logo_svg = f"""
    <svg width="95" height="95" viewBox="0 0 120 120" fill="none" xmlns="http://www.w3.org/2000/svg">
        <defs>
            <linearGradient id="bgGrad" x1="0" y1="0" x2="120" y2="120" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stop-color="{T['primary']}"/>
                <stop offset="100%" stop-color="{T['accent']}"/>
            </linearGradient>
        </defs>
        <rect width="120" height="120" rx="28" fill="url(#bgGrad)"/>
        <path d="M28 74C28 56.3269 42.3269 42 60 42C77.6731 42 92 56.3269 92 74H28Z" fill="#FFFFFF" fill-opacity="0.96"/>
        <rect x="22" y="78" width="76" height="7" rx="3.5" fill="#FFFFFF" fill-opacity="0.85"/>
        <path d="M60 42C60 28 73 20 84 22C83 34 73 42 60 42Z" fill="{T['sage']}"/>
        <path d="M60 42C60 31 49 25 40 27C41 36 49 42 60 42Z" fill="#FFFFFF" fill-opacity="0.88"/>
        <circle cx="60" cy="61" r="6" fill="{T['yellow']}"/>
    </svg>
    """
    st.markdown(f"""
    <div class="hero-card">
        <div>{logo_svg}</div>
        <div>
            <h1 style="margin:0; color:{AUTO_FONT_COLOR} !important; font-size:2.5rem; font-weight:800; letter-spacing:-0.5px;">
                {live_title}
            </h1>
            <p style="margin:4px 0 0 0; color:{T['accent']} !important; font-size:1.1rem; font-weight:700;">
                {live_tagline}
            </p>
            <p style="margin:6px 0 0 0; color:{AUTO_FONT_COLOR} !important; font-size:0.95rem;">
                {APP_CONFIG['description']}
            </p>
        </div>
    </div>
    """, unsafe_allow_html=True)

# ----------------------------------
# SIDEBAR NAVIGATION & AUTH STATUS
# ----------------------------------
st.sidebar.markdown(f"## {APP_CONFIG['app_icon']} {live_title}")

if st.session_state.auth["logged_in"]:
    st.sidebar.success(
        f"**{st.session_state.auth['role']}:** {st.session_state.auth['org_name']}"
    )
    if st.sidebar.button("🚪 Logout", use_container_width=True):
        st.session_state.auth = {
            "logged_in": False,
            "role": None,
            "username": None,
            "org_name": None
        }
        st.rerun()
else:
    st.sidebar.info("Not logged in. Access portals below.")

nav_options = ["Home", "Login / Register"]
if st.session_state.auth["logged_in"]:
    if st.session_state.auth["role"] == "Donor":
        nav_options.append("Predict Surplus & Donate")
    elif st.session_state.auth["role"] == "NGO":
        nav_options.append("NGO Portal")
else:
    nav_options.extend(["Predict Surplus & Donate", "NGO Portal"])

nav_options.extend([
    "Dispatch & Logistics Board",
    "Reviews & Ratings",
    "Analytics & Certificates"
])

page = st.sidebar.radio("Navigation", nav_options)

st.sidebar.markdown("---")
if st.sidebar.button("🔄 Reload 20 Bengaluru Demo Records", use_container_width=True):
    fresh_seed = generate_bengaluru_seed_data()
    for k in ["donations", "reviews", "donor_profiles", "ngo_requests", "users"]:
        st.session_state[k] = fresh_seed[k]
    save_data()
    st.rerun()

# ==================================
# 1. HOME PAGE (ATTRACTIVE VISUAL UPGRADE)
# ==================================
if page == "Home":
    render_logo_hero()

    # Full-width Hero Banner Image
    if os.path.exists("hero_banner.png"):
        st.image("hero_banner.png", use_container_width=True)
        st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)

    # Live KPI Metrics Strip
    total_posts = len(st.session_state.donations)
    total_claimed_meals = sum(
        d["predicted_surplus"] - d.get("remaining_plates", 0)
        for d in st.session_state.donations
    )
    active_posts = sum(1 for d in st.session_state.donations if d.get("remaining_plates", d["predicted_surplus"]) > 0)
    total_meals = sum(d["predicted_surplus"] for d in st.session_state.donations)
    avg_rating = (
        sum(r["rating"] for r in st.session_state.reviews) / len(st.session_state.reviews)
        if st.session_state.reviews else 5.0
    )

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Total Listings", total_posts)
    col2.metric("Active Batches", active_posts)
    col3.metric("Meals Predicted", total_meals)
    col4.metric("Meals Rescued", total_claimed_meals)
    col5.metric("Community Rating", f"{avg_rating:.1f} ⭐")

    st.markdown("<br>", unsafe_allow_html=True)

    # Visual Feature Cards with Photos
    c1, c2 = st.columns(2, gap="large")
    with c1:
        if os.path.exists("donors_card.png"):
            st.image("donors_card.png", use_container_width=True)
        st.markdown(f"""
        <div class="glass-card" style="border-top:5px solid {T['primary']}; margin-top:-8px;">
            <h3 style="color:{AUTO_FONT_COLOR} !important; margin-top:0;">🍱 For Event Donors & Caterers</h3>
            <p style="color:{AUTO_FONT_COLOR} !important;">
                Forecast leftover plates mid-event, log <b>Cold-Chain & Allergen Checklists</b>,
                auto-calculate <b>AI Rescue Priority Scores</b>, and download verified <b>CSR Impact Certificates</b>.
            </p>
        </div>
        """, unsafe_allow_html=True)

    with c2:
        if os.path.exists("ngos_card.png"):
            st.image("ngos_card.png", use_container_width=True)
        st.markdown(f"""
        <div class="glass-card" style="border-top:5px solid {T['sage']}; margin-top:-8px;">
            <h3 style="color:{AUTO_FONT_COLOR} !important; margin-top:0;">🏢 For Verified NGOs</h3>
            <p style="color:{AUTO_FONT_COLOR} !important;">
                Track pickups on the <b>Live Dispatch Kanban Board</b>,
                execute <b>Split-Claims</b> for mega-events, and award NLP-driven trust badges through reviews.
            </p>
        </div>
        """, unsafe_allow_html=True)

    # How FoodLink Works — 3-Step Visual Strip
    st.markdown(f"""
    <div style="text-align:center; margin:1.5rem 0 0.8rem 0;">
        <h3 style="color:{AUTO_FONT_COLOR} !important; margin:0;">⚡ How FoodLink Works in 3 Simple Steps</h3>
    </div>
    """, unsafe_allow_html=True)

    s1, s2, s3 = st.columns(3)
    with s1:
        st.markdown(f"""
        <div class="glass-card" style="text-align:center; border-top:4px solid {T['primary']};">
            <h2 style="margin:0; font-size:2rem;">1️⃣</h2>
            <h4 style="margin:6px 0; color:{AUTO_FONT_COLOR} !important;">Predict Mid-Event</h4>
            <p style="margin:0; font-size:0.9rem;">Enter prepared vs. served plates and food temperature to spot surplus > 50 plates early.</p>
        </div>
        """, unsafe_allow_html=True)
    with s2:
        st.markdown(f"""
        <div class="glass-card" style="text-align:center; border-top:4px solid {T['accent']};">
            <h2 style="margin:0; font-size:2rem;">2️⃣</h2>
            <h4 style="margin:6px 0; color:{AUTO_FONT_COLOR} !important;">Match & Split-Claim</h4>
            <p style="margin:0; font-size:0.9rem;">AI ranks urgency & matches nearby NGOs. Claim full or partial batches with a 4-digit PIN.</p>
        </div>
        """, unsafe_allow_html=True)
    with s3:
        st.markdown(f"""
        <div class="glass-card" style="text-align:center; border-top:4px solid {T['sage']};">
            <h2 style="margin:0; font-size:2rem;">3️⃣</h2>
            <h4 style="margin:6px 0; color:{AUTO_FONT_COLOR} !important;">Deliver & Certify</h4>
            <p style="margin:0; font-size:0.9rem;">Track live ETAs on the Kanban board, earn NLP trust badges, and export CSR certificates.</p>
        </div>
        """, unsafe_allow_html=True)

# ==================================
# 2. SEPARATE LOGIN & REGISTRATION
# ==================================
elif page == "Login / Register":
    st.markdown('<div class="blue-header-bar"><h2 style="margin:0;">🔐 Role-Based Access Portal</h2><p style="margin:4px 0 0 0;">Sign in with separate credentials for Donors or NGOs, or register a Bengaluru organization.</p></div>', unsafe_allow_html=True)

    tab_donor, tab_ngo, tab_register = st.tabs([
        "🍱 Donor Login",
        "🏢 NGO Login",
        "📝 Register New Account"
    ])

    with tab_donor:
        st.subheader("Donor / Event Organizer Login")
        st.caption("Demo credentials → Username: `donor1` or `chef` | Password: `123`")
        with st.form("donor_login_form"):
            d_user = st.text_input("Donor Username")
            d_pass = st.text_input("Donor Password", type="password")
            d_submit = st.form_submit_button("Login as Donor")

        if d_submit:
            donors = st.session_state.users["donors"]
            if d_user in donors and donors[d_user]["password"] == d_pass:
                st.session_state.auth = {
                    "logged_in": True,
                    "role": "Donor",
                    "username": d_user,
                    "org_name": donors[d_user]["org_name"]
                }
                st.success(f"Welcome back, {donors[d_user]['org_name']}!")
                st.rerun()
            else:
                st.error("Invalid Donor credentials.")

    with tab_ngo:
        st.subheader("NGO Partner Login")
        st.caption("Demo credentials → Username: `ngo1` or `rescue` | Password: `123`")
        with st.form("ngo_login_form"):
            n_user = st.text_input("NGO Username")
            n_pass = st.text_input("NGO Password", type="password")
            n_submit = st.form_submit_button("Login as NGO")

        if n_submit:
            ngos = st.session_state.users["ngos"]
            if n_user in ngos and ngos[n_user]["password"] == n_pass:
                st.session_state.auth = {
                    "logged_in": True,
                    "role": "NGO",
                    "username": n_user,
                    "org_name": ngos[n_user]["org_name"]
                }
                st.success(f"Welcome back, {ngos[n_user]['org_name']}!")
                st.rerun()
            else:
                st.error("Invalid NGO credentials.")

    with tab_register:
        st.subheader("Create New Account")
        with st.form("register_form"):
            reg_role = st.selectbox("Account Type", ["Donor", "NGO"])
            reg_org = st.text_input("Organization / Restaurant / NGO Name")
            reg_zone = st.selectbox("Primary City Zone", list(ZONE_COORDS.keys()))
            reg_diet = st.selectbox("Dietary Profile (For NGOs)", ["Pure Veg", "Any"])
            reg_cold = st.checkbox("Equipped with Cold Storage / Insulated Vans?", value=True)
            reg_user = st.text_input("Choose Username")
            reg_pass = st.text_input("Choose Password", type="password")
            reg_submit = st.form_submit_button("Create Account")

        if reg_submit:
            if not (reg_org and reg_user and reg_pass):
                st.error("Please fill in all fields.")
            else:
                bucket = "donors" if reg_role == "Donor" else "ngos"
                if reg_user in st.session_state.users[bucket]:
                    st.warning("Username already exists. Pick another.")
                else:
                    entry = {"password": reg_pass, "org_name": reg_org, "zone": reg_zone}
                    if reg_role == "NGO":
                        entry["diet_pref"] = reg_diet
                        entry["cold_storage"] = reg_cold
                    st.session_state.users[bucket][reg_user] = entry
                    save_data()
                    st.success(f"{reg_role} account created for **{reg_org}**! You can now log in.")

# ==================================
# 3. PREDICT SURPLUS & DONATE
# ==================================
elif page == "Predict Surplus & Donate":
    if not st.session_state.auth["logged_in"] or st.session_state.auth["role"] != "Donor":
        st.warning("🔒 Please log in with **Donor Credentials** on the **Login / Register** page to post surplus donations.")
        st.stop()

    st.markdown('<div class="blue-header-bar"><h2 style="margin:0;">🍱 Surplus Food Predictor & Safety Log</h2><p style="margin:4px 0 0 0;">Log Bengaluru venue pickups, predict event surplus, and broadcast to verified NGOs.</p></div>', unsafe_allow_html=True)

    username = st.session_state.auth["username"]
    saved_profile = st.session_state.donor_profiles.get(username, {})

    if saved_profile:
        st.caption("✨ Autosaved donor details loaded from your previous session.")

    with st.form("food_form"):
        st.subheader("1. Donor & Pickup Location (Autosaved)")
        c1, c2 = st.columns(2)
        with c1:
            donor_name = st.text_input(
                "Donor / Restaurant Name",
                value=saved_profile.get("donor_name", st.session_state.auth["org_name"])
            )
            contact = st.text_input(
                "Contact Number",
                value=saved_profile.get("contact", "")
            )
        with c2:
            zone = st.selectbox(
                "City Zone",
                list(ZONE_COORDS.keys()),
                index=list(ZONE_COORDS.keys()).index(saved_profile.get("zone", "Central / MG Road"))
            )
            location = st.text_input(
                "Street / Venue Pickup Address",
                value=saved_profile.get("location", "")
            )

        st.subheader("2. Event Surplus Prediction")
        e1, e2 = st.columns(2)
        with e1:
            event_name = st.text_input("Event Name")
            food_item = st.text_input("Food Item (e.g., Bisibele Bath, Veg Biryani, Idli & Sambar)")
            food_category = st.selectbox("Food Category", ["Hot Cooked Meal", "Baked / Dry Goods", "Packaged / Beverages"])
        with e2:
            food_prepared = st.number_input("Food Prepared (plates)", min_value=1, value=500)
            food_served = st.number_input("Food Served So Far (plates)", min_value=0, value=250)
            shelf_life_hrs = st.number_input("Safe Consumption Window (hours)", min_value=1, max_value=24, value=3)

        event_progress = st.slider("Event Completed (%)", 1, 100, 50)

        st.subheader("3. Food Safety & Cold-Chain Checklist")
        s1, s2, s3 = st.columns(3)
        with s1:
            diet_type = st.selectbox("Dietary Classification", ["Pure Veg", "Contains Non-Veg / Egg"])
        with s2:
            temp_status = st.selectbox("Holding Temperature", ["Hot-Held (>60°C)", "Chilled (<5°C)", "Ambient / Room Temp"])
        with s3:
            allergens = st.multiselect("Allergen Tags", ["None", "Dairy", "Nuts", "Gluten", "Soy"], default=["None"])

        hygiene_confirmed = st.checkbox("✅ I confirm food was freshly prepared in hygienic food-grade containers.", value=True)
        submit = st.form_submit_button("Predict Surplus & Broadcast Listing")

    if submit:
        if not hygiene_confirmed:
            st.error("⚠️ Please confirm the food hygiene checklist before publishing a donation.")
            st.stop()

        st.session_state.donor_profiles[username] = {
            "donor_name": donor_name,
            "contact": contact,
            "zone": zone,
            "location": location
        }
        save_data()

        predicted_consumption = (food_served / event_progress) * 100
        predicted_surplus = int(max(0, food_prepared - predicted_consumption))

        st.subheader("Prediction Result")
        r1, r2 = st.columns(2)
        r1.metric("Predicted Final Consumption", f"{int(predicted_consumption)} plates")
        r2.metric("Predicted Surplus", f"{predicted_surplus} plates")

        if predicted_surplus > APP_CONFIG["surplus_threshold"]:
            donation = {
                "id": len(st.session_state.donations) + 1,
                "event_name": event_name or "Community Event",
                "donor_name": donor_name,
                "donor_username": username,
                "contact": contact,
                "zone": zone,
                "location": location or zone,
                "food_item": food_item or "Assorted Meals",
                "food_category": food_category,
                "diet_type": diet_type,
                "temp_status": temp_status,
                "allergens": allergens or ["None"],
                "shelf_life_hrs": shelf_life_hrs,
                "predicted_surplus": predicted_surplus,
                "remaining_plates": predicted_surplus,
                "claims": [],
                "status": "Available",
                "timestamp": datetime.now().strftime("%d-%m-%Y %H:%M")
            }
            priority = compute_priority_score(donation)
            st.session_state.donations.append(donation)
            save_data()

            st.success(f"✅ Listing Published! **AI Rescue Priority Score: {priority}/100**")

            st.subheader("🎯 Multi-Factor NGO Compatibility Matches")
            for ngo in st.session_state.ngo_requests:
                match_pct, reasons = compute_ngo_match_score(donation, ngo)
                st.info(
                    f"**{ngo['ngo']}** — **{match_pct}% Match** (Needs ~{ngo['quantity']} plates) • "
                    f"Factors: {', '.join(reasons)}"
                )
        else:
            st.success(f"✅ No major surplus expected (≤ {APP_CONFIG['surplus_threshold']} plates). Profile details autosaved.")

    my_donations = [d for d in st.session_state.donations if d.get("donor_username") == username]
    if my_donations:
        st.divider()
        st.subheader("📋 Your Listings & NGO Split-Claim PINs")
        for d in reversed(my_donations):
            rem = d.get("remaining_plates", d["predicted_surplus"])
            claims = d.get("claims", [])
            claim_summary = (
                " | ".join([f"{c['ngo']} ({c['plates']} plates, PIN: `{c['pin']}`)" for c in claims])
                if claims else "Awaiting NGO claims"
            )
            st.info(
                f"**#{d['id']} {d['food_item']}** — Remaining: **{rem}/{d['predicted_surplus']} plates** | {claim_summary}"
            )

# ==================================
# 4. NGO PORTAL
# ==================================
elif page == "NGO Portal":
    if not st.session_state.auth["logged_in"] or st.session_state.auth["role"] != "NGO":
        st.warning("🔒 Please log in with **NGO Credentials** on the **Login / Register** page to claim donations.")
        st.stop()

    ngo_org = st.session_state.auth["org_name"]
    ngo_user = st.session_state.auth["username"]
    ngo_profile = st.session_state.users["ngos"].get(ngo_user, {
        "zone": "Central / MG Road", "diet_pref": "Any", "cold_storage": True
    })

    st.markdown(f'<div class="blue-header-bar"><h2 style="margin:0;">🏢 NGO Rescue Portal — {ngo_org}</h2><p style="margin:4px 0 0 0;">Zone: {ngo_profile.get("zone", "Central")} • Diet: {ngo_profile.get("diet_pref", "Any")} • Cold Storage: {"Yes" if ngo_profile.get("cold_storage", True) else "No"}</p></div>', unsafe_allow_html=True)

    c_filt, c_sort = st.columns(2)
    with c_filt:
        filter_status = st.radio("Filter Listings:", ["All", "Available Plates > 0", "Claimed by Us"], horizontal=True)
    with c_sort:
        sort_by = st.selectbox("Sort Order:", ["AI Rescue Priority (Highest First)", "Compatibility Match %", "Newest First"])

    if len(st.session_state.donations) == 0:
        st.info("No donations listed yet. Check back soon!")
    else:
        enriched = []
        for item in st.session_state.donations:
            if "remaining_plates" not in item:
                item["remaining_plates"] = 0 if item.get("status") == "Claimed" else item["predicted_surplus"]
            if "claims" not in item:
                item["claims"] = []
                if item.get("claimed_by"):
                    item["claims"].append({
                        "ngo": item["claimed_by"],
                        "plates": item["predicted_surplus"],
                        "pin": item.get("pickup_pin", "1234"),
                        "reviewed": item.get("reviewed", False),
                        "delivered": False
                    })

            p_score = compute_priority_score(item)
            m_score, m_reasons = compute_ngo_match_score(item, ngo_profile)
            enriched.append((item, p_score, m_score, m_reasons))

        if sort_by == "AI Rescue Priority (Highest First)":
            enriched.sort(key=lambda x: x[1], reverse=True)
        elif sort_by == "Compatibility Match %":
            enriched.sort(key=lambda x: x[2], reverse=True)
        else:
            enriched.reverse()

        for item, p_score, m_score, m_reasons in enriched:
            rem_plates = item["remaining_plates"]
            my_claims = [c for c in item["claims"] if c["ngo"] == ngo_org]

            if filter_status == "Available Plates > 0" and rem_plates <= 0:
                continue
            if filter_status == "Claimed by Us" and not my_claims:
                continue

            shelf_hrs = item.get("shelf_life_hrs", 4)
            urgency_label = "🔥 CRITICAL" if p_score >= 75 else ("⚡ HIGH" if p_score >= 50 else "🟢 MODERATE")

            with st.container():
                st.markdown(f"""
                <div class="glass-card">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                        <h4 style="margin:0; color:{AUTO_FONT_COLOR} !important;">Donation #{item['id']} — {item['food_item']}</h4>
                        <div>
                            <span class="badge-pill">{urgency_label} • Priority: {p_score}/100</span>
                            <span class="badge-pill">🎯 {m_score}% NGO Match</span>
                        </div>
                    </div>
                    <p style="margin:4px 0 0 0; color:{AUTO_FONT_COLOR} !important; opacity:0.85; font-size:0.85rem;">
                        Posted: {item['timestamp']} • {item.get('diet_type', 'Pure Veg')} • {item.get('temp_status', 'Hot-Held (>60°C)')} • Window: {shelf_hrs} hrs
                    </p>
                </div>
                """, unsafe_allow_html=True)

                col1, col2 = st.columns(2)
                with col1:
                    st.write(f"**Donor:** {item['donor_name']} ({item['event_name']})")
                    st.write(f"**Zone & Address:** {item.get('zone', 'Central')} — {item['location']}")
                    st.write(f"**Allergens:** {', '.join(item.get('allergens', ['None']))}")
                with col2:
                    st.write(f"**Contact:** {item['contact']}")
                    st.write(f"**Available Surplus:** **{rem_plates}** / {item['predicted_surplus']} plates")
                    st.write(f"**Match Notes:** {', '.join(m_reasons)}")

                if rem_plates > 0:
                    with st.form(f"split_claim_form_{item['id']}"):
                        sc1, sc2 = st.columns([2, 1])
                        with sc1:
                            claim_qty = st.number_input(
                                f"Plates to Claim (Split-Claim up to {rem_plates})",
                                min_value=1,
                                max_value=rem_plates,
                                value=rem_plates,
                                key=f"qty_{item['id']}"
                            )
                        with sc2:
                            st.write("")
                            claim_btn = st.form_submit_button(f"Claim {claim_qty} Plates")

                        if claim_btn:
                            new_pin = str(random.randint(1000, 9999))
                            item["remaining_plates"] -= int(claim_qty)
                            item["status"] = "Claimed" if item["remaining_plates"] == 0 else "Partially Claimed"
                            item["claims"].append({
                                "ngo": ngo_org,
                                "plates": int(claim_qty),
                                "pin": new_pin,
                                "reviewed": False,
                                "delivered": False
                            })
                            save_data()
                            st.success(f"Claimed {claim_qty} plates! Verification PIN: `{new_pin}`")
                            st.rerun()

                for idx, c in enumerate(item["claims"]):
                    if c["ngo"] == ngo_org:
                        st.info(f"✅ You claimed **{c['plates']} plates** | 🔐 Pickup Verification PIN: **`{c['pin']}`**")
                        if not c.get("reviewed", False):
                            with st.expander(f"⭐ Rate & Review Pickup ({c['plates']} plates)"):
                                with st.form(f"rev_form_{item['id']}_{idx}"):
                                    stars = st.select_slider(
                                        "Food Quality & Packaging Rating",
                                        options=[1, 2, 3, 4, 5],
                                        value=5
                                    )
                                    comment = st.text_area(
                                        "Feedback for Donor (Required to submit rating) *",
                                        placeholder="Write about hygiene, temperature, packaging, and handover timing..."
                                    )
                                    if st.form_submit_button("Submit Review"):
                                        if not comment or not comment.strip():
                                            st.error("⚠️ Please write a comment in the feedback box before submitting your rating.")
                                        else:
                                            st.session_state.reviews.append({
                                                "donation_id": item["id"],
                                                "donor_name": item["donor_name"],
                                                "ngo_name": ngo_org,
                                                "food_item": item["food_item"],
                                                "rating": stars,
                                                "comment": comment.strip(),
                                                "timestamp": datetime.now().strftime("%d-%m-%Y %H:%M")
                                            })
                                            c["reviewed"] = True
                                            c["delivered"] = True
                                            save_data()
                                            st.success("Thank you! Your review has been published.")
                                            st.rerun()
                st.divider()

# ==================================
# 5. LIVE DISPATCH & LOGISTICS BOARD (KANBAN)
# ==================================
elif page == "Dispatch & Logistics Board":
    st.markdown('<div class="blue-header-bar"><h2 style="margin:0;">🚚 Live Dispatch & Logistics Board</h2><p style="margin:4px 0 0 0;">Bengaluru operational control tower tracking batches from pickup readiness to verified delivery.</p></div>', unsafe_allow_html=True)

    ready_batches = []
    in_transit_claims = []
    delivered_claims = []

    for d in st.session_state.donations:
        rem = d.get("remaining_plates", d["predicted_surplus"])
        if rem > 0:
            ready_batches.append((d, rem))
        for idx, c in enumerate(d.get("claims", [])):
            if c.get("delivered") or c.get("reviewed"):
                delivered_claims.append((d, c, idx))
            else:
                in_transit_claims.append((d, c, idx))

    # Top Operational KPI Strip
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("🟡 Ready for Pickup", f"{len(ready_batches)} Batches")
    k2.metric("🚚 In Transit (PIN Active)", f"{len(in_transit_claims)} Rescues")
    k3.metric("✅ Delivered & Verified", f"{len(delivered_claims)} Handovers")
    cold_logged = sum(1 for d in st.session_state.donations if d.get("temp_status"))
    k4.metric("❄️ Cold-Chain Logged", f"{cold_logged}/{len(st.session_state.donations)} Batches")

    st.divider()

    # Optional Zone Filter
    zone_filter = st.selectbox(
        "Filter Dispatch Board by Bengaluru Zone:",
        ["All Zones"] + list(ZONE_COORDS.keys())
    )

    col_ready, col_transit, col_done = st.columns(3)

    # COLUMN 1: READY FOR PICKUP
    with col_ready:
        st.markdown(f"""
        <div class="kanban-header">
            <h4 style="margin:0;">🟡 READY FOR PICKUP ({len(ready_batches)})</h4>
        </div>
        """, unsafe_allow_html=True)

        shown_ready = 0
        for d, rem in ready_batches:
            if zone_filter != "All Zones" and d.get("zone") != zone_filter:
                continue
            shown_ready += 1
            p_score = compute_priority_score(d)
            st.markdown(f"""
            <div class="glass-card">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <strong>#{d['id']} {d['donor_name']}</strong>
                    <span class="badge-pill">Priority {p_score}/100</span>
                </div>
                <p style="margin:6px 0 2px 0;">🍲 <b>{rem} plates</b> • {d['food_item']}</p>
                <p style="margin:2px 0;">📍 {d.get('zone', 'Central')}</p>
                <p style="margin:2px 0;">🌡️ {d.get('temp_status', 'Hot-Held')} • ⏳ Window: {d.get('shelf_life_hrs', 4)}h</p>
            </div>
            """, unsafe_allow_html=True)

        if shown_ready == 0:
            st.info("No unclaimed surplus batches in this zone.")

    # COLUMN 2: IN TRANSIT
    with col_transit:
        st.markdown(f"""
        <div class="kanban-header">
            <h4 style="margin:0;">🚚 IN TRANSIT ({len(in_transit_claims)})</h4>
        </div>
        """, unsafe_allow_html=True)

        shown_transit = 0
        for d, c, c_idx in in_transit_claims:
            if zone_filter != "All Zones" and d.get("zone") != zone_filter:
                continue
            shown_transit += 1
            ngo_zone = "Central / MG Road"
            for u_info in st.session_state.users["ngos"].values():
                if u_info.get("org_name") == c["ngo"]:
                    ngo_zone = u_info.get("zone", ngo_zone)
                    break
            est_km, est_mins = estimate_zone_transit(ngo_zone, d.get("zone", "Central / MG Road"))

            st.markdown(f"""
            <div class="glass-card">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <strong>🚚 {c['ngo']}</strong>
                    <span class="badge-pill">ETA ~{est_mins} mins</span>
                </div>
                <p style="margin:6px 0 2px 0;">From: <b>{d['donor_name']}</b> (#{d['id']})</p>
                <p style="margin:2px 0;">🍲 <b>{c['plates']} plates</b> • {d['food_item']}</p>
                <p style="margin:2px 0;">🔐 Pickup PIN: <code>{c['pin']}</code> • ~{est_km} km</p>
            </div>
            """, unsafe_allow_html=True)

            if st.button(f"✅ Mark Delivered (#{d['id']} • {c['ngo']})", key=f"deliver_{d['id']}_{c_idx}", use_container_width=True):
                c["delivered"] = True
                save_data()
                st.success(f"Handover verified for {c['ngo']}!")
                st.rerun()

        if shown_transit == 0:
            st.info("No pickups currently in transit.")

    # COLUMN 3: DELIVERED & VERIFIED
    with col_done:
        st.markdown(f"""
        <div class="kanban-header">
            <h4 style="margin:0;">✅ DELIVERED & VERIFIED ({len(delivered_claims)})</h4>
        </div>
        """, unsafe_allow_html=True)

        shown_done = 0
        for d, c, _ in delivered_claims:
            if zone_filter != "All Zones" and d.get("zone") != zone_filter:
                continue
            shown_done += 1
            review_tag = "⭐ Reviewed" if c.get("reviewed") else "🕒 Awaiting Review"
            st.markdown(f"""
            <div class="glass-card">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <strong>{c['ngo']}</strong>
                    <span class="badge-pill">{review_tag}</span>
                </div>
                <p style="margin:6px 0 2px 0;">🍲 <b>{c['plates']} plates</b> delivered from {d['donor_name']}</p>
                <p style="margin:2px 0;">📍 {d.get('zone', 'Central')} • PIN <code>{c['pin']}</code> Verified</p>
            </div>
            """, unsafe_allow_html=True)

        if shown_done == 0:
            st.info("No completed deliveries recorded yet.")

# ==================================
# 6. REVIEWS & RATINGS (WITH NLP BADGES)
# ==================================
elif page == "Reviews & Ratings":
    st.markdown('<div class="blue-header-bar"><h2 style="margin:0;">⭐ Community Reviews & NLP Trust Badges</h2><p style="margin:4px 0 0 0;">Transparent feedback from Bengaluru NGO partners with automatic keyword-extracted quality badges.</p></div>', unsafe_allow_html=True)

    if not st.session_state.reviews:
        st.info("No reviews submitted yet. Once an NGO claims a donation, they can leave a rating with a comment here.")
    else:
        avg_score = sum(r["rating"] for r in st.session_state.reviews) / len(st.session_state.reviews)
        m1, m2 = st.columns(2)
        m1.metric("Average Donor Rating", f"{avg_score:.2f} / 5.0 ⭐")
        m2.metric("Total Verified Reviews", len(st.session_state.reviews))

        st.subheader("🏅 Earned Donor Trust Badges (NLP Sentiment Analysis)")
        donor_comments = {}
        for r in st.session_state.reviews:
            donor_comments.setdefault(r["donor_name"], []).append(r["comment"])

        for d_name, comms in donor_comments.items():
            badges = extract_nlp_badges(comms)
            badge_html = "".join([f"<span class='badge-pill'>{b}</span>" for b in badges]) or "<span class='badge-pill'>🌟 Verified Partner</span>"
            st.markdown(f"""
            <div class="glass-card">
                <strong style="color:{AUTO_FONT_COLOR} !important;">{d_name}</strong><br>
                {badge_html}
            </div>
            """, unsafe_allow_html=True)

        st.divider()

        for rev in reversed(st.session_state.reviews):
            star_str = "⭐" * rev["rating"]
            st.markdown(f"""
            <div class="glass-card">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <h4 style="margin:0; color:{AUTO_FONT_COLOR} !important;">{rev['donor_name']} — {star_str}</h4>
                    <span style="color:#4B5563 !important; font-size:0.85rem;">{rev['timestamp']}</span>
                </div>
                <p style="margin:6px 0; color:{T['accent']} !important; font-weight:700;">
                    Reviewed by {rev['ngo_name']} • Item: {rev['food_item']} (Donation #{rev['donation_id']})
                </p>
                <p style="margin:4px 0 0 0; color:{AUTO_FONT_COLOR} !important;">"{rev['comment']}"</p>
            </div>
            """, unsafe_allow_html=True)

# ==================================
# 7. ANALYTICS & CSR CERTIFICATES
# ==================================
elif page == "Analytics & Certificates":
    st.markdown('<div class="blue-header-bar"><h2 style="margin:0;">📊 Food Rescue Analytics & CSR Certificates</h2><p style="margin:4px 0 0 0;">Bengaluru zone distribution, surplus metrics, and downloadable zero-waste impact certificates.</p></div>', unsafe_allow_html=True)

    total_donations = len(st.session_state.donations)
    total_meals_predicted = sum(d["predicted_surplus"] for d in st.session_state.donations)
    total_meals_rescued = sum(
        d["predicted_surplus"] - d.get("remaining_plates", 0)
        for d in st.session_state.donations
    )
    rescue_rate = (total_meals_rescued / total_meals_predicted * 100) if total_meals_predicted > 0 else 0

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Listings", total_donations)
    col2.metric("Meals Predicted", total_meals_predicted)
    col3.metric("Meals Rescued", total_meals_rescued)
    col4.metric("Rescue Efficiency", f"{rescue_rate:.1f}%")

    st.divider()

    st.subheader("🥧 Distribution & Hunger Hotspot Breakdown")

    if total_donations > 0:
        chart_col1, chart_col2 = st.columns(2)

        with chart_col1:
            df_donations = pd.DataFrame(st.session_state.donations)
            fig_donors = px.pie(
                df_donations,
                names="donor_name",
                values="predicted_surplus",
                title="Share of Surplus Meals by Donor",
                hole=0.45,
                color_discrete_sequence=T["chart_colors"],
                template="plotly_white"
            )
            fig_donors.update_traces(
                textfont=dict(color="#111827", size=12)
            )
            fig_donors.update_layout(
                paper_bgcolor="#FFFFFF",
                plot_bgcolor="#FFFFFF",
                font=dict(family=f"{B_FONT}, sans-serif", color="#111827"),
                title=dict(font=dict(color="#111827", size=16)),
                legend=dict(font=dict(color="#111827")),
                hoverlabel=dict(bgcolor="#FFFFFF", font_color="#111827"),
                margin=dict(t=60, b=20, l=20, r=20)
            )
            st.plotly_chart(fig_donors, use_container_width=True)

        with chart_col2:
            zone_supply = df_donations.groupby("zone")["predicted_surplus"].sum().reset_index()
            zone_supply.rename(columns={"predicted_surplus": "Plates"}, inplace=True)
            fig_zones = px.bar(
                zone_supply,
                x="zone",
                y="Plates",
                title="Surplus Volume by Bengaluru Zone (Hotspot View)",
                color="zone",
                color_discrete_sequence=T["chart_colors"],
                template="plotly_white"
            )
            fig_zones.update_layout(
                paper_bgcolor="#FFFFFF",
                plot_bgcolor="#FFFFFF",
                font=dict(family=f"{B_FONT}, sans-serif", color="#111827"),
                title=dict(font=dict(color="#111827", size=16)),
                xaxis=dict(title="", tickfont=dict(color="#111827")),
                yaxis=dict(title="Plates", title_font=dict(color="#111827"), tickfont=dict(color="#111827"), gridcolor="#E5E7EB"),
                hoverlabel=dict(bgcolor="#FFFFFF", font_color="#111827"),
                showlegend=False,
                margin=dict(t=60, b=40, l=40, r=20)
            )
            st.plotly_chart(fig_zones, use_container_width=True)

        csv_data = df_donations.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="📥 Download Complete Rescue Audit Log (CSV)",
            data=csv_data,
            file_name=f"{live_title.lower().replace(' ', '_')}_audit.csv",
            mime="text/csv"
        )
    else:
        st.info("Add at least one donation listing to generate charts and audit reports.")

    st.divider()

    st.subheader("📜 Generate Verified CSR & Sustainability Impact Certificate")
    donor_stats = {}
    for donation in st.session_state.donations:
        d_name = donation["donor_name"]
        donor_stats[d_name] = donor_stats.get(d_name, 0) + donation["predicted_surplus"]

    if donor_stats:
        cert_donor = st.selectbox("Select Donor Organization for Certificate", list(donor_stats.keys()))
        cert_meals = donor_stats[cert_donor]
        cert_co2 = cert_meals * 0.5
        cert_date = datetime.now().strftime("%B %d, %Y")

        cert_html = f"""
        <div class="csr-cert-card" style="background:#FFFFFF; color:#111827; border:6px double {T['primary']}; border-radius:16px; padding:2.2rem; text-align:center; margin:1rem 0;">
            <h2 class="cert-title" style="color:{T['primary']} !important; margin-bottom:0.2rem;">CERTIFICATE OF ZERO-WASTE IMPACT</h2>
            <p class="cert-muted" style="color:#4B5563 !important; font-size:0.95rem;">Issued by <b style="color:#111827 !important;">{live_title}</b> Food Rescue Network (Bengaluru)</p>
            <hr style="border-color:{T['accent']}; margin:1rem 0;">
            <p style="color:#111827 !important; font-size:1.05rem;">This proudly certifies that</p>
            <h1 style="color:#111827 !important; margin:0.4rem 0;">{cert_donor}</h1>
            <p style="color:#111827 !important; font-size:1.05rem;">
                has rescued <b style="color:#111827 !important;">{cert_meals} surplus meals</b> and prevented approximately <b style="color:#111827 !important;">{cert_co2:.1f} kg of CO₂</b> emissions
                through verified NGO partnerships across Bengaluru.
            </p>
            <p class="cert-muted" style="color:#4B5563 !important; font-size:0.85rem; margin-top:1.5rem;">Verified Date: {cert_date}</p>
        </div>
        """
        st.markdown(cert_html, unsafe_allow_html=True)

        st.download_button(
            label=f"🏅 Download {cert_donor} Impact Certificate (HTML / Print-to-PDF)",
            data=cert_html.encode("utf-8"),
            file_name=f"{cert_donor.lower().replace(' ', '_')}_certificate.html",
            mime="text/html"
        )
    else:
        st.info("Post a donation first to unlock downloadable CSR Impact Certificates.")