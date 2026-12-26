import os, json
from fastapi import FastAPI, HTTPException
from redis.asyncio import Redis

app = FastAPI(title="Catalog & Read Service", version="1.0.0",
              description="CQRS-style product read model with Redis caching.")
redis = None

PRODUCTS = [
    {"id": "P001", "name": "Aashirvaad Atta 5kg", "category": "Staples", "price": 265, "store_id": "S001"},
    {"id": "P002", "name": "Fortune Sunflower Oil 1L", "category": "Staples", "price": 145, "store_id": "S001"},
    {"id": "P003", "name": "Amul Butter 500g", "category": "Dairy", "price": 285, "store_id": "S001"},
    {"id": "P004", "name": "Tata Salt 1kg", "category": "Staples", "price": 28, "store_id": "S001"},
    {"id": "P005", "name": "Maggi Noodles Pack", "category": "Snacks", "price": 60, "store_id": "S001"},
    {"id": "P006", "name": "Coca-Cola 750ml", "category": "Beverages", "price": 40, "store_id": "S001"},
    {"id": "P007", "name": " lays Classic Chips", "category": "Snacks", "price": 20, "store_id": "S001"},
    {"id": "P008", "name": "Good Day Biscuits", "category": "Snacks", "price": 35, "store_id": "S001"},
    {"id": "P009", "name": "Amul Milk 1L", "category": "Dairy", "price": 68, "store_id": "S001"},
    {"id": "P010", "name": "Surf Excel 1kg", "category": "Home Care", "price": 220, "store_id": "S001"}
]

@app.on_event("startup")
async def startup():
    global redis
    redis = Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"), decode_responses=True)
    if not await redis.exists("catalog:products"):
        await redis.set("catalog:products", json.dumps(PRODUCTS))

@app.on_event("shutdown")
async def shutdown():
    if redis: await redis.aclose()

@app.get("/health")
async def health():
    return {"service": "catalog", "status": "ok"}

@app.get("/products")
async def list_products(q: str | None = None, category: str | None = None):
    cache_key = f"catalog:read:{(q or '').lower()}:{(category or '').lower()}"
    cached = await redis.get(cache_key)
    if cached:
        return {"source": "redis-cache", "items": json.loads(cached)}
    products = json.loads(await redis.get("catalog:products") or "[]")
    if q:
        products = [p for p in products if q.lower() in p["name"].lower()]
    if category:
        products = [p for p in products if p["category"].lower() == category.lower()]
    await redis.setex(cache_key, 30, json.dumps(products))
    return {"source": "read-model", "items": products}

@app.get("/products/{product_id}")
async def get_product(product_id: str):
    products = json.loads(await redis.get("catalog:products") or "[]")
    for product in products:
        if product["id"] == product_id:
            return product
    raise HTTPException(404, "Product not found")
