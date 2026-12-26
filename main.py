import os, json, uuid, time
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from redis.asyncio import Redis

app = FastAPI(title="Inventory Service", version="1.0.0",
              description="Atomic stock reservation with expiry (TTL).")
redis = None

INITIAL_STOCK = {
    ("S001", "P001"): 100, ("S001", "P002"): 100, ("S001", "P003"): 80,
    ("S001", "P004"): 120, ("S001", "P005"): 200, ("S001", "P006"): 100,
    ("S001", "P007"): 150, ("S001", "P008"): 100, ("S001", "P009"): 90,
    ("S001", "P010"): 75
}

# Redis Lua script makes check-and-decrement atomic: concurrent requests cannot oversell.
RESERVE_LUA = """
local stock = tonumber(redis.call('GET', KEYS[1]) or '0')
local qty = tonumber(ARGV[1])
if stock < qty then return -1 end
redis.call('DECRBY', KEYS[1], qty)
redis.call('HSET', KEYS[2], 'store_id', ARGV[2], 'product_id', ARGV[3],
           'quantity', qty, 'status', 'RESERVED', 'created_at', ARGV[4])
redis.call('EXPIRE', KEYS[2], tonumber(ARGV[5]) + 86400)
redis.call('ZADD', 'reservations:expiry', tonumber(ARGV[4]) + tonumber(ARGV[5]), ARGV[6])
return stock - qty
"""
RELEASE_LUA = """
local status = redis.call('HGET', KEYS[1], 'status')
if status ~= 'RESERVED' then return 0 end
local qty = tonumber(redis.call('HGET', KEYS[1], 'quantity') or '0')
redis.call('INCRBY', KEYS[2], qty)
redis.call('HSET', KEYS[1], 'status', 'RELEASED')
return 1
"""

class ReserveRequest(BaseModel):
    store_id: str = "S001"
    product_id: str
    quantity: int = Field(gt=0, le=100)
    ttl_seconds: int = Field(default=300, ge=30, le=1800)

@app.on_event("startup")
async def startup():
    global redis
    redis = Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"), decode_responses=True)
    for (store, product), qty in INITIAL_STOCK.items():
        key = f"stock:{store}:{product}"
        if not await redis.exists(key):
            await redis.set(key, qty)

@app.on_event("shutdown")
async def shutdown():
    if redis: await redis.aclose()

@app.get("/health")
async def health():
    return {"service": "inventory", "status": "ok"}

@app.get("/stock/{store_id}/{product_id}")
async def get_stock(store_id: str, product_id: str):
    value = await redis.get(f"stock:{store_id}:{product_id}")
    if value is None: raise HTTPException(404, "Stock item not found")
    return {"store_id": store_id, "product_id": product_id, "available": int(value)}

@app.post("/reservations")
async def reserve(body: ReserveRequest):
    reservation_id = str(uuid.uuid4())
    stock_key = f"stock:{body.store_id}:{body.product_id}"
    reservation_key = f"reservation:{reservation_id}"
    remaining = await redis.eval(
        RESERVE_LUA, 2, stock_key, reservation_key, body.quantity,
        body.store_id, body.product_id, str(int(time.time())), body.ttl_seconds, reservation_id
    )
    if int(remaining) == -1:
        raise HTTPException(409, "Insufficient stock; item was not reserved")
    if int(remaining) == 0 and not await redis.exists(stock_key):
        raise HTTPException(404, "Stock item not found")
    return {"reservation_id": reservation_id, "status": "RESERVED",
            "remaining_stock": int(remaining), "expires_in_seconds": body.ttl_seconds}

@app.post("/reservations/{reservation_id}/confirm")
async def confirm(reservation_id: str):
    key = f"reservation:{reservation_id}"
    if not await redis.exists(key): raise HTTPException(404, "Reservation expired or not found")
    status = await redis.hget(key, "status")
    if status != "RESERVED": raise HTTPException(409, f"Reservation is {status}")
    await redis.hset(key, "status", "CONFIRMED")
    return {"reservation_id": reservation_id, "status": "CONFIRMED"}

@app.post("/reservations/{reservation_id}/release")
async def release(reservation_id: str):
    key = f"reservation:{reservation_id}"
    data = await redis.hgetall(key)
    if not data: raise HTTPException(404, "Reservation expired or not found")
    stock_key = f"stock:{data['store_id']}:{data['product_id']}"
    released = await redis.eval(RELEASE_LUA, 2, key, stock_key)
    return {"reservation_id": reservation_id,
            "status": "RELEASED" if int(released) else data.get("status", "UNKNOWN")}
