import re
from collections import Counter
from pathlib import Path

root = Path(__file__).resolve().parents[1]
c = Counter()
pat = re.compile(r"""\|date:(["'])([^"']+)\1""")
for p in root.rglob("*.html"):
    if any(x in p.parts for x in (".venv", "node_modules", "artifacts")):
        continue
    text = p.read_text(encoding="utf-8", errors="ignore")
    for m in pat.finditer(text):
        c[m.group(2)] += 1
for k, v in c.most_common(60):
    print(f"{v:4d}  {k}")
