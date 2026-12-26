# Event Schemas

Redis Stream: `checkout-events`

## ORDER_CONFIRMED

```json
{
  "type": "ORDER_CONFIRMED",
  "payload": {
    "order_id": "uuid",
    "reservation_id": "uuid",
    "store_id": "S001",
    "product_id": "P005",
    "quantity": 2,
    "status": "CONFIRMED"
  }
}
```

## ORDER_FAILED

```json
{
  "type": "ORDER_FAILED",
  "order_id": "uuid",
  "reason": "PAYMENT_FAILED"
}
```

Consumers should be idempotent and acknowledge a message only after successful
processing. Production consumers should implement retries, pending-entry recovery,
dead-letter routing, and event schema versioning.
