import os
from datetime import datetime, timezone
from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
from pymongo.errors import DuplicateKeyError
from database import users, products, favorites, messages, conversations, transactions
from flask_socketio import SocketIO, emit, join_room
from werkzeug.utils import secure_filename
from uuid import uuid4
from bson import ObjectId
from database import fs
from flask import send_file
from gridfs.errors import NoFile
from io import BytesIO
from PIL import Image
from departments import DEPARTMENTS

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]

# 初始化即時聊天功能
socketio = SocketIO(app, async_mode="threading")

# 商品圖片上傳設定
app.config["UPLOAD_FOLDER"] = os.path.join(
    app.root_path, "static", "uploads"
)

app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

users.create_index("email", unique=True)

conversations.create_index(
    [
        ("product_id", 1),
        ("buyer_id", 1),
        ("seller_id", 1)
    ],
    unique=True
)

messages.create_index(
    [("conversation_id", 1), ("created_at", 1)]
)

favorites.create_index(
    [("user_id", 1), ("product_id", 1)],
    unique=True
)


@app.route("/")
def index():

    latest_products = list(
        products.find({"status": "available"})
        .sort("created_at", -1)
        .limit(10)
    )

    return render_template(
        "index.html",
        latest_products=latest_products
    )



@app.route("/category")
def category():

    selected = request.args.get("type", "全部商品")
    keyword = request.args.get("q", "").strip()

    query = {"status": "available"}

    if selected != "全部商品":
        query["category"] = selected

    if keyword:
        import re

        query["$or"] = [
            {
                "name": {
                    "$regex": re.escape(keyword),
                    "$options": "i"
                }
            },
            {
                "description": {
                    "$regex": re.escape(keyword),
                    "$options": "i"
                }
            }
        ]

    filtered_products = list(
        products.find(query).sort("created_at", -1)
    )

    return render_template(
        "category.html",
        selected=selected,
        keyword=keyword,
        products=filtered_products
    )





@app.route("/detail/<product_id>")
def detail(product_id):

    if not ObjectId.is_valid(product_id):
        return "找不到此商品", 404

    product = products.find_one({
        "_id": ObjectId(product_id)
    })

    if product is None:
        return "找不到此商品", 404

    # 取得賣家公開資料
    seller = None
    seller_id = product.get("seller_id")

    if seller_id and ObjectId.is_valid(seller_id):
        seller = users.find_one(
            {"_id": ObjectId(seller_id)},
            {
                "nickname": 1,
                "avatar": 1,
                "department": 1,
                "grade": 1
            }
        )

    # 確認是否已收藏
    is_favorited = False

    if "user_id" in session:
        is_favorited = favorites.find_one({
            "user_id": session["user_id"],
            "product_id": product_id
        }) is not None

    return render_template(
        "detail.html",
        product=product,
        product_id=product_id,
        is_favorited=is_favorited,
        seller=seller
    )




@app.route("/favorite/<product_id>", methods=["POST"])
def toggle_favorite(product_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if not ObjectId.is_valid(product_id):
        return "找不到此商品", 404

    product = products.find_one({
        "_id": ObjectId(product_id)
    })

    if product is None:
        return "找不到此商品", 404

    query = {
        "user_id": session["user_id"],
        "product_id": product_id
    }

    existing = favorites.find_one(query)

    if existing:
        favorites.delete_one(query)

    else:
        favorites.update_one(
            query,
            {
                "$setOnInsert": {
                    "created_at": datetime.now(timezone.utc)
                }
            },
            upsert=True
        )

    return redirect(
        url_for("detail", product_id=product_id)
    )


@app.route("/publish", methods=["GET", "POST"])
def publish():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "")
        condition = request.form.get("condition", "")
        price = request.form.get("price", "")
        location = request.form.get("location", "").strip()
        image = request.files.get("image")

        if not all([name, description, category, condition, price, location]):
            return render_template(
                "publish.html",
                error="請填寫所有商品資料"
            )

        try:
            price = int(price)
            if price < 0:
                raise ValueError
        except ValueError:
            return render_template(
                "publish.html",
                error="請輸入有效的商品價格"
            )

        image_filename = ""

        if image and image.filename:

            extension = image.filename.rsplit(".", 1)[-1].lower()

            if extension not in ALLOWED_EXTENSIONS:
                return render_template(
                    "publish.html",
                    error="不支援此圖片格式"
                )

            image_filename = f"{uuid4().hex}.{extension}"

            fs.put(
                image.read(),
                filename=image_filename,
                content_type={
                    "jpg": "image/jpeg",
                    "jpeg": "image/jpeg",
                    "png": "image/png",
                    "webp": "image/webp"
                }[extension]
            )

        products.insert_one({
            "name": name,
            "description": description,
            "category": category,
            "condition": condition,
            "price": price,
            "location": location,
            "image": image_filename,
            "seller_id": session["user_id"],
            "seller_name": session["nickname"],
            "status": "available",
            "created_at": datetime.now(timezone.utc)
        })

        return redirect(url_for("index"))

    return render_template("publish.html")



