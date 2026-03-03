# scripts/extract_tirabeauty_ingredients.py

import os
import json
import re
import csv
from pathlib import Path
from collections import defaultdict

# ── CONFIG ──────────────────────────────────────────────────────────────────
TIRA_DIR   = r"C:\Users\Douglas\bestproducts\data\raw\tirabeauty"
OUTPUT_DIR = r"C:\Users\Douglas\bestproducts\data\processed"
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ── HELPERS ──────────────────────────────────────────────────────────────────
def split_ingredient_string(raw: str) -> list[str]:
    """
    Handle both separators found in TiraBeauty data:
      - Middle dot  ·  (U+00B7)  →  "Water· Sodium Lauroyl..."
      - Comma       ,            →  "Aqua, Sodium Laureth..."
    """
    # Try middle-dot first
    if '·' in raw:
        parts = raw.split('·')
    else:
        parts = raw.split(',')
    
    cleaned = []
    for p in parts:
        p = p.strip().strip('.,;')
        # Remove stray asterisks, brackets, numbers at end like "(1)"
        p = re.sub(r'\s*\(?\d+\)?$', '', p).strip()
        p = re.sub(r'[*†‡#]', '', p).strip()
        if p and len(p) > 1:
            cleaned.append(p)
    return cleaned


def normalize_name(name: str) -> str:
    """Lowercase + collapse whitespace for dedup key (does NOT change display name)"""
    return re.sub(r'\s+', ' ', name.lower().strip())


# ── MAIN EXTRACTION ───────────────────────────────────────────────────────────
tira_path = Path(TIRA_DIR)

# ingredient_key  →  {display_name, is_super, found_in_products, product_count}
ingredient_map: dict[str, dict] = {}

product_dirs   = [d for d in tira_path.iterdir() if d.is_dir()]
total          = len(product_dirs)
processed      = 0
skipped        = 0
format_a_count = 0   # proper list
format_b_count = 0   # single dot-separated string

print(f"📁 Found {total} product folders in TiraBeauty\n")

for product_dir in product_dirs:
    info_file = product_dir / "product_info.json"
    if not info_file.exists():
        skipped += 1
        continue

    with open(info_file, encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            skipped += 1
            continue

    processed  += 1
    product_title = data.get("title", product_dir.name)

    # ── Extract super_ingredients ────────────────────────────────────────────
    super_ings_raw = data.get("super_ingredients", [])
    super_keys = set()
    for s in super_ings_raw:
        s = s.strip()
        if s:
            super_keys.add(normalize_name(s))

    # ── Extract all_ingredients ──────────────────────────────────────────────
    all_ings_raw = data.get("all_ingredients", [])
    parsed_ingredients: list[str] = []

    for item in all_ings_raw:
        item = item.strip()
        if not item:
            continue

        # Detect format
        # Format A: item itself is a single clean ingredient (no · inside)
        # Format B: item contains multiple ingredients joined by ·
        if '·' in item or (len(item) > 60 and ',' in item and item.count(',') > 3):
            # Format B — split it
            format_b_count += 1
            parsed_ingredients.extend(split_ingredient_string(item))
        else:
            # Format A — item is already one ingredient
            format_a_count += 1
            cleaned = item.strip().strip('.,;')
            if cleaned:
                parsed_ingredients.append(cleaned)

    # ── Add to master map ────────────────────────────────────────────────────
    for ing in parsed_ingredients:
        key = normalize_name(ing)
        if not key:
            continue

        if key not in ingredient_map:
            ingredient_map[key] = {
                "ingredient_name":     ing,          # display name (first seen)
                "ingredient_key":      key,          # normalized key
                "is_super_ingredient": False,
                "product_count":       0,
                "found_in_products":   [],
            }

        ingredient_map[key]["product_count"]     += 1
        ingredient_map[key]["found_in_products"].append(product_title)

        if key in super_keys:
            ingredient_map[key]["is_super_ingredient"] = True

# ── Sort by frequency (most common first) ─────────────────────────────────
sorted_ingredients = sorted(
    ingredient_map.values(),
    key=lambda x: x["product_count"],
    reverse=True
)

# ── Save outputs ──────────────────────────────────────────────────────────

# 1. Full CSV with metadata
csv_path = os.path.join(OUTPUT_DIR, "tirabeauty_ingredients_full.csv")
with open(csv_path, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=[
        "ingredient_name", "ingredient_key", "is_super_ingredient",
        "product_count", "found_in_products"
    ])
    writer.writeheader()
    for row in sorted_ingredients:
        writer.writerow({
            **row,
            "found_in_products": " | ".join(row["found_in_products"][:5])  # first 5 products only
        })

# 2. Clean flat list (just ingredient names, one per line) — for research/lookup
flat_path = os.path.join(OUTPUT_DIR, "tirabeauty_ingredients_list.txt")
with open(flat_path, "w", encoding="utf-8") as f:
    for row in sorted_ingredients:
        f.write(row["ingredient_name"] + "\n")

# 3. JSON with full data
json_path = os.path.join(OUTPUT_DIR, "tirabeauty_ingredients_full.json")
with open(json_path, "w", encoding="utf-8") as f:
    # Remove found_in_products list from JSON to keep it clean
    slim = [{k: v for k, v in row.items() if k != "found_in_products"}
            for row in sorted_ingredients]
    json.dump(slim, f, indent=2, ensure_ascii=False)

# ── Report ────────────────────────────────────────────────────────────────
print(f"✅ Products processed    : {processed}")
print(f"⚠️  Products skipped      : {skipped}")
print(f"📋 Format A (list items) : {format_a_count} items")
print(f"📋 Format B (dot-string) : {format_b_count} items")
print(f"")
print(f"🧪 Total unique ingredients : {len(sorted_ingredients)}")
print(f"⭐ Super ingredients found  : {sum(1 for r in sorted_ingredients if r['is_super_ingredient'])}")
print(f"")
print(f"📁 Full CSV   → {csv_path}")
print(f"📁 Flat list  → {flat_path}")
print(f"📁 JSON file  → {json_path}")
print(f"")
print(f"🔝 Top 15 most common ingredients:")
for i, row in enumerate(sorted_ingredients[:15], 1):
    super_tag = " ⭐" if row["is_super_ingredient"] else ""
    print(f"   {i:>2}. {row['ingredient_name']:<45} (in {row['product_count']} products){super_tag}")
