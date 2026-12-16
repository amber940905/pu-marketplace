
const imageInput = document.getElementById("product-image");
const imagePreview = document.getElementById("image-preview");
const uploadPlaceholder = document.getElementById("upload-placeholder");

if (imageInput) {
    imageInput.addEventListener("change", function () {
        const file = this.files[0];

        if (file) {
            const reader = new FileReader();

            reader.onload = function (event) {
                imagePreview.src = event.target.result;
                imagePreview.hidden = false;
                uploadPlaceholder.style.display = "none";
            };

            reader.readAsDataURL(file);
        }
    });
}




// 顯示及隱藏密碼
document.querySelectorAll(".password-toggle").forEach(button => {
    button.addEventListener("click", function () {
        const target = document.getElementById(this.dataset.target);

        const isHidden = target.type === "password";

        target.type = isHidden ? "text" : "password";

        this.innerHTML = isHidden
            ? '<i data-lucide="eye-off"></i>'
            : '<i data-lucide="eye"></i>';

        lucide.createIcons();
    });
});




// Socket.IO 即時聊天功能
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const chatMessages = document.getElementById("chat-messages");

if (chatForm && chatInput && chatMessages) {

    const conversationId = chatForm.dataset.conversationId;
    const currentUserId = chatForm.dataset.userId;

    const socket = io();

    // 顯示台灣時間
    function formatChatTime(value) {
        return new Date(value).toLocaleTimeString("zh-TW", {
            timeZone: "Asia/Taipei",
            hour: "2-digit",
            minute: "2-digit",
            hour12: false
        });
    }

    // 自動捲動至最新訊息
    function scrollToBottom() {
        chatMessages.lastElementChild?.scrollIntoView({
            behavior: "smooth",
            block: "end"
        });
    }

    // 轉換歷史訊息時間
    document.querySelectorAll(".chat-time[data-time]").forEach(item => {
        item.textContent = formatChatTime(item.dataset.time);
    });

    // 連線並加入聊天室
    socket.on("connect", function () {

        socket.emit("join_chat", {
            conversation_id: conversationId
        });

        console.log("聊天室連線成功");

    });

    // 傳送訊息
    chatForm.addEventListener("submit", function (event) {

        event.preventDefault();

        const content = chatInput.value.trim();

        if (!content) return;

        if (!socket.connected) {
            alert("聊天室尚未連線，請稍後再試。");
            return;
        }

        socket.emit("send_message", {
            conversation_id: conversationId,
            content: content
        });

    });

    // 接收即時訊息
    socket.on("receive_message", function (data) {

        const emptyMessage = document.getElementById("chat-empty");

        if (emptyMessage) {
            emptyMessage.remove();
        }

        const isMine = data.sender_id === currentUserId;

        // 收到對方訊息時，自動標記已讀
if (!isMine && document.visibilityState === "visible") {
    socket.emit("mark_as_read", {
        conversation_id: conversationId
    });
}

        const row = document.createElement("div");

        row.className = isMine
            ? "chat-row sent"
            : "chat-row received";

        const bubble = document.createElement("div");
        bubble.className = "chat-bubble";
        bubble.textContent = data.content;

        const time = document.createElement("span");
        time.className = "chat-time";
        time.textContent = formatChatTime(data.created_at);

        row.appendChild(bubble);
        row.appendChild(time);

        chatMessages.appendChild(row);

        if (isMine && chatInput.value.trim() === data.content) {
            chatInput.value = "";
        }

        scrollToBottom();

    });

    socket.on("connect_error", function () {
        console.log("聊天室連線失敗");
    });

    // 使用者重新回到聊天室時，標記訊息已讀
document.addEventListener("visibilitychange", function () {

    if (document.visibilityState === "visible" && socket.connected) {

        socket.emit("mark_as_read", {
            conversation_id: conversationId
        });

    }

});

    scrollToBottom();

}


// 自動更新底部導覽列未讀通知
const messageNav = document.querySelector(
    '.bottom-nav a[href="/messages"]'
);

if (messageNav) {

    async function updateUnreadCount() {

        try {

            const response = await fetch("/api/unread-count", {
                cache: "no-store"
            });

            if (!response.ok) return;

            const data = await response.json();
            const count = data.unread_count;

            let badge = messageNav.querySelector(
                ".nav-unread-count"
            );

            if (count > 0) {

                if (!badge) {
                    badge = document.createElement("span");
                    badge.className = "nav-unread-count";
                    messageNav.appendChild(badge);
                }

                badge.textContent = count > 99 ? "99+" : count;

            } else if (badge) {

                badge.remove();

            }

        } catch (error) {

            console.log("未讀通知更新失敗", error);

        }

    }

    updateUnreadCount();

    setInterval(updateUnreadCount, 3000);

}

/* 商品分享功能 */

const shareProductButton = document.getElementById("share-product");

if (shareProductButton) {

    shareProductButton.addEventListener("click", async () => {

        const shareData = {
            title: shareProductButton.dataset.title,
            text: "在靜宜二手市集發現了一件好物！",
            url: window.location.href
        };

        try {

            if (navigator.share) {

                await navigator.share(shareData);

            } else if (navigator.clipboard && window.isSecureContext) {

                await navigator.clipboard.writeText(shareData.url);

                alert("商品連結已複製！");

            } else {

                window.prompt("請複製商品分享連結：", shareData.url);

            }

        } catch (error) {

            if (error.name !== "AbortError") {
                window.prompt("請複製商品分享連結：", shareData.url);
            }

        }

    });

}

