# Debate V3

Công cụ dựng video tranh luận dọc trên Windows. V3 chọn đoạn từ 61 giây, theo dõi hai khuôn mặt, căn phụ đề và xuất Full HD hoặc 4K. Thiết kế cho nguồn ngang 16:9 có hai người cùng xuất hiện.

## Cài đặt trên Windows x64

1. Cài Python 3.12 có Tkinter, FFmpeg kèm ffprobe và Deno nếu sử dụng YouTube. Thêm các lệnh vào PATH.
2. Đặt hai bản portable của [Storytold](https://github.com/storytold) trong %LOCALAPPDATA%\Programs\Storytold. V3 tìm effectcraft-cli.exe và filmcraft-cli.exe trong các thư mục tương ứng dạng effectcraft-*-windows-x64-portable và filmcraft-*-windows-x64-portable.
3. Trong PowerShell tại thư mục repo, chạy các lệnh sau. Lần đầu cần mạng để tải thư viện và Whisper.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install --target landmark_lib --no-deps mediapipe==0.10.32 absl-py sounddevice
python -m pip install cffi
python -m pip install --target V3/directml --no-deps onnxruntime-directml==1.24.4
python -c "from faster_whisper.utils import download_model; download_model('base')"
.\Debate-V3.cmd
```

Mỗi lần chạy hãy kích hoạt lại môi trường .venv trước khi mở lệnh. Xuất 4K cần DirectML và NVIDIA NVENC. Tắt 4K nếu máy không hỗ trợ.

## Khóa khuôn mặt

Chọn bên trái hoặc phải lúc lấy mẫu. V3 đối chiếu khuôn mặt bằng YuNet và SFace cho cả lượt dựng, kể cả khi hai người đổi bên. Chỉ lưu thông tin kiểm tra và thời gian lấy mẫu trong báo cáo. Khi không xác nhận được cặp khuôn mặt, V3 bỏ đoạn ứng viên. Xem analysis/skipped.json trong thư mục kết quả nếu có. Chế độ lập kế hoạch chưa kiểm tra nhận diện.

Kết quả nằm trong V3/Batch-*/Xem-clip.html. Video, lịch sử, bản dựng thử và thư viện đã cài chỉ lưu trên máy. Các đường dẫn đến clip mẫu trong [hướng dẫn](V3/Huong-dan.txt) dành cho máy dựng ban đầu.

## Nguồn mô hình và mã tích hợp

- [YuNet và SFace](https://github.com/opencv/opencv_zoo/tree/main/models) của OpenCV Zoo. Xem YuNet-LICENSE.txt và V3/SFace-LICENSE.txt.
- [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) cho biểu cảm.
- [LiveActionV1 SPAN](https://github.com/jcj83429/upscaling/tree/main/2xLiveActionV1_SPAN) cho tăng độ phân giải.
- [Nhánh Peggy](https://github.com/Canadawecome/spotify-podcast-video/tree/517cacb081bc0773cac737c4165d682c83a8a534). Xem V3/Peggy/LICENSE và V3/Peggy/NOTICE.
