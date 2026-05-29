## LittleX Benchmarking

> **Note:** this directory has been trimmed to the scripts the *paper* uses
> (`core.py`, `bench_evaluation.py`, `bench_own_tweets_selectivity.py`, `clear_data.py`,
> the Neo4j DB-setup under `Neo4j/`, and `little_x_dataset.json`). The broader exploratory
> suite (other `bench_*.py`, `run_all.py`, chart generators, per-backend result sets) now
> lives in `../archive/benchmarks_exploratory/`. For the reproduction workflow see
> [`../docs/REPRODUCING.md`](../docs/REPRODUCING.md). The descriptions below cover the full
> historical suite.

Benchmarking suite for the LittleX backend, including topology index evaluation for graph query optimization.

Only depends on the `requests` and `matplotlib` libraries.

### Running the Topology Index Evaluation

This is the main experiment that measures cold-start query latency with and without the topology index across varying fan-out and selectivity levels.

**Step 1: Deploy the littleX backend to Kubernetes**

```bash
cd littleX/littleX_FULLSTACK

# Tear down any existing deployment (clears DB)
./teardown.sh

# Deploy fresh
./deploy.sh
```

Wait for the deployment to be live at `http://localhost:8080`.

**Step 2: Run the evaluation benchmark**

```bash
cd littleX-benchmarks

python bench_evaluation.py -u http://localhost:8080 -r 5 --output eval_results_my_run
```

This will:
1. Create 11 test users with varying fan-out (50-500 edges) and selectivity (1-50%)
2. For each configuration, run cold-start queries with INDEX OFF and INDEX ON
3. Output a `results.csv` and 4 charts to the output directory

Options:
- `-u URL` — backend URL (default: `http://localhost:8000`)
- `-r N` — number of timed runs per configuration (default: 5)
- `--output DIR` — output directory name (default: `eval_results`)

**Step 3: Generate comparison charts (optional)**

To compare results across different runs/implementations, use the three-way comparison script at the top of `eval_three_way_comparison/`. Edit the script to point at the result directories you want to compare.

### Other Benchmarking Scripts

Run any of the `.py` files with a `-u URL` argument that represents the base url for the littleX backend. Most also accept a `-n` argument that specifies scale.

- `bench_feed_cold.py` — Cold-start feed loading benchmark
- `bench_single_hop.py` — Single-hop selective query benchmark using `bench_feed` walker
- `bench_selective.py` — Selective query benchmark
- `mass_user.py`, `mass_tweet.py`, `mass_comment.py`, `mass_like.py` — Data generation scripts
- `import_data.py` — Import the full dataset (see below)
- `clear_data.py` — Clear benchmark data
- `compare_results.py` — Compare two result CSVs

To write your own benchmarks, check out `core.py` which exposes a partial LittleX API wrapper.

### Local Development (without Kubernetes)

```
cd littleX/littleX_FULLSTACK
rm -r .jac; uv run jac start main.jac --no-dev --no_client
```

Then run benchmarks against `http://localhost:8000`.

### Importing Dataset

Yung Hao made a great dataset in `little_x_dataset.json` with about 5000 users and many more tweets and likes. The schema is below.

At a glance, the dataset consists of
- 15,000 tweets
- 5,001 users
- 23,162 follows
- 7,543,197 total likes

I've added a script `import_data.py` that can load this into a littleX instance. At this time, it still interacts with the API for user creationbecause I couldn't figure out to create multiple user roots with one function/walker, but it makes all the tweets, likes, and follows via a walker. You can also limit the amount of users imported with `-n`. (which is useful because the API is very slow for adding a large amount of users)

In addition to any users loaded it, the script will create a user `Viewer` that will follow every user. A bearer token for this user will be printed out for easier debugging (you can hit the API with it).

## Dataset Schema

```json
{
    "nodes": {
        "users": [
            {
                "id": "string",
                "name": "string",
                "email": "string",
                "age": "integer",
                "location": "string",
                "is_active": "boolean",
            }
        ],
        "tweets": [
            {
                "id": "string",
                "content": "string",
                "likes": "integer"
            }
        ]
    },
    "edges": {
        "follows": [
            {
                "follower_id": "string",
                "followee_id": "string",
                "since_year": "integer"
            }
        ],
        "posts": [
            {
                "author_id": "string",
                "tweet_id": "string",
                "timestamp": "string"
            }
        ],
        "reposts": [
            {
                "retweeter_id": "string",
                "original_tweet_id": "string",
                "timestamp": "string"
            }
        ]
    }
}
```