import os, asyncio, json, time
from redis.asyncio import Redis
from redis.exceptions import ResponseError

STREAM = "checkout-events"
GROUP = "notification-workers"
CONSUMER = os.getenv("CONSUMER_NAME", "worker-1")

EXPIRE_RESERVATION_LUA = """
local status = redis.call('HGET', KEYS[1], 'status')
if status ~= 'RESERVED' then return 0 end
local qty = tonumber(redis.call('HGET', KEYS[1], 'quantity') or '0')
redis.call('INCRBY', KEYS[2], qty)
redis.call('HSET', KEYS[1], 'status', 'EXPIRED')
return 1
"""

async def expire_reservations(redis):
    # Reservation records are indexed by deadline. The worker restores stock
    # when the TTL deadline is reached, so abandoned carts do not lock stock.
    expired = await redis.zrangebyscore("reservations:expiry", "-inf", int(time.time()), start=0, num=100)
    for reservation_id in expired:
        key = f"reservation:{reservation_id}"
        data = await redis.hgetall(key)
        if data:
            stock_key = f"stock:{data['store_id']}:{data['product_id']}"
            await redis.eval(EXPIRE_RESERVATION_LUA, 2, key, stock_key)
        await redis.zrem("reservations:expiry", reservation_id)

async def main():
    redis = Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"), decode_responses=True)
    while True:
        try:
            await redis.xgroup_create(STREAM, GROUP, id="0", mkstream=True)
            break
        except ResponseError as e:
            if "BUSYGROUP" in str(e): break
            raise
    print("Worker listening for checkout events and reservation expirations...")
    while True:
        await expire_reservations(redis)
        batches = await redis.xreadgroup(GROUP, CONSUMER, {STREAM: ">"}, count=20, block=2000)
        for _, messages in batches:
            for message_id, fields in messages:
                print(f"EVENT {message_id}: {fields}")
                # Production extension: send push notification/email and persist event audit.
                await redis.xack(STREAM, GROUP, message_id)

if __name__ == "__main__":
    asyncio.run(main())
