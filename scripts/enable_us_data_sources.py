"""在 MongoDB 中启用美股数据源（yfinance / Alpha Vantage / Finnhub）。

用法:
    python scripts/enable_us_data_sources.py
"""

import sys
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARENT_DIR = os.path.dirname(PROJECT_ROOT)
ORIGINAL_PROJECT = os.path.join(PARENT_DIR, "TradingAgents-CN-main")

for p in [PROJECT_ROOT, PARENT_DIR, ORIGINAL_PROJECT]:
    if p not in sys.path:
        sys.path.insert(0, p)

from datetime import datetime


MONGO_URI = os.environ.get("MONGODB_CONNECTION_STRING", "mongodb://localhost:27017/")
MONGO_DB = os.environ.get("MONGODB_DATABASE_NAME", "tradingagents")

US_SOURCES = [
    {
        "data_source_name": "Yahoo Finance",
        "market_category_id": "us_stocks",
        "enabled": True,
        "priority": 30,
    },
    {
        "data_source_name": "Alpha Vantage",
        "market_category_id": "us_stocks",
        "enabled": True,
        "priority": 20,
    },
    {
        "data_source_name": "Finnhub",
        "market_category_id": "us_stocks",
        "enabled": True,
        "priority": 10,
    },
]


def main():
    try:
        from pymongo import MongoClient
    except ImportError:
        print("[FAIL] pymongo 未安装，请运行: pip install pymongo")
        return False

    print(f"连接 MongoDB: {MONGO_URI}")
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        client.server_info()
    except Exception as e:
        print(f"[FAIL] MongoDB 连接失败: {e}")
        print("\n请检查:")
        print("  1. MongoDB 服务是否已启动")
        print("  2. MONGODB_CONNECTION_STRING 环境变量是否正确")
        print("  3. 默认连接地址: mongodb://localhost:27017/")
        return False

    db = client[MONGO_DB]
    collection = db.datasource_groupings

    print(f"数据库: {MONGO_DB}")
    print(f"集合: datasource_groupings\n")

    existing = list(collection.find({"market_category_id": "us_stocks"}))
    print(f"当前 us_stocks 数据源记录数: {len(existing)}")
    for doc in existing:
        print(f"  - {doc.get('data_source_name')}: enabled={doc.get('enabled')}")

    print()

    updated = 0
    inserted = 0

    for source in US_SOURCES:
        name = source["data_source_name"]
        result = collection.update_one(
            {
                "data_source_name": name,
                "market_category_id": "us_stocks",
            },
            {
                "$set": {
                    "enabled": source["enabled"],
                    "priority": source["priority"],
                    "updated_at": datetime.utcnow(),
                },
                "$setOnInsert": {
                    "created_at": datetime.utcnow(),
                },
            },
            upsert=True,
        )

        if result.upserted_id:
            inserted += 1
            print(f"  [新增] {name} (priority={source['priority']}, enabled=True)")
        elif result.modified_count > 0:
            updated += 1
            print(f"  [更新] {name} -> enabled=True, priority={source['priority']}")
        else:
            print(f"  [跳过] {name} 已是最新状态")

    print(f"\n结果: 新增 {inserted} 条, 更新 {updated} 条")

    final = list(collection.find({"market_category_id": "us_stocks", "enabled": True}))
    print(f"\n验证 - 当前启用的 us_stocks 数据源:")
    for doc in final:
        print(f"  [OK] {doc.get('data_source_name')} (priority={doc.get('priority')})")

    client.close()
    print("\n完成! 重启应用后数据源配置将生效。")
    return True


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