@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = users.find_one({"email": email})

        if not user or not check_password_hash(user["password"], password):
            return render_template(
                "login.html",
                error="電子郵件或密碼錯誤"
            )

        session.clear()
        session["user_id"] = str(user["_id"])
        session["nickname"] = user["nickname"]
        session["email"] = user["email"]

        return redirect(url_for("index"))

    return render_template("login.html")




@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        nickname = request.form.get("nickname", "").strip()
        gender = request.form.get("gender", "不公開")
        department = request.form.get("department", "").strip()
        grade = request.form.get("grade", "").strip()

        if gender not in ["男性", "女性", "其他", "不公開"]:
            gender = "不公開"
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not nickname or not email or not password:
            return render_template(
                "register.html",
                error="請填寫所有欄位"
            )

        if len(password) < 8:
            return render_template(
                "register.html",
                error="密碼至少需要 8 個字元"
            )

        if password != confirm_password:
            return render_template(
                "register.html",
                error="兩次輸入的密碼不一致"
            )

        if users.find_one({"email": email}):
            return render_template(
                "register.html",
                error="此電子郵件已經註冊"
            )

        try:
            users.insert_one({
                "nickname": nickname,
                "email": email,
                "password": generate_password_hash(password),
                "created_at": datetime.now(timezone.utc),
                "avatar": "",
                "gender": gender,
                "department": department,
                "grade": grade,
                "bio": "",
            })
        except DuplicateKeyError:
            return render_template(
                "register.html",
                error="此電子郵件已經註冊"
            )

        return redirect(url_for("login"))

    return render_template("register.html")




@app.route("/messages")
def message_list():

    if "user_id" not in session:
        return redirect(url_for("login"))

    user_id = session["user_id"]

    chat_list = list(conversations.find({
        "$or": [
            {"buyer_id": user_id},
            {"seller_id": user_id}
        ]
    }).sort("updated_at", -1))

    for chat in chat_list:

        if chat["buyer_id"] == user_id:
            other_id = chat["seller_id"]
        else:
            other_id = chat["buyer_id"]

        # 取得對方公開會員資料
        other_user = users.find_one(
            {"_id": ObjectId(other_id)},
            {
                "nickname": 1,
                "avatar": 1
            }
        ) if ObjectId.is_valid(other_id) else None

        chat["other_id"] = other_id

        chat["other_name"] = (
            other_user.get("nickname", "未知會員")
            if other_user else "未知會員"
        )

        chat["other_avatar"] = (
            other_user.get("avatar", "")
            if other_user else ""
        )

        # 計算此聊天室的未讀訊息數量
        chat["unread_count"] = messages.count_documents({
            "conversation_id": str(chat["_id"]),
            "receiver_id": user_id,
            "is_read": False
        })

    return render_template(
        "messages.html",
        chat_list=chat_list
    )



@app.route("/contact/<product_id>", methods=["POST"])
def contact_seller(product_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if not ObjectId.is_valid(product_id):
        return "找不到此商品", 404

    product = products.find_one({
        "_id": ObjectId(product_id)
    })

    if product is None:
        return "找不到此商品", 404

    buyer_id = session["user_id"]
    seller_id = product["seller_id"]

    if buyer_id == seller_id:
        return redirect(
            url_for("detail", product_id=product_id)
        )

    query = {
        "product_id": product_id,
        "buyer_id": buyer_id,
        "seller_id": seller_id
    }

    conversations.update_one(
        query,
        {
            "$setOnInsert": {
                "product_name": product["name"],
                "last_message": "",
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc)
            }
        },
        upsert=True
    )

    conversation = conversations.find_one(query)

    return redirect(
        url_for(
            "chat",
            conversation_id=str(conversation["_id"])
        )
    )



