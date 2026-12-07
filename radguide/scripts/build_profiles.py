"""Condense the Kaggle Diseases and Symptoms CSV (246,945 rows x 378 cols) into a small
JSON profile file the app ships: per-disease symptom prevalence + global symptom prevalence.

Usage: python scripts/build_profiles.py path/to/Disease_and_symptoms_dataset.csv
(Download: kagglehub.dataset_download("dhivyeshrk/diseases-and-symptoms-dataset"))"""
import json, sys, pathlib
import pandas as pd

src = sys.argv[1] if len(sys.argv) > 1 else "Disease_and_symptoms_dataset.csv"
df = pd.read_csv(src)
syms = [c for c in df.columns if c != "diseases"]
glob = df[syms].mean()
profiles = {}
for dis, g in df.groupby("diseases"):
    prev = g[syms].mean()
    keep = prev[prev >= 0.03].sort_values(ascending=False)
    profiles[dis] = {"n": int(len(g)), "symptoms": {s: round(float(v), 3) for s, v in keep.items()}}
out = {"global": {s: round(float(v), 5) for s, v in glob.items()}, "diseases": profiles}
p = pathlib.Path(__file__).resolve().parents[1] / "data" / "disease_profiles.json"
p.write_text(json.dumps(out, separators=(",", ":")))
print(f"{len(profiles)} diseases, {len(syms)} symptoms -> {p} ({p.stat().st_size/1e6:.2f} MB)")
