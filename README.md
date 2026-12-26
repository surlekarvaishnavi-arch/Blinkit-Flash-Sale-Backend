# Blinkit Flash Sale — Zero-Oversell Inventory

A backend engineering prototype for a high-demand festival flash sale. It demonstrates
service separation, a CQRS-style catalog read path, Redis caching, atomic inventory
reservations with TTL, a checkout Saga with compensation, and asynchronous event
processing through Redis Streams.

## Services

| Service | Port | Responsibility |
|---|---:|---|
| Catalog & Read | 8001 | Product read model, search, category filter, 30-second Redis cache |
| Inventory | 8002 | Per-store/product stock, atomic reserve, TTL, confirm and release |
| Checkout | 8003 | Order orchestration, Saga compensation on simulated payment failure |
| Worker | background | Consumes checkout events from Redis Streams |

Redis is used for the cache, atomic inventory operations, reservation TTL, order state,
and the message broker (Redis Streams). The inventory reservation uses a Lua script so
the stock check and decrement happen as one atomic operation.

## Run locally

Requirements: Docker Desktop + Docker Compose.

```bash
docker compose up --build
```

Wait for services to start, then open:
- Catalog Swagger: http://localhost:8001/docs
- Inventory Swagger: http://localhost:8002/docs
- Checkout Swagger: http://localhost:8003/docs

Health checks:
```bash
curl http://localhost:8001/health
curl http://localhost:8002/health
curl http://localhost:8003/health
```

## Demo flow

1. Browse products: `GET http://localhost:8001/products`
2. Check stock: `GET http://localhost:8002/stock/S001/P005`
3. Place order: `POST http://localhost:8003/orders`

Example JSON:
```json
{"store_id":"S001","product_id":"P005","quantity":2}
```

To test Saga compensation, submit:
```json
{"store_id":"S001","product_id":"P005","quantity":2,"simulate_payment_failure":true}
```
The checkout service reserves stock, simulates a payment failure, then calls the
inventory release endpoint to compensate the reservation.

## Load / contention test

Install `requests` and run:
```bash
python load_test.py --requests 500 --workers 100
```
This measures the local test environment only. It does **not** establish that the system
has achieved 3,000 requests/second. Production capacity must be verified with a
controlled benchmark, realistic infrastructure, monitoring, and tuning.

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) and [EVENT_SCHEMAS.md](EVENT_SCHEMAS.md).

## Important scope notes

- This is a working educational prototype, not Blinkit's production system.
- Sample products and stock are seeded for demonstration.
- Payment is simulated; no real payment provider is connected.
- Redis persistence is enabled in Docker Compose. A production deployment should use
  managed Redis with authentication, TLS, backups, metrics, and high availability.
- For production use, add authentication/authorization, idempotency keys, durable order
  storage, dead-letter handling, observability, rate limiting, and multi-region testing.