@app.route("/chat")
def chat():

    if "user_id" not in session:
        return redirect(url_for("login"))

    conversation_id = request.args.get("conversation_id", "")

    if not ObjectId.is_valid(conversation_id):
        return redirect(url_for("message_list"))

    user_id = session["user_id"]

    conversation = conversations.find_one({
        "_id": ObjectId(conversation_id),
        "$or": [
            {"buyer_id": user_id},
            {"seller_id": user_id}
        ]
    })

    if conversation is None:
        return "無法存取此聊天室", 403

    if user_id == conversation["buyer_id"]:
        other_id = conversation["seller_id"]
    else:
        other_id = conversation["buyer_id"]

    other_user = users.find_one(
        {"_id": ObjectId(other_id)},
        {
            "nickname": 1,
            "avatar": 1,
            "department": 1,
            "grade": 1
        }
    ) if ObjectId.is_valid(other_id) else None

    other_name = (
        other_user["nickname"]
        if other_user else "未知會員"
    )

    # 將目前聊天室收到的訊息標記為已讀
    messages.update_many(
        {
            "conversation_id": conversation_id,
            "receiver_id": user_id,
            "is_read": False
        },
        {
            "$set": {
                "is_read": True
            }
        }
    )

    chat_messages = list(
        messages.find({
            "conversation_id": conversation_id
        }).sort("created_at", 1)
    )


    product = products.find_one({
        "_id": ObjectId(conversation["product_id"])
    })


    transaction = transactions.find_one(
        {
            "conversation_id": conversation_id
        },
        sort=[("created_at", -1)]
    )

    return render_template(
        "chat.html",
        conversation=conversation,
        conversation_id=conversation_id,
        other_name=other_name,
        other_user=other_user,
        other_id=other_id,
        chat_messages=chat_messages,
        current_user_id=user_id,
        product=product,
        transaction=transaction
    )





@app.route("/profile")
def profile():

    if "user_id" not in session:
        return redirect(url_for("login"))

    user_id = session["user_id"]

    user = users.find_one({
        "_id": ObjectId(user_id)
    })

    if user is None:
        session.clear()
        return redirect(url_for("login"))

    product_count = products.count_documents({
        "seller_id": user_id
    })

    favorite_count = favorites.count_documents({
        "user_id": user_id
    })

    completed_count = transactions.count_documents({
        "status": "已完成",
        "$or": [
            {"buyer_id": user_id},
            {"seller_id": user_id}
        ]
    })

    return render_template(
        "profile.html",
        user=user,
        nickname=user["nickname"],
        email=user["email"],
        product_count=product_count,
        favorite_count=favorite_count,
        completed_count=completed_count
    )



@app.route("/favorites")
def my_favorites():

    if "user_id" not in session:
        return redirect(url_for("login"))

    saved_records = favorites.find({
        "user_id": session["user_id"]
    }).sort("created_at", -1)

    saved_products = []

    for record in saved_records:

        product_id = record["product_id"]

        if ObjectId.is_valid(product_id):

            product = products.find_one({
                "_id": ObjectId(product_id)
            })

            if product:
                saved_products.append(product)

    return render_template(
        "favorites.html",
        saved_products=saved_products
    )


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/transactions")
def transaction_list():

    if "user_id" not in session:
        return redirect(url_for("login"))

    user_id = session["user_id"]
    selected = request.args.get("status", "全部")

    query = {
        "$or": [
            {"buyer_id": user_id},
            {"seller_id": user_id}
        ]
    }

    if selected in [
        "進行中", "待面交", "已完成",
        "已取消", "已拒絕"
    ]:
        query["status"] = selected

    trade_list = list(
        transactions.find(query).sort("updated_at", -1)
    )

    for trade in trade_list:

        if trade["buyer_id"] == user_id:
            trade["role"] = "買家"
            other_id = trade["seller_id"]
        else:
            trade["role"] = "賣家"
            other_id = trade["buyer_id"]

        other_user = users.find_one({
            "_id": ObjectId(other_id)
        })

        trade["other_name"] = (
            other_user["nickname"]
            if other_user else "未知會員"
        )

    return render_template(
        "transactions.html",
        trade_list=trade_list,
        selected=selected
    )



