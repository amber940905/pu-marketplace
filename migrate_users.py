
from database import users

default_fields = {
    "avatar": "",
    "gender": "不公開",
    "department": "",
    "grade": "",
    "bio": ""
}

for field, default_value in default_fields.items():

    result = users.update_many(
        {field: {"$exists": False}},
        {"$set": {field: default_value}}
    )

    print(f"{field}：更新 {result.modified_count} 筆資料")

print("\n會員資料欄位更新完成！")
