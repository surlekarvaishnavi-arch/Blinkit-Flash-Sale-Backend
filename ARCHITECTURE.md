# Architecture — Blinkit Flash Sale Backend

## Goal

Prevent overselling when a festival promotion creates a sudden traffic spike. The target
scenario in the problem statement is 50,000 units across 20 hot products and approximately
3,000 requests/second. Those are design targets, not benchmark results claimed by this
prototype.

## High-level architecture

```mermaid
flowchart LR
  Client[Mobile / Web Client] --> Catalog[Catalog & Read Service]
  Client --> Checkout[Checkout Service]
  Catalog --> Cache[(Redis Cache)]
  Checkout --> Inventory[Inventory Service]
  Inventory --> Stock[(Redis Stock + TTL Reservations)]
  Checkout --> Stream[(Redis Streams Broker)]
  Stream --> Worker[Notification / Event Worker]
```

## Services

### 1. Catalog & Read Service (CQRS read path)
- Exposes product listing, search, category filtering, and product lookup.
- Serves a read model independently from checkout writes.
- Caches query results in Redis for 30 seconds.
- A production implementation can refresh the read model from inventory/catalog events.

### 2. Inventory Service (source of truth)
- Tracks available quantity by `(store_id, product_id)`.
- Uses a Redis Lua script to check available stock and decrement it atomically.
- Creates a reservation record with a deadline (default 300 seconds) and expiry index.
- The worker restores stock for abandoned reservations when their deadline passes.
- Supports confirmation and release.
- Atomic check-and-decrement prevents two concurrent requests from reserving the same final unit.

### 3. Checkout Service (Saga orchestrator)
- Coordinates the order workflow.
- Step 1: request inventory reservation.
- Step 2: simulate payment outcome.
- Step 3: confirm reservation and persist a simple order record.
- Compensation: if payment fails, release the reservation.
- Publishes order events to Redis Streams.

### 4. Worker
- Reads events from a Redis Streams consumer group.
- Acknowledges processed messages.
- Represents downstream notification, analytics, and fulfillment consumers.

## Event broker

Stream: `checkout-events`

Events:
- `ORDER_CONFIRMED` — includes order ID, reservation ID, store, product, and quantity.
- `ORDER_FAILED` — includes order ID and failure reason.

## Consistency and oversell protection

The critical inventory operation is executed in a single Redis Lua script:
1. Read available stock.
2. Compare it with requested quantity.
3. Reject if stock is insufficient.
4. Decrement stock.
5. Create a reservation hash and expiry.

Redis executes the script atomically, so concurrent requests cannot interleave between the stock check and decrement.

## Failure handling

- Inventory unavailable: checkout returns service-unavailable.
- Insufficient stock: inventory returns HTTP 409.
- Simulated payment failure: checkout releases the reservation (Saga compensation).
- Reservation expires: the worker detects the expiry deadline and atomically restores the reserved quantity; reservation metadata has a longer cleanup TTL.
- Worker failure: unacknowledged stream messages remain available for consumer-group recovery; production code should add pending-entry claiming and a dead-letter policy.

## Scaling strategy

- Run multiple stateless Catalog, Inventory, and Checkout replicas behind a load balancer.
- Use Redis Cluster or a managed highly available Redis deployment.
- Partition inventory keys by store/product and keep atomic operations within one Redis key slot when using Redis Cluster (use hash tags in production).
- Add connection pooling, request timeouts, retries with jitter, idempotency keys, and rate limits.
- Benchmark with realistic hot-key contention and monitor p95/p99 latency, errors, CPU, memory, and Redis command latency.

## Security and production hardening backlog

- Authentication and role-based authorization.
- TLS and secret management.
- Durable relational order/payment records.
- Payment provider integration and webhook verification.
- Idempotency for order creation and reservation confirmation.
- Metrics, distributed tracing, structured logs, alerts, backups, and disaster recovery.
