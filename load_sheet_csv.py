# Loads a CSV export of the Project A "Team Nutrition Log" sheet (meals tab)
# into a SQLite database with the same tables as the synthetic data.
# Usage:  python load_sheet_csv.py meals.csv --db real_nutrition.db
# Then point the app at it:  NUTRITION_DB=real_nutrition.db streamlit run app.py
import argparse
import sqlite3

import pandas as pd

from make_data import REVIEW_THRESHOLD, create_tables

COLUMNS = ["logged_at", "athlete_id", "meal", "items", "kcal", "protein_g", "carbs_g", "fat_g", "min_conf", "status"]

# targets used for athletes that are not in the athletes table yet;
# staff should replace these with each athlete's real targets
DEFAULT_TARGETS = (3000, 140)

# the final Project A sheet names some columns differently from the proposal
# slide, so rename them to the names the database uses
SHEET_NAMES = {
    "timestamp": "logged_at",
    "meal_type": "meal",
    "foods": "items",
    "usda_kcal": "kcal",
    "min_confidence": "min_conf",
}


def norm_status(s):
    # Project A writes "Logged" / "Needs review" (the proposal slide said
    # "Logged automatically" / "Needs staff review"), so map both to one form
    s = str(s).strip().lower()
    if "review" in s:
        return "Needs review"
    # a meal that staff approved in Project A counts as logged
    if s.startswith("logged") or s == "approved":
        return "Logged"
    return None


def clean(df):
    # sheet headers can look like "items (Gemini)", so keep only the first word
    df.columns = [c.strip().lower().split(" ")[0] for c in df.columns]
    df = df.rename(columns=SHEET_NAMES)
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"CSV is missing columns: {missing}")
    # a staff replay or override writes a new row that points back to the old
    # one through parent_meal_id, so the old row is left out to avoid counting
    # the same meal twice
    if "parent_meal_id" in df.columns and "meal_id" in df.columns:
        replaced = set(df["parent_meal_id"].dropna().astype(str))
        df = df[~df["meal_id"].astype(str).isin(replaced)]
    df = df[COLUMNS].copy()

    df["logged_at"] = pd.to_datetime(df["logged_at"]).dt.strftime("%Y-%m-%d %H:%M")
    df["athlete_id"] = df["athlete_id"].astype(str).str.strip().str.upper()
    for c in ["kcal", "protein_g", "carbs_g", "fat_g", "min_conf"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    df["status"] = df["status"].map(norm_status)
    # if the status cell is blank, use the same threshold Project A uses
    no_status = df["status"].isna() & df["min_conf"].notna()
    df.loc[no_status, "status"] = df.loc[no_status, "min_conf"].map(
        lambda x: "Logged" if x >= REVIEW_THRESHOLD else "Needs review")
    return df


def load(csv_path, db_path):
    df = clean(pd.read_csv(csv_path))
    conn = sqlite3.connect(db_path)
    create_tables(conn)

    known = {r[0] for r in conn.execute("SELECT athlete_id FROM athletes")}
    new_ids = sorted(set(df["athlete_id"]) - known)
    conn.executemany(
        "INSERT INTO athletes VALUES (?, ?, ?, ?)",
        [(a, "Unknown", *DEFAULT_TARGETS) for a in new_ids],
    )
    # skip rows that were loaded before, so running the loader twice is safe
    seen = set(conn.execute("SELECT logged_at, athlete_id, meal FROM meals").fetchall())
    keep = [(r.logged_at, r.athlete_id, r.meal) not in seen for r in df.itertuples()]
    skipped = len(df) - sum(keep)
    df = df[keep]
    df.to_sql("meals", conn, if_exists="append", index=False)
    conn.commit()
    conn.close()

    print(f"loaded {len(df)} meals into {db_path} ({skipped} already there, skipped)")
    if new_ids:
        print(f"added {len(new_ids)} new athletes with default targets {DEFAULT_TARGETS}: {', '.join(new_ids)}")
        print("update their sport and targets in the athletes table before using target questions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load a Team Nutrition Log CSV export into SQLite")
    parser.add_argument("csv")
    parser.add_argument("--db", default="real_nutrition.db")
    args = parser.parse_args()
    load(args.csv, args.db)
