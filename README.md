# Hriăm: nền tảng ngôn ngữ Ê Đê – tiếng Kinh

Đồ án môn Xử lý ngôn ngữ tự nhiên (NLP501): bộ dữ liệu song ngữ, mô hình dịch Ê Đê ↔ tiếng Kinh (tinh chỉnh NLLB-200)
và nền tảng web React + FastAPI.

## Cấu trúc

```text
frontend/            Giao diện React + TypeScript (Vite, React Router, TanStack Query, Zustand, React Hook Form + Zod)
  public/brand/      Logo, màu, hoa văn (sinh bằng scripts/make_brand.py)
backend/             API FastAPI + SQLAlchemy + Alembic (SQLite khi dev, PostgreSQL/Supabase khi deploy)
  app/api/v1/        auth, translation, forum, contributions, admin
  app/services/      pipeline dịch, từ điển, đóng góp, kiểm duyệt, strike, dataset release
  app/integrations/  adapter dịch máy (NLLB cục bộ, Gemini tuỳ chọn) và kiểm duyệt theo quy tắc
  app/tests/         test backend
  migrations/        Alembic
models/              Mô hình dịch chính thức (Git LFS)
  ede2vi/, vi2ede/   File mô hình; eval/ chứa kết quả đánh giá
scripts/             Dữ liệu, train, dịch, chạy server
  bible_scraper.py, realign.py               Cào và căn câu Kinh Thánh
  parse_ac.py, validate_ac.py, build_ac.py, dict_xlsx.py, split_dict.py   Dựng từ điển
  build_dataset.py, build_daily.py           Dựng bộ dữ liệu (chung và văn nói)
  train.py, train_daily.py                   Train (cần card NVIDIA)
  translate.py                               Dịch bằng mô hình (backend dùng lại file này)
  serve_public.ps1, serve_public.bat         Bật backend + Cloudflare Tunnel một lệnh (Windows)
  make_brand.py                              Sinh bộ nhận diện
data/                raw/ (PDF, HTML đã cào, câu hội thoại), verified/, dictionary/, interim/, dataset/
config/              videos.yaml: video được phép dùng
docs/                decisions.md (quyết định kỹ thuật)
runs/                Kết quả train tạm, không đưa lên git
```

## Chạy trên máy

