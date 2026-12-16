import certifi
import os
from dotenv import load_dotenv
from pymongo import MongoClient
from gridfs import GridFS


# 讀取環境變數
load_dotenv()

# MongoDB 連線設定
MONGO_URI = os.getenv("MONGO_URI")
DB_NAME = os.getenv("DB_NAME")

client = MongoClient(
    MONGO_URI,
    serverSelectionTimeoutMS=30000,
    tlsCAFile=certifi.where()
)

# 選擇資料庫
db = client[DB_NAME]
fs = GridFS(db)

# 設定資料集合
users = db["users"]
products = db["products"]
favorites = db["favorites"]
messages = db["messages"]
conversations = db["conversations"]
transactions = db["transactions"]

# 測試資料庫連線
if __name__ == "__main__":
    client.admin.command("ping")
    print("MongoDB 連線成功！")
    print(f"資料庫名稱：{DB_NAME}")
