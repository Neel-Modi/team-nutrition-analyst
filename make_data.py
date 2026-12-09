# Builds nutrition.db with synthetic data: 30 athletes, 60 days of meals.
# Columns in meals match the Team Nutrition Log sheet from Project A.
import os
import random
import sqlite3
from datetime import date, datetime, timedelta

SEED = 402
START_DAY = date(2026, 10, 5)
N_DAYS = 60
N_ATHLETES = 30
REVIEW_THRESHOLD = 0.6  # same cutoff Project A uses for "Needs review"

SCHEMA = """
CREATE TABLE IF NOT EXISTS athletes (
    athlete_id TEXT PRIMARY KEY,
    sport TEXT,
    kcal_target INTEGER,
    protein_target_g INTEGER
);

CREATE TABLE IF NOT EXISTS meals (
    meal_id INTEGER PRIMARY KEY AUTOINCREMENT,
    logged_at TEXT NOT NULL,
    athlete_id TEXT NOT NULL REFERENCES athletes(athlete_id),
    meal TEXT,
    items TEXT,
    kcal REAL,
    protein_g REAL,
    carbs_g REAL,
    fat_g REAL,
    min_conf REAL,
    status TEXT
);

CREATE VIEW IF NOT EXISTS daily_totals AS
SELECT athlete_id,
       date(logged_at) AS day,
       COUNT(*) AS n_meals,
       SUM(kcal) AS kcal,
       SUM(protein_g) AS protein_g,
       SUM(carbs_g) AS carbs_g,
       SUM(fat_g) AS fat_g
FROM meals
GROUP BY athlete_id, date(logged_at);
"""

# sport: (kcal target range, protein g per kcal of target), roughly what
# sports dietitians use for college athletes
SPORTS = {
    "Football": ((3600, 4200), 0.047),
    "Soccer": ((2900, 3300), 0.046),
    "Swimming": ((3000, 3500), 0.045),
    "Basketball": ((3000, 3500), 0.045),
    "Track": ((2500, 2900), 0.048),
}

# food: (kcal, protein, carbs, fat) per 100 g, close to USDA FoodData Central values
FOODS = {
    "grilled chicken breast": (165, 31.0, 0.0, 3.6),
    "white rice": (130, 2.7, 28.2, 0.3),
    "brown rice": (123, 2.7, 25.6, 1.0),
    "broccoli": (35, 2.4, 7.2, 0.4),
    "scrambled eggs": (149, 10.0, 1.6, 11.0),
    "whole wheat toast": (252, 12.5, 42.7, 3.5),
    "oatmeal": (71, 2.5, 12.0, 1.5),
    "banana": (89, 1.1, 22.8, 0.3),
    "greek yogurt": (59, 10.2, 3.6, 0.4),
    "granola": (471, 10.0, 64.0, 20.0),
    "chocolate milk": (83, 3.2, 12.0, 2.5),
    "turkey sandwich": (220, 14.0, 24.0, 7.0),
    "spaghetti with meat sauce": (150, 7.5, 18.0, 5.0),
    "salmon fillet": (208, 20.4, 0.0, 13.4),
    "baked potato": (93, 2.5, 21.0, 0.1),
    "beef burrito": (200, 8.1, 22.0, 8.3),
    "caesar salad": (190, 4.6, 7.0, 16.0),
    "peanut butter": (588, 25.0, 20.0, 50.0),
    "apple": (52, 0.3, 13.8, 0.2),
    "protein bar": (350, 30.0, 40.0, 9.0),
    "trail mix": (462, 13.8, 44.9, 29.4),
    "cheese pizza": (266, 11.4, 33.3, 9.7),
    "black beans": (132, 8.9, 23.7, 0.5),
    "steak": (271, 25.0, 0.0, 19.0),
}

