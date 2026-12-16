
from pathlib import Path
import mimetypes
from database import fs

upload_folder = Path(__file__).parent / "static" / "uploads"

count = 0

for image_path in upload_folder.iterdir():

    if not image_path.is_file():
        continue

    if image_path.suffix.lower() not in [
        ".jpg", ".jpeg", ".png", ".webp"
    ]:
        continue

    if fs.exists(filename=image_path.name):
        print(f"已存在，略過：{image_path.name}")
        continue

    content_type = mimetypes.guess_type(image_path.name)[0]

    with image_path.open("rb") as image_file:

        fs.put(
            image_file,
            filename=image_path.name,
            content_type=content_type
        )

    count += 1

    print(f"搬移成功：{image_path.name}")

print(f"\n圖片搬移完成，共新增 {count} 張圖片。")
