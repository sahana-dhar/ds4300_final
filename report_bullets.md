# Report Bullets - DS4300 Qdrant Database Evaluation
# notes for writing the actual report. 

## Title
Qdrant Vector Database Evaluation for Scientific Data Analysis

## Abstract
- evaluated Qdrant,  open source vector database written in Rust
- tested it on 20 years of USGS earthquake data (~100K events, M4.0+ (todo-can change this threshold))
- demo'd similarity search, filtered search, clustering, anomaly detection 
- found it easy to set up (pip install, no server needed), fast for nearest-neighbor queries, well suited for multi-dimensional numeric data
- limitations: no SQL, no time-series features, smaller ecosystem than established databases, some analytics have to happen outside the database

## Intro

### what is a vector database
- stores data as high dimensional vectors (lists of numbers)
- instead of exact-match queries (WHERE magnitude > 7), you ask "find records similar to this one"
- similarity computed using distance metrics: cosine, euclidean, dot product
- used in AI/ML for semantic search, recommendation systems, image retrieval, RAG
- growing fast because of llms, but the nearest neighbor search has been around for decades

### what is Qdrant specifically
- open-source vector database, core written in Rust for performance
- first released 2021, actively developed on GitHub 
- ranked #64 on DB-Engines as of April 2026
 vector databases are the fastest growing category overall
- Apache 2.0 license (fully open source, commercial use allowed, no feature gating)
- can run three ways: in-memory (throwaway), local persistent storage (what we used), or client-server mode (production)
- We used Python client: `pip install qdrant-client`

### why earthquakes
- earthquake data is naturally multi-dimensional: magnitude, depth, location, significance, tsunami flag, gap, dmin, rms, nst
- 10 numeric features per event = 10-dimensional vector, reasonable for testing without needing deep learning embeddings
- USGS API is free, well-documented, returns clean GeoJSON
- wanted to test whether Qdrant is useful for scientific/numeric data analysis, not just AI chatbot use cases 
- (it works well for similarity search and anomaly detection, less well for time-series or aggregate analytics)

## Key Principles

### how vector search works
- each record gets converted to a fixed-length vector of numbers
- in our case: [magnitude, depth, lat, lon, significance, tsunami, gap, dmin, rms, nst] = 10 dimensions
- vectors are normalized (StandardScaler) so no single feature dominates
- vectors are indexed and built into multi-layer graph where each node connects to approximate nearest neighbors
- top layer is sparse (long-range connections), bottom layer is dense (local connections)
- search starts at the top, greedily walks toward the query vector, then descends to finer layers
- result: O(log n) search time instead of O(n) brute force, works on millions of vectors

### the Qdrant data model
- collection: like a table. defined by a name, vector config (size + distance metric), and optional payload schema
- point: like a row. has an integer or UUID id, a vector (list of floats), and a payload
- payload: structured metadata stored alongside the vector. can be any JSON, no schema enforcement
- you can have different fields on different points in the same collection

### distance metrics Qdrant supports
- cosine similarity: measures angle between vectors, ignores magnitude. good when features are normalized (what we used)
- euclidean distance: straight-line distance in vector space, sensitive to scale
- dot product: like cosine but not normalized, faster in some cases
- we picked cosine because our features are StandardScaler-normalized and cosine handles that well

### filtering during search (not after)
- Qdrant supports combining vector similarity with metadata filters in a single query
- ex: "find earthquakes similar to Japan 2011 WHERE tsunami=1 AND depth < 100"
- filters are applied during the  traversal, not as a post-filter
- this matters because post filtering can miss results and is the key differentiator vs just using sklearn NearestNeighbors, which has no concept of metadata filtering

## Use Cases

### where Qdrant fits well
- semantic search: find documents by meaning(closeness), not keywords(filters). 
- recommendation engines: "customers who bought X also bought..." based on feature similarity
- image similarity: reverse image search, visual deduplication, content moderation
- anomaly detection: records far from their nearest neighbors are unusual by definition
- scientific data analysis: multi-dimensional similarity queries on numeric features (what we did)

### where Qdrant does NOT fit
- time-series analysis: no time_bucket, no time partitioning, no lag functions
- relational data: no joins, no foreign keys, no SQL
- simple key-value lookups: overkill, just use Redis or a hash map
- aggregate analytics: no GROUP BY, no SUM/AVG/COUNT inside the database

## Tutorial: Earthquake Similarity Search with Qdrant

