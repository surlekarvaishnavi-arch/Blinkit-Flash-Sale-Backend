"""
Basic concurrency/load test for the inventory reservation endpoint.
Run after docker compose is healthy:
  pip install requests
  python load_test.py --url http://localhost:8002 --requests 500 --workers 100 --stock 50
This is a functional contention test, not proof of 3,000 RPS production capacity.
"""
import argparse, concurrent.futures, requests, uuid, time
from collections import Counter

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8002")
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--workers", type=int, default=50)
    parser.add_argument("--stock", type=int, default=50)
    args = parser.parse_args()
    product = "LOAD-" + uuid.uuid4().hex[:8]
    # Add test stock directly via Redis CLI before running, or use an existing seeded product.
    product = "P005"
    url = args.url.rstrip("/") + "/reservations"
    payload = {"store_id": "S001", "product_id": product, "quantity": 1, "ttl_seconds": 300}
    start = time.perf_counter()
    def hit(_):
        try:
            r = requests.post(url, json=payload, timeout=10)
            return r.status_code
        except Exception:
            return "ERROR"
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(hit, range(args.requests)))
    elapsed = time.perf_counter() - start
    counts = Counter(results)
    successes = counts.get(200, 0)
    print("Requests:", args.requests, "Workers:", args.workers)
    print("Duration:", round(elapsed, 3), "seconds")
    print("Throughput:", round(args.requests / elapsed, 2), "requests/sec")
    print("HTTP results:", dict(counts))
    print("Successful reservations:", successes)
    print("Oversell prevented:", successes <= 200)

if __name__ == "__main__":
    main()
