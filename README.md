# Debate V4

Từ một cuộc tranh luận tiếng Anh, V4 chọn tối đa 30 đoạn dài 61–89 giây, chấm điểm từng đoạn rồi dựng dọc các hạng bạn chọn. Mở [hướng dẫn V4](V4/Huong-dan.md) để xem cách tính điểm và định dạng tệp tham chiếu. V3 vẫn có thể mở bằng `Debate-V3.cmd`.

## Cài trên Windows x64

Cần Python 3.12 có Tkinter và FFmpeg có `ffprobe`, `libx264`, AAC trên PATH. Để nhập URL YouTube, cài thêm Deno trên PATH. Tại thư mục dự án, mở PowerShell và chạy một lần.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -c "from faster_whisper.utils import download_model; download_model('base')"
.\Debate-V4.cmd
```

Sau khi cài, nhấp đúp **Debate-V4.cmd**. V4 tự chọn Python trong `.venv` nếu có. Mô hình Whisper cần tải một lần để có thể chạy cục bộ. Nếu nâng cấp từ V4 cũ, chạy lại lệnh cài `requirements.txt` trong môi trường đang dùng để có thư viện `requests`.

## Tải video podcast từ Spotify

Dán link tập `https://open.spotify.com/episode/…` vào ô đầu tiên. Với link kênh `https://open.spotify.com/show/…`, bấm **Chọn tập** và chọn một tập trong danh sách. Chọn **Chỉ tải video gốc** để lưu MP4 và phụ đề SRT nếu có, hoặc chọn chế độ lập bảng điểm hay dựng dọc để chạy liền một lượt.

V4 chỉ tải tập có video H.264 và âm thanh AAC công khai, không mã hóa, không cần đăng nhập. Tập chỉ có âm thanh, chỉ cho xem trước hoặc yêu cầu DRM không được hỗ trợ. Nguồn ngắn hơn 61 giây vẫn có thể tải về. Xem [cách dùng phụ đề Spotify và lệnh tải](V4/Huong-dan.md#spotify).

## Cách dựng

1. Chọn video ngang, URL YouTube hoặc tập Spotify. Nên dùng bản gốc có nhiều cảnh cả hai người cùng xuất hiện.
2. Chọn **Chỉ lập bảng điểm** để xem nhanh hoặc **Bản xem 720p** để có bản xem ngang. Mở `Xem-V4.html` để tìm câu thoại, so sánh điểm và xem các mốc mở, thân, kết.
3. Để dựng lại, chọn đúng tệp gốc và `ranking.json` của lần phân tích trước. Nếu đã nhập URL, tệp gốc nằm trong thư mục Batch với tên `input.*`. Nhập `1,2,6` để xuất ba hạng tương ứng. Trường trống lấy mọi hạng đủ điểm.
4. Chọn bên của người trong vòng tròn ở lần lấy mẫu đầu tiên và độ phân giải dọc. V4 theo người đó qua các lần đổi góc. Khi chỉ thấy một mặt, V4 chuyển sang cận cảnh. Nếu không chắc chắn về cặp mặt, V4 giữ cảnh gốc trong khung dọc và ẩn vòng tròn.
5. Mở `Portrait/<lần dựng>/Xem-doc.html` để xem các MP4 và tua đến từng lần cả hai xuất hiện. Mỗi lượt tạo thư mục mới.

V4 dùng cùng bộ chữ động Peggy với [spotify-podcast-video](https://github.com/Canadawecome/spotify-podcast-video/tree/517cacb081bc0773cac737c4165d682c83a8a534). Video dọc dùng 25 fps. Bản 4K nâng nét từ khung làm việc 1280 × 720. Chi tiết khuôn mặt phụ thuộc vào góc quay và chất lượng nguồn. V4 tự dùng libx264 nếu thiếu NVENC. Để dùng SPAN trên GPU hỗ trợ DirectML, cài thêm gói này trước khi mở ứng dụng.

```powershell
.\.venv\Scripts\python.exe -m pip install --target V3/directml --no-deps onnxruntime-directml==1.24.4
```

## Dùng dòng lệnh

Ví dụ sau tạo bảng điểm rồi xuất hạng 1, 2 và 6. Đổi đường dẫn tệp và chọn hạng có trong kết quả.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 V4/run.py video.mp4 V4/Batch-demo --count 28 --plan
.\.venv\Scripts\python.exe -B -X utf8 V4/render_v4.py video.mp4 V4/Batch-demo/ranking.json --ranks 1,2,6 --quality 4k --side left
.\.venv\Scripts\python.exe -B -m unittest discover -s V4 -v
```

## Dữ liệu

[V4/debate-profile.json](V4/debate-profile.json) chứa thống kê tổng hợp từ 18 YouTube Shorts và 24 TikTok của ngách tranh luận. Có thể dùng CSV của riêng bạn theo [mẫu này](V4/mau-tham-chieu.csv). V4 không tự gọi dịch vụ tính phí hay đăng video. Không đưa khoá dịch vụ vào tệp tham chiếu. Dữ liệu từng video, lời thoại, ảnh, các bản xuất và bộ nhớ đệm chỉ lưu cục bộ theo mặc định.

## Dự án V3 cũ

Để mở dự án EffectCraft và FilmCraft bằng V3, đặt hai bản portable của [Storytold](https://github.com/storytold) trong `%LOCALAPPDATA%\Programs\Storytold`, với cấu trúc thư mục `effectcraft-*-windows-x64-portable` và `filmcraft-*-windows-x64-portable`. Sau khi cài V4 và DirectML ở trên, kích hoạt môi trường và cài thêm các thư viện của V3.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install --target landmark_lib --no-deps mediapipe==0.10.32 absl-py sounddevice
python -m pip install cffi
.\Debate-V3.cmd
```

V3 yêu cầu cả hai khuôn mặt hiện liên tục. Bản 4K của V3 cần NVENC. Xem [hướng dẫn V3](V3/Huong-dan.txt) về chỉnh phụ đề, dựng lại và các thành phần kèm theo.

## Nguồn mô hình và mã tích hợp

- [YuNet và SFace](https://github.com/opencv/opencv_zoo/tree/main/models) của OpenCV Zoo. Xem YuNet-LICENSE.txt và V3/SFace-LICENSE.txt.
- [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) cho biểu cảm.
- [LiveActionV1 SPAN](https://github.com/jcj83429/upscaling/tree/main/2xLiveActionV1_SPAN) cho tăng độ phân giải.
- [Nhánh Peggy](https://github.com/Canadawecome/spotify-podcast-video/tree/517cacb081bc0773cac737c4165d682c83a8a534). Xem V3/Peggy/LICENSE và V3/Peggy/NOTICE.
- Phần nhập tập Spotify tham khảo [quy trình tải của peggy-portrait](https://github.com/Canadawecome/spotify-podcast-video/tree/peggy-portrait).