### the dataset
- source: USGS Earthquake Catalog API (https://earthquake.usgs.gov/fdsnws/event/1/)
- format: GeoJSON (nested JSON with geometry + properties per earthquake)
- scope: 2005-2025, magnitude 4.0+, approximately 100K events total
- fetched year by year to stay under the 20K results per API call limit
- raw files cached locally in data/raw/ so we don't re-download

### the 10 features we vectorized
- magnitude: Richter scale value (most events are 4.0-5.5, a few above 8.0)
- depth: kilometers below the surface (0-700+, deeper quakes feel different)
- latitude, longitude: geographic location
- significance: USGS-computed importance score (0-1000+, based on magnitude, felt reports, damage)
- tsunami: binary flag, did this earthquake have a tsunami advisory
- gap: azimuthal gap in degrees (coverage of monitoring stations, lower = better data quality)
- dmin: distance to nearest station in degrees (lower = faster detection)
- rms: root mean square of travel time residuals (measurement quality)
- nst: number of stations that reported the event

### setup (this is the whole thing)
- `pip install qdrant-client` installs Qdrant. no Docker, no cloud account, no API key
- `QdrantClient(path="data/qdrant_db")` opens a persistent local database
- or `QdrantClient(":memory:")` for throwaway experiments
- create a collection: `client.create_collection(collection_name="earthquakes", vectors_config=VectorParams(size=10, distance=Distance.COSINE))`
- upsert points: `client.upsert(collection_name="earthquakes", points=[PointStruct(id=0, vector=[...], payload={...})])`
- that is  all the setup. from pip install to running queries takes about 5 minutes

## Tutorial: Demonstrating Qdrant's Core Features

each demo is a specific Qdrant feature.

###  similarity search (Qdrant feature: query_points)
-  core feature of a vector database
- queried with Japan 2011 (M9.1), Haiti 2010 (M7.0), Nepal 2015 (M7.8)
- `client.query_points(collection_name="earthquakes", query=vector, limit=10)`
- results: nearest neighbors are earthquakes with genuinely similar geological profiles
- Japan's neighbors are Pacific Rim subduction quakes, Haiti's are Caribbean shallow quakes
- no WHERE clause, no SQL. you give it a vector, it returns the most similar ones
- Qdrant handles the HNSW index traversal and distance computation internally

### filtered search (Qdrant feature: query_filter)
- combines vector similarity WITH metadata conditions in one query
- "find earthquakes similar to Japan 2011 WHERE tsunami=1"
- `query_filter=Filter(must=[FieldCondition(key="tsunami", match=MatchValue(value=1))])`
- also tested geographic filter: longitude > 100 for western Pacific only
- this is the key differentiator vs sklearn: metadata-aware similarity search
- filters are applied DURING HNSW traversal, not after

### demo 3: scroll and data export (Qdrant feature: scroll)
- `client.scroll(collection_name="earthquakes", limit=100)` iterates all points
- no query vector needed, this is a full collection scan
- paginated with offset for large collections
- we used this to extract all vectors for external clustering and anomaly detection
- this is also how you'd back up or migrate data out of Qdrant

### demo 4: anomaly detection (Qdrant feature: distance scores)
- Qdrant returns a similarity score with every search result
- earthquakes whose nearest neighbor has a LOW score (far away in vector space) are anomalies
- we sampled 2,000 quakes, queried each one's nearest neighbor, flagged high-distance outliers
- top anomalies: unusual depth/magnitude combos, remote locations with sparse monitoring

### demo 5: collection management (Qdrant feature: get_collection)
- `client.get_collection("earthquakes")` returns metadata: point count, vector config, index status
- useful for monitoring, debugging, and confirming your data loaded correctly
- shows distance metric, vector dimension, storage size

### note on clustering (done OUTSIDE Qdrant)
- extracted all vectors via scroll, ran sklearn KMeans (k=5)
- clusters correspond to real tectonic regions (we didn't tell it about geography, it discovered it from feature similarity)
- this is a limitation worth noting: Qdrant does retrieval, not analytics. clustering has to happen externally
- visualized with PCA (10-dim to 2-dim) to show clusters are separable

## Would This Be Useful for a Company?

### yes, for the right use cases
- any company building search, recommendation, or anomaly detection features
- e-commerce: "find products similar to this one" based on feature vectors

### but not as a primary database
- you still need a relational database for transactions, user accounts, billing
- Qdrant is a specialized tool that sits alongside your main database
- think of it like adding search to an app: Elasticsearch doesn't replace your Postgres, and neither does Qdrant

### cost considerations
-
## Is It Easy to Use?

### setup experience
- easy. `pip install qdrant-client` and you are running queries in 5 minutes
- no Docker, no cloud account, no API key, no config files
- the Python client is well-designed, feels like working with a dict-based API
- error messages are clear and actionable

### documentation quality
- official docs are good for the API reference
- however, most tutorials assume you are building an AI/LLM application
- less guidance for scientific/numeric use cases like ours
