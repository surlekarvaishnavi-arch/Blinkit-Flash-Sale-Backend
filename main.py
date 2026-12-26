import os, uuid, json
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from redis.asyncio import Redis

app = FastAPI(title="Checkout Service", version="1.0.0",
              description="Checkout Saga orchestrating inventory reservation and confirmation.")
redis = None
INVENTORY_URL = os.getenv("INVENTORY_URL", "http://localhost:8002")

class CheckoutRequest(BaseModel):
    store_id: str = "S001"
    product_id: str
    quantity: int = Field(gt=0, le=100)
    simulate_payment_failure: bool = False

@app.on_event("startup")
async def startup():
    global redis
    redis = Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"), decode_responses=True)

@app.on_event("shutdown")
async def shutdown():
    if redis: await redis.aclose()

@app.get("/health")
async def health():
    return {"service": "checkout", "status": "ok"}

@app.post("/orders")
async def create_order(body: CheckoutRequest):
    order_id = str(uuid.uuid4())
    # Saga step 1: reserve inventory.
    async with httpx.AsyncClient(timeout=5) as client:
        try:
            response = await client.post(f"{INVENTORY_URL}/reservations", json={
                "store_id": body.store_id, "product_id": body.product_id,
                "quantity": body.quantity, "ttl_seconds": 300
            })
        except httpx.RequestError:
            raise HTTPException(503, "Inventory service unavailable")
        if response.status_code != 200:
            raise HTTPException(response.status_code, response.text)
        reservation_id = response.json()["reservation_id"]

        # Saga step 2: simulated payment. On failure, compensate by releasing stock.
        if body.simulate_payment_failure:
            compensation = await client.post(f"{INVENTORY_URL}/reservations/{reservation_id}/release")
            await redis.xadd("checkout-events", {"type": "ORDER_FAILED", "order_id": order_id,
                                                 "reason": "PAYMENT_FAILED"})
            raise HTTPException(402, "Payment failed; inventory reservation compensated")

        # Saga step 3: confirm inventory and publish event for downstream workers.
        confirm = await client.post(f"{INVENTORY_URL}/reservations/{reservation_id}/confirm")
        if confirm.status_code != 200:
            await client.post(f"{INVENTORY_URL}/reservations/{reservation_id}/release")
            raise HTTPException(409, "Could not confirm reservation")
    order = {"order_id": order_id, "reservation_id": reservation_id,
             "store_id": body.store_id, "product_id": body.product_id,
             "quantity": body.quantity, "status": "CONFIRMED"}
    await redis.hset(f"order:{order_id}", mapping=order)
    await redis.xadd("checkout-events", {"type": "ORDER_CONFIRMED", "payload": json.dumps(order)})
    return order

@app.get("/orders/{order_id}")
async def get_order(order_id: str):
    order = await redis.hgetall(f"order:{order_id}")
    if not order: raise HTTPException(404, "Order not found")
    return order
