import json

# Load the full downloaded dataset
with open('T1_T2_400_FULL.json', 'r', encoding='utf-8') as f:
    full_data = json.load(f)

# Slice the first 5 rows
subset_data = full_data[200:205]

# Save to a new test file
with open('stale_subset_5_T2.json', 'w', encoding='utf-8') as f:
    json.dump(subset_data, f, indent=2, ensure_ascii=False)