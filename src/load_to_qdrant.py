# load earthquake data into qdrant
# turns each earthquake into a 10-dim feature vector and stores it with metadata
import json
import os
import glob
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
import pickle
from qdrant_client import QdrantClient
from qdrant_client.models import VectorParams, Distance, PointStruct

# features we use as vector dimensions
feature_cols = ["magnitude", "depth", "latitude", "longitude", "significance", "tsunami", "gap", "dmin", "rms", "nst"]

def parse_feature(props, geom):
    # pull the features we care about from a geojson feature
    coords = geom.get("coordinates", [0, 0, 0])
    lon = coords[0] if len(coords) > 0 else 0
    lat = coords[1] if len(coords) > 1 else 0
    depth = coords[2] if len(coords) > 2 else 0
    return {
        "magnitude": props.get("mag") or 0,
        "depth": depth or 0,
        "latitude": lat,
        "longitude": lon,
        "significance": props.get("sig") or 0,
        "tsunami": 1 if props.get("tsunami") else 0,
        # default to 180 if missing (worst case)
        "gap": props.get("gap") or 180,   
        "dmin": props.get("dmin") or 0,
        "rms": props.get("rms") or 0,
        "nst": props.get("nst") or 0,
        # payload fields (not in vector)
        "place": props.get("place") or "unknown",
        "time": props.get("time") or 0,
        "magtype": props.get("magType") or "unknown",
        "net": props.get("net") or "unknown",
        "id": props.get("ids") or "",
        "url": props.get("url") or "",
        "detail": props.get("detail") or "",}


# read all the raw geojson files 
raw_dir = os.path.join(os.path.dirname(__file__), "..", "data", "raw")
files = sorted(glob.glob(os.path.join(raw_dir, "earthquakes_*.json")))
all_records = []
all_ids = []

for fpath in files:
    year = os.path.basename(fpath).replace("earthquakes_", "").replace(".json", "")
    with open(fpath) as f:
        data = json.load(f)

    # each geojson file has a features array where each feature is one earthquake
    features = data.get("features", [])
    year_records = []
    for feat in features:
        props = feat.get("properties", {})
        geom = feat.get("geometry", {})
        # skip earthquake missing location or magnitude
        if not geom or props.get("mag") is None:
            continue
        rec = parse_feature(props, geom)
        year_records.append(rec)
        all_ids.append(feat.get("id", ""))
    all_records.extend(year_records)

print(f"\ntotal records: {len(all_records):,}")

# turn the raw features into normalized vectors, using StandardScaler
print("\nnormalizing feature vectors...")
df = pd.DataFrame(all_records)
feature_matrix = df[feature_cols].fillna(0).values.astype(float)
scaler = StandardScaler()
vectors = scaler.fit_transform(feature_matrix)
print(f"vector shape: {vectors.shape}")

'''# save scaler so analysis.py can use it for queries
scaler_path = os.path.join(os.path.dirname(__file__), "..", "data", "scaler.pkl")
with open(scaler_path, "wb") as f:
    pickle.dump(scaler, f)
print(f"scaler saved to {scaler_path}")'''

# create a qdrant collection
# just define vector size and distance metric
db_path = os.path.join(os.path.dirname(__file__), "..", "data", "qdrant_db")
os.makedirs(db_path, exist_ok=True)
client = QdrantClient(path=db_path)

# start fresh if collection already exists, safety check
existing = [c.name for c in client.get_collections().collections]
if "earthquakes" in existing:
    client.delete_collection("earthquakes")
client.create_collection(
    collection_name="earthquakes",
    vectors_config=VectorParams(size=vectors.shape[1], distance=Distance.COSINE),)
print(f"created collection with vector size={vectors.shape[1]}, distance=COSINE")

# upload all earthquakes into qdrant in batches
# each point has three things, an id, a vector (the 10 normalized features), and a payload (the raw metadata like place name, magnitude, coordinates)
total = len(all_records)
for i in range(0, total, 1000):
    batch_records = all_records[i:i + 1000]
    batch_vectors = vectors[i:i + 1000]
    batch_ids = all_ids[i:i + 1000]

    points = []
    for j, (rec, vec, eid) in enumerate(zip(batch_records, batch_vectors, batch_ids)):
        # payload = the metadata stored alongside the vector
        payload = {
            "place": rec["place"],
            "time": rec["time"],
            "magnitude": rec["magnitude"],
            "depth": rec["depth"],
            "latitude": rec["latitude"],
            "longitude": rec["longitude"],
            "tsunami": rec["tsunami"],
            "significance": rec["significance"],
            "gap": rec["gap"],
            "dmin": rec["dmin"],
            "rms": rec["rms"],
            "nst": rec["nst"],
            "magtype": rec["magtype"],
            "net": rec["net"],
            "usgs_id": eid,}
        points.append(PointStruct(id=i + j, vector=vec.tolist(), payload=payload))

    # upser = insert or update. qdrant handles deduplication by id
    client.upsert(collection_name="earthquakes", points=points)
info = client.get_collection("earthquakes")
'''print(f"  points count: {info.points_count:,}")
print(f"  vector size:  {info.config.params.vectors.size}")
print(f"  distance:     {info.config.params.vectors.distance}")
print(f"  db path:      {os.path.abspath(db_path)}")'''

# close the connection so the notebook can open it
client.close()
