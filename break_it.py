"""Break the code on purpose, one line at a time, and see whether the tests notice: python break_it.py"""
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SRC = Path(__file__).parent
MUTANTS = {
    "thousands guessed": ("order_check.py", r'if re.fullmatch(r"\d{1,3}([.,]\d{3})+(\s*[a-z]+\.?)?", clean):', "if False:"),
    "zero accepted": ("order_check.py", " or int(match[1]) == 0", ""),
    "unknown unit is pieces": ("order_check.py", "if unit not in PACK_UNITS:", "if False:"),
    "missing pack size is one": ("order_check.py", "if not item.pack_size:", "if False:"),
    "first of two answers wins": ("order_check.py", "if len(answers) > 1:", "if False:"),
    "model quantity trusted": ("order_check.py", 'if answer.get("pieces") != pieces:', "if False:"),
    "low confidence passes": ("order_check.py", 'if answer.get("confidence") != "high":', 'if answer.get("confidence") == "low":'),
    "first order passes": ("order_check.py", 'return review("this customer has never ordered this item")', "past = [pieces]"),
    "large quantity passes": ("order_check.py", "pieces >= usual * factor or ", ""),
    "small quantity passes": ("order_check.py", " or pieces * factor <= usual", ""),
    "limit off by one": ("order_check.py", "pieces >= usual * factor", "pieces > usual * factor"),
    "invented line ignored": ("order_check.py", 'if a.get("line") not in lines', "if False"),
    "empty order is ready": ("order_check.py", 'problems.append("no order lines were read")', "pass"),
    "doubled line number ignored": ("order_check.py", "if len(set(lines)) != len(lines):", "if False:"),
    "any name books anything": ("order_check.py", " and complete and not result.problems", ""),
    "blank name counts": ("order_check.py", '(approved_by or "").strip()', '(approved_by or "")'),
    "customer spelling matters": ("order_check.py", '" ".join(x.split()).casefold()', "x"),
    "missing number booked": ("order_check.py", "if not customer or not reference:", "if False:"),
    "conflict called duplicate": ("order_check.py", "if old[0] == mark", "if True"),
    "result of another order": ("order_check.py", "if [f.line for f in result.findings] != [r.line for r in order.rows]:", "if False:"),
    "quote not searched": ("product_check.py", "if attribute.quote not in sources[attribute.source]:", "if False:"),
    "numbers not compared": ("product_check.py", "if missing := numbers - known_numbers:", "if missing := set():"),
    "words not compared": ("product_check.py", "if missing := words - known_words:", "if missing := set():"),
    "missing source passes": ("product_check.py", 'return "no source given"', "return None"),
}

def run(item):
    name, change = item
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work = Path(tmp) / "repo"
        shutil.copytree(SRC, work, ignore=shutil.ignore_patterns("__pycache__", ".github"))
        if change:
            file, old, new = change
            text = (work / file).read_text(encoding="utf-8")
            assert text.count(old) == 1, f"{name}: {text.count(old)} matches"
            (work / file).write_text(text.replace(old, new), encoding="utf-8")
        done = subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "test_order_line_check.py"],
            cwd=work, capture_output=True, text=True, timeout=60,
        )
        return name, done.returncode, (done.stdout.strip().splitlines() or [done.stderr[-200:]])[-1]


if __name__ == "__main__":
    missed = []
    with ThreadPoolExecutor(8) as pool:
        for name, code, last in pool.map(run, [("ORIGINAL", None), *MUTANTS.items()]):
            fine = (code == 0) == (name == "ORIGINAL")
            missed += [] if fine else [name]
            print(f"{'ok    ' if fine else 'MISSED'} {name}: {last}")
    sys.exit(1 if missed else 0)