# 驗證聊天室成員
def get_chat_conversation(conversation_id):

    if "user_id" not in session:
        return None

    if not ObjectId.is_valid(conversation_id):
        return None

    return conversations.find_one({
        "_id": ObjectId(conversation_id),
        "$or": [
            {"buyer_id": session["user_id"]},
            {"seller_id": session["user_id"]}
        ]
    })


# 加入聊天室
@socketio.on("join_chat")
def handle_join_chat(data):

    conversation_id = data.get("conversation_id", "")

    conversation = get_chat_conversation(conversation_id)

    if conversation is None:
        return

    join_room(conversation_id)


# 即時標記訊息已讀
@socketio.on("mark_as_read")
def handle_mark_as_read(data):

    conversation_id = data.get("conversation_id", "")

    conversation = get_chat_conversation(conversation_id)

    if conversation is None:
        return

    messages.update_many(
        {
            "conversation_id": conversation_id,
            "receiver_id": session["user_id"],
            "is_read": False
        },
        {
            "$set": {
                "is_read": True
            }
        }
    )


# 傳送聊天訊息
@socketio.on("send_message")
def handle_send_message(data):

    conversation_id = data.get("conversation_id", "")
    content = data.get("content", "").strip()

    conversation = get_chat_conversation(conversation_id)

    if conversation is None or not content:
        return

    if len(content) > 1000:
        return

    now = datetime.now(timezone.utc)


    if session["user_id"] == conversation["buyer_id"]:
        receiver_id = conversation["seller_id"]
    else:
        receiver_id = conversation["buyer_id"]

    message = {
        "conversation_id": conversation_id,
        "sender_id": session["user_id"],
        "receiver_id": receiver_id,
        "content": content,
        "is_read": False,
        "created_at": now
    }


    messages.insert_one(message)

    conversations.update_one(
        {"_id": ObjectId(conversation_id)},
        {
            "$set": {
                "last_message": content,
                "updated_at": now
            }
        }
    )

    emit(
        "receive_message",
        {
            "sender_id": session["user_id"],
            "content": content,
            "created_at": now.isoformat()
        },
        to=conversation_id
    )


# 全站未讀訊息數量
@app.context_processor
def inject_unread_count():

    unread_total = 0

    if "user_id" in session:

        unread_total = messages.count_documents({
            "receiver_id": session["user_id"],
            "is_read": False
        })

    return {
        "unread_total": unread_total
    }


# 取得即時未讀訊息數量
@app.route("/api/unread-count")
def unread_count_api():

    if "user_id" not in session:
        return {"unread_count": 0}

    count = messages.count_documents({
        "receiver_id": session["user_id"],
        "is_read": False
    })

    return {"unread_count": count}


