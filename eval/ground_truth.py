# Computes the correct answer to each evaluation question with pandas,
# without any SQL, and writes eval/expected.json.
# Usage (from the project folder):  python eval/ground_truth.py
import json
import os
import sqlite3
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
DB_PATH = os.getenv("NUTRITION_DB", str(HERE.parent / "nutrition.db"))

conn = sqlite3.connect(DB_PATH)
athletes = pd.read_sql("SELECT * FROM athletes", conn)
meals = pd.read_sql("SELECT * FROM meals", conn)
conn.close()

meals["day"] = pd.to_datetime(meals["logged_at"]).dt.strftime("%Y-%m-%d")

# daily totals per athlete, built in pandas (same idea as the daily_totals view)
daily = meals.groupby(["athlete_id", "day"], as_index=False)[["kcal", "protein_g", "carbs_g", "fat_g"]].sum()
daily = daily.merge(athletes, on="athlete_id")

last_day = pd.Timestamp(meals["day"].max())
week_start = (last_day - pd.Timedelta(days=6)).strftime("%Y-%m-%d")
week = daily[daily["day"] >= week_start]
all_days = pd.date_range(meals["day"].min(), meals["day"].max()).strftime("%Y-%m-%d")

questions = []


def add(question, kind, answer, tol=None):
    questions.append({"id": len(questions) + 1, "question": question, "type": kind, "answer": answer, "tol": tol})


# 1
add("How many athletes are on the team?", "number", len(athletes), 0)

# 2
add("How many meals have been logged in total?", "number", len(meals), 0)

# 3
add("How many meals are currently in the staff review queue?", "number",
    int((meals["status"] == "Needs review").sum()), 0)

# 4
rate = 100 * (meals["status"] == "Needs review").mean()
add("What percent of all meals were sent to staff review?", "percent", round(rate, 1), 0.15)

# 5 (the example question from the proposal, slide 8)
under = week[week["protein_g"] < week["protein_target_g"]].groupby("athlete_id").size()
add("Which athletes were under their protein target on 3 or more days this week?", "ids",
    sorted(under[under >= 3].index))

# 6
a07 = daily[daily["athlete_id"] == "A07"]["protein_g"].mean()
add("What was A07's average daily protein intake over the whole period?", "number", round(a07, 1), 0.15)

# 7
sport_avg = daily.groupby("sport")["kcal"].mean()
add("Which sport has the highest average daily calorie intake?", "text", sport_avg.idxmax())

# 8
pct = daily.groupby("athlete_id").agg(kcal=("kcal", "mean"), target=("kcal_target", "first"))
pct["pct"] = 100 * pct["kcal"] / pct["target"]
add("Which athlete has the lowest average daily calories as a percent of their calorie target?", "ids",
    [pct["pct"].idxmin()])

# 9
a12_days = set(meals[meals["athlete_id"] == "A12"]["day"])
add("On how many days between 2026-10-05 and 2026-12-03 did A12 log no meals at all?", "number",
    int(sum(d not in a12_days for d in all_days)), 0)

# 10
per_day = meals.groupby("day").size()
add("On which date were the most meals logged across the team?", "date", per_day.idxmax())

# 11
bf = meals[meals["meal"] == "Breakfast"]["protein_g"].mean()
add("What is the average protein in grams per breakfast meal?", "number", round(bf, 1), 0.15)

# 12
flagged = meals[meals["status"] == "Needs review"].groupby("athlete_id").size()
add("Which athlete had the most meals flagged for staff review?", "ids", [flagged.idxmax()])

# 13
nov = daily[(daily["day"] >= "2026-11-01") & (daily["day"] <= "2026-11-30") & (daily["sport"] == "Football")]
nov_avg = nov.groupby("athlete_id").agg(kcal=("kcal", "mean"), target=("kcal_target", "first"))
add("How many football players averaged under their calorie target in November 2026?", "number",
    int((nov_avg["kcal"] < nov_avg["target"]).sum()), 0)

# 14
p1116 = meals[meals["day"] == "2026-11-16"]["protein_g"].sum()
add("What was the total protein logged by the whole team on 2026-11-16?", "number", round(p1116, 1), 0.15)

# 15
top = athletes.sort_values("protein_target_g", ascending=False)
add("Which athlete has the highest protein target?", "ids", [top.iloc[0]["athlete_id"]])

# 16
low = meals.sort_values("min_conf").iloc[0]
add("Which athlete logged the meal with the lowest confidence score?", "ids", [low["athlete_id"]])

# 17
swim = week[week["sport"] == "Swimming"]["carbs_g"].mean()
add("What was the average daily carbohydrate intake for swimmers this week?", "number", round(swim, 1), 0.15)

# 18
week_days = week.groupby("athlete_id")["day"].nunique()
add("How many athletes logged at least one meal on every day of this week?", "number",
    int((week_days == 7).sum()), 0)

# 19
a03 = daily[daily["athlete_id"] == "A03"]
a03_pct = 100 * (a03["protein_g"] < a03["protein_target_g"]).mean()
add("On what percent of A03's logged days was A03 under their protein target?", "percent", round(a03_pct, 1), 0.15)

# 20
snacks = meals[meals["meal"] == "Snack"].groupby("athlete_id").size()
add("Which athlete logged the most snacks?", "ids", [snacks.idxmax()])

if __name__ == "__main__":
    with open(HERE / "expected.json", "w") as f:
        json.dump(questions, f, indent=2)
    for q in questions:
        print(f"{q['id']:>2}. {q['question']}\n    -> {q['answer']}")
