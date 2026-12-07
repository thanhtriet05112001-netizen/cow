# HUFLIT Writing Studio - bản Streamlit (nghiên cứu, có đăng nhập)

## Chạy ở máy

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
mkdir -p .streamlit && cp .streamlit/secrets.toml.example .streamlit/secrets.toml
# điền key, bỏ dòng DATABASE_URL để dùng SQLite local
streamlit run app.py
```

Dữ liệu local nằm ở `data/app.db` (SQLite).

## Deploy Streamlit Community Cloud

1. Tạo Postgres miễn phí (Supabase hoặc Neon), copy chuỗi kết nối vào `DATABASE_URL`.
2. Đẩy mã lên GitHub, share.streamlit.io -> Create app -> `app.py`; dán Secrets (xem `secrets.toml.example`).
3. Đăng nhập `ADMIN` -> tab Tài khoản -> tạo SV01..SV40, tải `accounts.csv` và phát mật khẩu.

## Dữ liệu

- Mỗi tài khoản có nhật ký sự kiện riêng và trạng thái phiên riêng (đóng trình duyệt rồi đăng nhập lại vẫn tiếp tục).
- Sinh viên: thanh bên -> "Chuẩn bị tệp dữ liệu của tôi" -> tải JSON.
- Admin: tab Dữ liệu -> CSV tổng hợp cho SPSS, nhật ký, bài viết, hoặc ZIP (mỗi tài khoản một JSON); tab Từng tài khoản -> JSON/CSV của một người.

# cow