Cần cài trước: Python 3.12, Node.js 22 trở lên, [Git LFS](https://git-lfs.com). Nên có 16 GB RAM và 10 GB trống. Lần đầu cần Internet.

### 1. Tải mã nguồn và mô hình

```bash
git lfs install
git clone https://github.com/bngbtran/Hriam.git
cd Hriam
git switch feat/edevoice-mvp   # bỏ dòng này khi nhánh đã được gộp
git lfs pull        # mô hình dịch trong models/, khoảng 2,5 GB
```

File `models/ede2vi/model.safetensors` phải nặng khoảng 1,2 GB. Chỉ vài trăm byte nghĩa là Git LFS chưa tải, chạy lại `git lfs pull`.

### 2. Backend (cổng 8000)

Từ thư mục gốc `Hriam`:

```bash
python -m venv .venv
.venv\Scriptsctivate                  # Windows; macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

cd backend
copy .env.example .env                  # macOS/Linux: cp .env.example .env
python -m app.cli setup                 # tạo bảng, vai trò, nhập từ điển
python -m app.cli create-admin --username admin
uvicorn app.main:app --port 8000
```

Mở http://127.0.0.1:8000/api/v1/docs để xem API. Dùng conda thì thay hai dòng `.venv` bằng `conda create -n hriam python=3.12` và `conda activate hriam`.

### 3. Frontend (cổng 5173)

Giữ backend chạy, mở cửa sổ lệnh thứ hai ở thư mục gốc:

```bash
cd frontend
npm install
npm run dev
```

Mở **http://localhost:5173** và đăng nhập bằng tài khoản `admin` vừa tạo.

Chỉ muốn chạy một cổng: `npm run build` trong `frontend/`, khởi động lại backend rồi mở http://127.0.0.1:8000.

### Những lần sau

```bash
git pull && git lfs pull
pip install -r requirements.txt         # khi requirements.txt thay đổi
cd backend && python -m app.cli migrate # khi có migration mới
```

### Kiểm thử

```bash
ruff check .
python -m pytest scripts/tests
cd backend && python -m pytest app/tests
```

### Ghi chú

- Lần đầu dùng giọng đọc, nhận dạng giọng nói hoặc trích video, máy tự tải thêm mô hình có sẵn từ Internet nên sẽ chậm.
- Mẫu giọng người thật (`data/speech/tts/clips`) không nằm trong git. Thiếu thì web đọc bằng giọng máy. Có thư mục này thì chạy `python -m app.cli import-clips` trong `backend/`.
- Bài viết văn hoá nằm trong `data/culture/`. Chạy `python -m app.cli import-culture` trong `backend/` để đưa vào trang Văn hoá ở trạng thái chờ duyệt; người có vai trò `language_expert` hoặc `admin` mở từng bài để duyệt.
- Từ đồng nghĩa tiếng Việt nằm trong `data/lexicon/dong_nghia.csv`. Sửa file rồi chạy `python -m app.cli import-synonyms` trong `backend/`, chạy lại không bị trùng.
- Chấm trợ lý: `python scripts/assistant_eval.py --model gemini`. Kết quả gần nhất: [docs/kiem_tra_tro_ly.md](docs/kiem_tra_tro_ly.md).
- Trợ lý dùng LLM khi có `GEMINI_API_KEY` trong `backend/.env`. Không có thì trả lời theo luật.
- Dịch máy dùng `models/ede2vi` và `models/vi2ede`; thiếu mô hình thì trả bản ghép nghĩa kèm nhãn "Cần xem lại".
- Câu khớp nguyên văn với ví dụ trong từ điển được trả luôn, nhãn "Ví dụ trong từ điển" (chưa chuyên gia xác minh).
- Gemini (tuỳ chọn): đặt `GEMINI_API_KEY` trong `backend/.env`. `MT_PROVIDER=local` chỉ dùng mô hình cục bộ; `auto` dùng mô hình cục bộ trước, thiếu hoặc lỗi thì Gemini; `gemini` dùng Gemini trước, lỗi thì rơi về mô hình cục bộ. Khi dùng Gemini, văn bản được gửi ra ngoài (Google) và giao diện ghi rõ điều này.
- Gán vai trò: `python -m app.cli grant --username lan --role language_expert`, hoặc trong Quản trị → Người dùng.

## Giọng nói và trợ lý

- `/assistant`: trợ lý tra từ, đọc mẫu, luyện đọc. Từ Ê Đê chỉ lấy từ từ điển đã duyệt. Không có LLM vẫn chạy bằng luật.
- `/conversation`: phòng hội thoại hai thiết bị, nói tiếng Ê Đê rồi chọn câu máy nghe được.
- `/admin/imports`: tải video bài giảng lên, máy trích chữ Ê Đê, nghĩa và đoạn đọc, rồi quản trị viên duyệt từng mục.
- `/admin/native-review`: người bản ngữ duyệt mẫu giọng, từ và câu mới, câu hỏi.

Lấy data và giọng từ video trong `config/videos.yaml` (chi tiết: [docs/decisions.md](docs/decisions.md), mục D8):

```bash
pip install -r requirements.txt
python scripts/speech_dataset.py download   # rồi region, ocr, segment
python scripts/slide_text.py                # chữ trên slide, cần env có paddleocr
python scripts/speech_spot.py emit          # nghe audio, chậm
python scripts/speech_spot.py build         # mẫu giọng kèm chữ
python scripts/speech_spot.py pairs         # cặp chữ Ê Đê - Việt
cd backend
python -m app.cli import-clips
python -m app.cli import-pairs
```

## Deploy

Vercel (giao diện) + backend và mô hình chạy trên máy một thành viên, mở ra Internet qua Cloudflare Tunnel + Supabase (database). Cách chạy trên VPS: [docs/runbook.md](docs/runbook.md).

## Train mô hình

```bash
conda activate msa
pip install -r requirements.txt
python scripts/train.py --check
python scripts/train_daily.py ede2vi   # train theo văn nói hằng ngày, hai giai đoạn, cần card NVIDIA
python scripts/translate.py "Jŭ msĕ si ak"
```

Train xong, đưa vào ứng dụng bằng `python scripts/export_model.py runs/<hướng>-noi/best models/<hướng>` rồi commit (Git LFS).

`train_daily.py` train nền trên toàn bộ dữ liệu (Kinh Thánh dùng bản tiếng Việt hiện đại), rồi train tiếp trên câu đời thường để dịch tự nhiên hơn. Câu hội thoại do người bản ngữ dịch đặt trong `data/raw/hoi_thoai/`.

## Dữ liệu

| Tập | Số cặp |
|---|---:|
| `train` | 35.367 |
| `dev_bible` / `dev_dict` | 793 / 182 |
| `test_bible` / `test_dict` | 665 / 297 |

Nguồn gồm Kinh Thánh hai bản, Từ điển Ê Đê – Việt (3.893 mục, 3.112 ví dụ) và vài câu ví dụ trong một bài báo về tách từ tiếng Ê Đê.

## Hạn chế và bản quyền

- Khoảng 80% tập train là văn Kinh Thánh, phần tiếng Việt là bản dịch năm 1925.
- Bản scan từ điển thiếu trang 146–147 của sách. Phần A–Č đã đối chiếu từng dòng với scan, phần D–Y mới đối chiếu một phần, và chưa có người bản ngữ rà soát.
- Bản Ê Đê 2015 nhiều khả năng còn bản quyền, nên repo này cần để private. Muốn công bố dữ liệu, cần xin phép bên giữ bản quyền.
- NLLB có giấy phép CC-BY-NC, chỉ dùng phi thương mại.
