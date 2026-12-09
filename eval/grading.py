# Checks a model's text answer against the pandas answer in expected.json.
import re
from datetime import datetime

ID_RE = re.compile(r"\bA\d{2}\b")
# numbers not glued to a letter, so "A07" does not count as the number 7
NUM_RE = re.compile(r"(?<![A-Za-z\d.])-?\d+(?:\.\d+)?")


def numbers_in(text):
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)  # 3,822 -> 3822
    return [float(x) for x in NUM_RE.findall(text)]


def grade(q, answer):
    if not answer:
        return False
    kind, expected = q["type"], q["answer"]

    if kind == "number":
        tol = q["tol"] if q["tol"] else 0
        return any(abs(x - expected) <= tol + 1e-9 for x in numbers_in(answer))

    if kind == "percent":
        # accept 13.3 (percent) or 0.133 (fraction)
        tol = q["tol"]
        return any(abs(x - expected) <= tol or abs(x * 100 - expected) <= tol for x in numbers_in(answer))

    if kind == "ids":
        found = ID_RE.findall(answer)
        if len(expected) == 1:
            # one right answer: the first athlete the model names must be it
            return bool(found) and found[0] == expected[0]
        return set(found) == set(expected)

    if kind == "date":
        d = datetime.strptime(expected, "%Y-%m-%d")
        forms = [expected, d.strftime("%B %-d"), d.strftime("%b %-d"), d.strftime("%m/%d/%Y"), d.strftime("%-m/%-d")]
        return any(f.lower() in answer.lower() for f in forms)

    if kind == "text":
        return expected.lower() in answer.lower()

    return False