# 買家提出交易申請
@app.route("/transaction/request/<conversation_id>", methods=["POST"])
def request_transaction(conversation_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if not ObjectId.is_valid(conversation_id):
        return "找不到聊天室", 404

    conversation = conversations.find_one({
        "_id": ObjectId(conversation_id),
        "buyer_id": session["user_id"]
    })

    if conversation is None:
        return "無權提出交易申請", 403

    product = products.find_one({
        "_id": ObjectId(conversation["product_id"]),
        "status": "available"
    })

    if product is None:
        return "此商品目前無法交易", 400

    existing = transactions.find_one({
        "conversation_id": conversation_id,
        "status": {
            "$in": ["進行中", "待面交", "已完成"]
        }
    })

    if existing:
        return redirect(url_for(
            "chat",
            conversation_id=conversation_id
        ))

    now = datetime.now(timezone.utc)

    transactions.insert_one({
        "conversation_id": conversation_id,
        "product_id": conversation["product_id"],
        "product_name": product["name"],
        "product_image": product.get("image", ""),
        "price": product["price"],
        "buyer_id": conversation["buyer_id"],
        "seller_id": conversation["seller_id"],
        "location": product["location"],
        "status": "進行中",
        "created_at": now,
        "updated_at": now
    })

    return redirect(url_for(
        "chat",
        conversation_id=conversation_id
    ))


# 更新交易狀態
@app.route("/transaction/<transaction_id>/<action>", methods=["POST"])
def update_transaction(transaction_id, action):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if not ObjectId.is_valid(transaction_id):
        return "找不到交易紀錄", 404

    user_id = session["user_id"]

    transaction = transactions.find_one({
        "_id": ObjectId(transaction_id),
        "$or": [
            {"buyer_id": user_id},
            {"seller_id": user_id}
        ]
    })

    if transaction is None:
        return "無權操作此交易", 403

    status = transaction["status"]
    is_seller = user_id == transaction["seller_id"]
    product_id = ObjectId(transaction["product_id"])

    if action == "accept" and is_seller and status == "進行中":

        result = products.update_one(
            {
                "_id": product_id,
                "status": "available"
            },
            {
                "$set": {
                    "status": "reserved",
                    "reserved_transaction_id": transaction_id
                }
            }
        )

        if result.modified_count == 0:
            return "此商品已被預訂或售出", 400

        new_status = "待面交"

    elif action == "reject" and is_seller and status == "進行中":

        new_status = "已拒絕"

    elif action == "cancel" and status in ["進行中", "待面交"]:

        if status == "待面交":
            products.update_one(
                {
                    "_id": product_id,
                    "status": "reserved",
                    "reserved_transaction_id": transaction_id
                },
                {
                    "$set": {"status": "available"},
                    "$unset": {"reserved_transaction_id": ""}
                }
            )

        new_status = "已取消"

    elif action == "complete" and is_seller and status == "待面交":

        result = products.update_one(
            {
                "_id": product_id,
                "status": "reserved",
                "reserved_transaction_id": transaction_id
            },
            {
                "$set": {"status": "sold"},
                "$unset": {"reserved_transaction_id": ""}
            }
        )

        if result.modified_count == 0:
            return "商品狀態異常，無法完成交易", 400

        new_status = "已完成"

    else:

        return "目前無法執行此操作", 400

    transactions.update_one(
        {
            "_id": ObjectId(transaction_id),
            "status": status
        },
        {
            "$set": {
                "status": new_status,
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    return redirect(url_for(
        "chat",
        conversation_id=transaction["conversation_id"]
    ))


@app.route("/my-products")
def my_products():

    if "user_id" not in session:
        return redirect(url_for("login"))

    my_product_list = list(
        products.find({
            "seller_id": session["user_id"]
        }).sort("created_at", -1)
    )

    return render_template(
        "my_products.html",
        my_product_list=my_product_list
    )


# 編輯商品
@app.route("/edit-product/<product_id>", methods=["GET", "POST"])
def edit_product(product_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if not ObjectId.is_valid(product_id):
        return "找不到商品", 404

    query = {
        "_id": ObjectId(product_id),
        "seller_id": session["user_id"],
        "status": {"$in": ["available", "hidden"]}
    }

    product = products.find_one(query)

    if product is None:
        return "無法編輯此商品", 403

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "")
        condition = request.form.get("condition", "")
        location = request.form.get("location", "").strip()

        if not all([name, description, category, condition, location]):
            return render_template(
                "edit_product.html",
                product=product,
                error="請填寫所有商品資料"
            )

        try:
            price = int(request.form.get("price", ""))

            if price < 0:
                raise ValueError

        except ValueError:
            return render_template(
                "edit_product.html",
                product=product,
                error="請輸入有效的商品價格"
            )

        result = products.update_one(query, {
            "$set": {
                "name": name,
                "description": description,
                "category": category,
                "condition": condition,
                "price": price,
                "location": location,
                "updated_at": datetime.now(timezone.utc)
            }
        })

        if result.matched_count == 0:
            return "商品狀態已變更，無法編輯", 409

        return redirect(url_for("my_products"))

    return render_template(
        "edit_product.html",
        product=product
    )


# 下架及重新上架商品
@app.route("/toggle-product/<product_id>", methods=["POST"])
def toggle_product(product_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if not ObjectId.is_valid(product_id):
        return "找不到商品", 404

    product = products.find_one({
        "_id": ObjectId(product_id),
        "seller_id": session["user_id"]
    })

    if product is None:
        return "無權操作此商品", 403

    if product["status"] == "available":
        new_status = "hidden"

    elif product["status"] == "hidden":
        new_status = "available"

    else:
        return "此商品目前無法變更狀態", 400

    result = products.update_one({
        "_id": ObjectId(product_id),
        "seller_id": session["user_id"],
        "status": product["status"]
    }, {
        "$set": {
            "status": new_status,
            "updated_at": datetime.now(timezone.utc)
        }
    })

    if result.matched_count == 0:
        return "商品狀態已變更，請重新整理", 409

    return redirect(url_for("my_products"))


@app.route("/static/uploads/<filename>")
def uploaded_image(filename):

    try:
        image_file = fs.get_last_version(filename=filename)

        return send_file(
            BytesIO(image_file.read()),
            mimetype=image_file.content_type,
            download_name=filename
        )

    except NoFile:

        from flask import send_from_directory

        return send_from_directory(
            app.config["UPLOAD_FOLDER"],
            filename
        )


@app.route("/edit-profile", methods=["GET", "POST"])
def edit_profile():

    if "user_id" not in session:
        return redirect(url_for("login"))

    user_id = ObjectId(session["user_id"])
    user = users.find_one({"_id": user_id})

    if user is None:
        session.clear()
        return redirect(url_for("login"))

    if request.method == "POST":

        nickname = request.form.get("nickname", "").strip()
        gender = request.form.get("gender", "不公開")
        department = request.form.get("department", "").strip()
        grade = request.form.get("grade", "").strip()
        bio = request.form.get("bio", "").strip()

        if not nickname or len(nickname) > 30:
            return render_template(
                "edit_profile.html",
                user=user,
                error="請輸入 1 至 30 字的暱稱"
            )

        if gender not in ["男性", "女性", "其他", "不公開"]:
            gender = "不公開"

        update_data = {
            "nickname": nickname,
            "gender": gender,
            "department": department[:60],
            "grade": grade[:20],
            "bio": bio[:200],
            "updated_at": datetime.now(timezone.utc)
        }

        avatar = request.files.get("avatar")

        if avatar and avatar.filename:

            try:
                with Image.open(avatar.stream) as photo:

                    if photo.format not in ["JPEG", "PNG", "WEBP"]:
                        raise ValueError("不支援的圖片格式")

                    if photo.width * photo.height > 20000000:
                        raise ValueError("圖片尺寸過大")

                    photo.thumbnail((512, 512))
                    photo = photo.convert("RGB")

                    buffer = BytesIO()
                    photo.save(buffer, format="JPEG", quality=85)

                filename = f"avatar_{uuid4().hex}.jpg"

            except Exception:
                return render_template(
                    "edit_profile.html",
                    user=user,
                    error="請上傳有效的 JPG、PNG 或 WEBP 圖片"
                )

            fs.put(
                buffer.getvalue(),
                filename=filename,
                content_type="image/jpeg"
            )

            update_data["avatar"] = filename

        users.update_one(
            {"_id": user_id},
            {"$set": update_data}
        )

        products.update_many(
            {"seller_id": session["user_id"]},
            {"$set": {"seller_name": nickname}}
        )

        session["nickname"] = nickname

        return redirect(url_for("profile"))

    return render_template(
        "edit_profile.html",
        user=user
    )

@app.context_processor
def inject_departments():
    return {
        "department_groups": DEPARTMENTS
    }


@app.route("/member/<member_id>")
def member_profile(member_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if not ObjectId.is_valid(member_id):
        return "找不到此會員", 404

    member = users.find_one(
        {"_id": ObjectId(member_id)},
        {
            "nickname": 1,
            "avatar": 1,
            "gender": 1,
            "department": 1,
            "grade": 1,
            "bio": 1
        }
    )

    if member is None:
        return "找不到此會員", 404

    member_products = list(
        products.find({
            "seller_id": member_id,
            "status": "available"
        }).sort("created_at", -1)
    )

    completed_count = transactions.count_documents({
        "status": "已完成",
        "$or": [
            {"buyer_id": member_id},
            {"seller_id": member_id}
        ]
    })

    return render_template(
        "member.html",
        member=member,
        member_id=member_id,
        member_products=member_products,
        product_count=len(member_products),
        completed_count=completed_count
    )


if __name__ == "__main__":
    socketio.run(
        app,
        host="0.0.0.0",
        port=5001,
        debug=False,
        allow_unsafe_werkzeug=True
    )