# meal type: list of (food, typical grams) combos
MENUS = {
    "Breakfast": [
        [("scrambled eggs", 120), ("whole wheat toast", 60)],
        [("oatmeal", 300), ("banana", 120)],
        [("greek yogurt", 200), ("granola", 60), ("banana", 120)],
    ],
    "Lunch": [
        [("grilled chicken breast", 150), ("white rice", 200), ("broccoli", 80)],
        [("turkey sandwich", 250), ("apple", 150)],
        [("caesar salad", 200), ("grilled chicken breast", 120)],
        [("beef burrito", 350), ("black beans", 100)],
    ],
    "Dinner": [
        [("spaghetti with meat sauce", 400)],
        [("salmon fillet", 170), ("brown rice", 200), ("broccoli", 100)],
        [("steak", 200), ("baked potato", 250)],
        [("cheese pizza", 300), ("caesar salad", 100)],
    ],
    "Snack": [
        [("banana", 120), ("chocolate milk", 350)],
        [("protein bar", 60)],
        [("trail mix", 60)],
        [("apple", 150), ("peanut butter", 32)],
    ],
}
MEAL_HOURS = {"Breakfast": (7, 9), "Lunch": (11, 14), "Dinner": (17, 20), "Snack": (15, 22)}


def create_tables(conn):
    conn.executescript(SCHEMA)


def make_athletes(rng):
    sports = list(SPORTS)
    athletes = []
    for i in range(1, N_ATHLETES + 1):
        sport = sports[(i - 1) % len(sports)]
        (lo, hi), protein_ratio = SPORTS[sport]
        kcal_target = rng.randrange(lo, hi + 1, 50)
        protein_target = int(round(kcal_target * protein_ratio / 5) * 5)
        athletes.append((f"A{i:02d}", sport, kcal_target, protein_target))
    return athletes


def make_meal(rng, meal_type, day, scale):
    combo = rng.choice(MENUS[meal_type])
    parts = []
    totals = [0.0, 0.0, 0.0, 0.0]
    for food, grams in combo:
        g = round(grams * scale * rng.uniform(0.75, 1.25) / 5) * 5
        parts.append(f"{food} {g} g")
        per100 = FOODS[food]
        for k in range(4):
            totals[k] += per100[k] * g / 100
    # min_conf is the lowest item confidence Gemini gave in Project A
    min_conf = round(min(rng.betavariate(8, 2) for _ in combo), 2)
    status = "Logged" if min_conf >= REVIEW_THRESHOLD else "Needs review"
    h0, h1 = MEAL_HOURS[meal_type]
    t = datetime(day.year, day.month, day.day, rng.randint(h0, h1 - 1), rng.randint(0, 59))
    return (
        t.strftime("%Y-%m-%d %H:%M"),
        meal_type,
        ", ".join(parts),
        round(totals[0]),
        round(totals[1], 1),
        round(totals[2], 1),
        round(totals[3], 1),
        min_conf,
        status,
    )


def make_meals(rng, athletes):
    rows = []
    for athlete_id, sport, kcal_target, protein_target in athletes:
        # how much of their target this athlete usually eats, and how often they log
        intake = rng.uniform(0.75, 1.05)
        log_rate = rng.uniform(0.80, 0.98)
        # base menu is about 2000 kcal, so scale portions toward the target
        scale = intake * kcal_target / 2000
        for d in range(N_DAYS):
            day = START_DAY + timedelta(days=d)
            if rng.random() > log_rate:
                continue  # athlete skipped logging that day
            for meal_type in ["Breakfast", "Lunch", "Dinner"]:
                if rng.random() < 0.9:
                    rows.append((athlete_id,) + make_meal(rng, meal_type, day, scale))
            for _ in range(rng.choice([0, 1, 1, 2])):
                rows.append((athlete_id,) + make_meal(rng, "Snack", day, scale))
    rows.sort(key=lambda r: r[1])
    return rows


def build(db_path="nutrition.db"):
    if os.path.exists(db_path):
        os.remove(db_path)
    rng = random.Random(SEED)
    athletes = make_athletes(rng)
    meals = make_meals(rng, athletes)

    conn = sqlite3.connect(db_path)
    create_tables(conn)
    conn.executemany("INSERT INTO athletes VALUES (?, ?, ?, ?)", athletes)
    conn.executemany(
        "INSERT INTO meals (athlete_id, logged_at, meal, items, kcal, protein_g, carbs_g, fat_g, min_conf, status) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        meals,
    )
    conn.commit()
    conn.close()
    print(f"wrote {db_path}: {len(athletes)} athletes, {len(meals)} meals, "
          f"{START_DAY} to {START_DAY + timedelta(days=N_DAYS - 1)}")


if __name__ == "__main__":
    build(os.getenv("NUTRITION_DB", "nutrition.db"))
