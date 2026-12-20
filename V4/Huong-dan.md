# Debate V4 • Chọn đoạn và xếp hạng

Mở **Debate-V4.cmd** sau khi [cài V4](../README.md). Chọn tệp video, URL YouTube hoặc tập Spotify, số clip tối đa và ngưỡng điểm xuất. Bộ phân tích lời hiện dành cho tranh luận tiếng Anh. V4 dùng lại FFmpeg, Whisper base, YuNet và bộ chữ Peggy. V3 vẫn chạy độc lập.

## Spotify

1. Dán link tập vào ô nguồn. Nếu dán link kênh, bấm **Chọn tập**. Danh sách chỉ bao gồm các tập hiển thị trên trang công khai của kênh. Nếu thiếu tập, dán link tập trực tiếp. Dùng link đầy đủ trên `open.spotify.com` hoặc URI `spotify:episode:…`.
2. Chọn **Chỉ tải video gốc** rồi bấm **Chạy V4** để mở thư mục chứa `input.mp4`, `source.json` và các phụ đề có sẵn như `input.en-us.srt`. V4 lấy bản H.264 có độ phân giải cao nhất tương thích và ghép AAC, giữ chất lượng gốc. Tùy chọn dọc 4K chỉ áp dụng khi dựng.
3. Để tự động tải và phân tích trong một lần, chọn **Chỉ lập bảng điểm**, **Bản xem 720p** hoặc chế độ dựng dọc ngay từ đầu. Nếu đã tải, chọn `input.mp4` để tránh tải lần nữa. Khi dựng lại, có thể nhập lại link tập nếu `input.mp4`, `source.json`, `source.sha256` và `ranking.json` cùng thư mục.

V4 ưu tiên lời từ SRT tiếng Anh cạnh video và dùng Whisper để căn thời gian từng từ cho Peggy. Nếu thiếu SRT, V4 dùng Whisper. Bật **Nhanh** khi có SRT tiếng Anh để bỏ qua Whisper và ước lượng thời gian từ trong từng câu. Các bản dịch khác được lưu riêng. Với tệp riêng, đặt tên cùng gốc như `video.en.srt` hoặc `video.srt` cạnh `video.mp4`. Khi sửa SRT, hãy lập lại bảng điểm để cập nhật lời.

Ví dụ PowerShell từ thư mục dự án. Thay các mã mẫu bằng mã kênh và tập thật. Lệnh đầu liệt kê các tập. Ba lệnh tiếp theo tải nguồn, chấm tối đa 28 đoạn rồi dựng hạng 1.

```powershell
.\.venv\Scripts\python.exe -X utf8 V4/spotify.py "https://open.spotify.com/show/MA_KENH"
.\.venv\Scripts\python.exe -X utf8 V4/run.py "https://open.spotify.com/episode/MA_TAP" V4/Batch-spotify --download-only
.\.venv\Scripts\python.exe -X utf8 V4/run.py V4/Batch-spotify/input.mp4 V4/Batch-spotify --count 28 --plan
.\.venv\Scripts\python.exe -X utf8 V4/render_v4.py V4/Batch-spotify/input.mp4 V4/Batch-spotify/ranking.json --ranks 1 --quality hd
```

Để tải và chấm trong một lệnh, thay `--download-only` bằng `--count 28 --plan` và bỏ qua bước chấm tiếp theo. Khi chấm có thể dùng `--srt duong-dan.srt` để chọn phụ đề, `--fast-srt` để ước lượng mốc từ hoặc `--no-srt` để chỉ dùng Whisper. Mỗi lần tải cần thư mục mới để tránh ghi đè nguồn cũ.

Chỉ sử dụng nội dung bạn có quyền khai thác. V4 không nhận tài khoản hay cookie Spotify. Nếu không có luồng video đầy đủ và công khai ở khu vực của bạn, hãy chọn tập khác hoặc dùng tệp video bạn có sẵn.

## Xem kết quả

- Trong thư mục Batch, mở **Xem-V4.html** để lọc hạng và kiểu mở, tìm lời nói, tua đến hook, thân bài và kết. Mở **ranking.csv** để so sánh từng tiêu chí. **ranking.json** chứa cả lời thoại và mốc cắt.
- Điểm tối thiểu lọc file xuất, vẫn giữ mọi ứng viên trong bảng. Bản xem 720p giữ toàn khung nguồn để kiểm tra lời nói ngay cả khi máy quay chỉ chiếu một người. Bản dọc mặc định dùng video thật theo từng góc máy. Nếu bật tùy chọn bỏ clip thiếu cặp mặt, V4 sẽ ghi lý do trong status.json.
- Hook dài 5–10 giây. Khi đưa đoạn hay lên trước, V4 quay lại phần dẫn và giữ lần xuất hiện gốc của câu đó. Tổng thời lượng 61–89 giây đã tính cả đoạn dẫn. Hai clip khác nhau không được dùng chồng khoảng nguồn. Nếu không đủ nội dung sẽ có ít clip hơn số yêu cầu.
- Xem lại bản chép lời ở cảnh nói chồng, tên riêng và số liệu trước khi đăng. Tiêu đề tự động được lấy từ câu mở. Kiểm tra ý nghĩa trong toàn bộ phát biểu để tránh làm sai ngữ cảnh.

## Dựng lại và kiểm tra bản dọc

- Chọn **Dựng lại từ ranking.json** và đúng tệp nguồn. Giữ source.sha256 cạnh ranking.json. Ứng dụng kiểm tra nội dung nguồn trước khi sử dụng lại thời gian đã chấm. Phần tham chiếu, lịch sử và số lượng ứng viên chỉ áp dụng khi phân tích mới.
- Hạng là số thứ tự trong bảng điểm. Điểm tối thiểu vẫn áp dụng khi bạn nhập các hạng cụ thể. Muốn lấy đúng 1, 2 và 6 thì nhập `1,2,6` và đặt ngưỡng điểm là 0.
- Để sửa tên riêng hoặc đoạn nói chồng, sao chép ranking.json cạnh bản gốc rồi sửa trường words trên bản sao. Mỗi mục chứa giây bắt đầu, giây kết thúc, từ và số phần ghép. Giữ thời gian theo clip đã ghép. Chọn bản sao khi dựng lại.
- V4 lấy mẫu YuNet và SFace ở điểm cắt và mỗi 5 khung hình. Mẫu nhận dạng chỉ giữ trong bộ nhớ cho cả lượt dựng. anchor.json ghi vị trí lấy mẫu, không chứa vector khuôn mặt. Khi đổi người trong vòng tròn, đổi tùy chọn bên trái hoặc phải rồi dựng lại.
- Nếu chưa xác minh được hai mặt, chế độ mặc định xuất clip với cảnh quay đơn hoặc cảnh rộng. Chỉ số circle_seconds trong status.json cho biết tổng thời lượng có vòng tròn. Các mốc trong circle_intervals tính bằng giây trên bản dọc. Kiểm tra kỹ góc nghiêng, chuyển cảnh nhanh hoặc đoạn có khách khác.
- V4 kiểm tra số khung hình, âm thanh AAC liên tục và giải mã cả tệp trước khi đưa vào trang xem. Bảng cue Peggy của mỗi clip được giữ cạnh MP4. Lệnh `render_v4.py` có các tùy chọn `--quality hd`, `--quality 4k`, `--minimum 80`, `--side right`, `--strict` để loại clip thiếu mặt, `--no-ai` để tắt SPAN hoặc `--cpu` để tắt cả SPAN lẫn NVENC.

## Dữ liệu vidIQ

V4 nhận tệp dữ liệu đã chuẩn hóa. Kết nối vidIQ trong ChatGPT không tự cấp quyền truy cập cho ứng dụng Python. Không nhập khóa API, cookie hay mật khẩu vào tệp.

Kho mã kèm debate-profile.json tổng hợp từ 42 mẫu được giữ lại sau khi phân tích 26 Shorts và 24 TikTok. Nếu máy có V4/vidIQ-50.csv, giao diện sẽ ưu tiên tệp chi tiết đó. Trường include bằng 0 loại mẫu. Có thể chọn nguồn khác, xóa ô tham chiếu hoặc dùng --no-refs với run.py để chấm thử. Công cụ không tự chi credit hay đăng video.

1. Chọn chủ đề và kênh tham chiếu. Tìm kênh tương tự, kiểm tra các Shorts vượt mức thông thường, tìm TikTok theo định dạng đối đáp. Giữ chỉ số nền tảng riêng. Thu thập trước 20 video, mở rộng tối đa 50 khi hai kiểu dẫn đầu khó phân biệt hoặc cần so sánh nhiều nền tảng.
2. Điền theo mau-tham-chieu.csv. Mỗi dòng có URL gốc đầy đủ của YouTube hoặc TikTok và channel. Dùng nhãn hook_type, end_type sau khi xem phần mở khoảng 0–8 giây và 5–10 giây cuối. Có thể thay bằng lời thoại tiếng Anh ở opening và closing cho bộ quy tắc gợi ý nhãn. Tránh suy đoán từ tiêu đề. Điền duration theo giây. Nhập số thuần vào views, vph và outlier, để trống nếu thiếu. Trường replay nhận yes, no hoặc uncertain. Video trùng, độc thoại, tổng hợp hoặc không phù hợp ghi include bằng 0 và nêu lý do trong note.
3. Mã mở gồm claim (lập trường), question (câu hỏi), counter (phản bác), clash (ngắt lời), number (số liệu), story (dẫn chuyện). Mã kết tương ứng lần lượt là chốt quan điểm, câu hỏi bỏ ngỏ, phản bác, tranh luận còn tiếp diễn, kết bằng dữ kiện và hạ nhịp. Có thêm reaction cho kết bằng biểu cảm. Bộ chọn video nguồn dùng lời thoại và chuyển động mặt, chưa tự phân loại kết chỉ có biểu cảm.
4. V4 khử trùng theo ID, xếp trong từng nền tảng theo thứ hạng outlier, VPH và lượt xem với trọng số 45%, 35%, 20%. Cột thiếu quá 20% dữ liệu không được tính. Khi nạp hai nền tảng, lấy xen kẽ tối đa 50 video. Không dùng số view TikTok để so với VPH YouTube.
5. Điểm khớp ngách ưu tiên kiểu mở (45%), kiểu kết (30%) và kết thường đi với kiểu mở (25%). Cặp ít mẫu được điều chỉnh về tần suất kết chung. Với ít nhất 8 mẫu đúng thời lượng, tín hiệu của mỗi nền tảng dùng 65% mẫu rộng và 35% mẫu 61–89 giây. Hai nền tảng có trọng số ngang nhau. Khi phần lớn mẫu không lặp câu mở, V4 ưu tiên giữ trình tự gốc. Nếu đưa hook lên đầu, V4 kiểm tra từ chung với nội dung còn lại và giữ mạch gốc ở phần thân. Đây là quy tắc biên tập có thể thử nghiệm thêm.
6. Bộ tham chiếu cần ít nhất 20 video hợp lệ tổng cộng. Khi không dùng tệp, V4 quy đổi 85 điểm nguồn về thang 100. Chỉ sử dụng dữ liệu hiệu suất đã đăng từ cùng một nền tảng trong một lần hiệu chỉnh.

## Điểm biên tập

| Tiêu chí | Tối đa |
|---|---:|
| Hook | 25 |
| Khớp mẫu ngách | 15 |
| Diễn biến | 15 |
| Kết thúc | 15 |
| Phản ứng | 10 |
| Gợi tranh luận | 10 |
| Liền mạch | 5 |
| Kỹ thuật | 5 |

Hạng S+ từ 96, S từ 91, A từ 80, B từ 70, C từ 60, D dưới 60. Không có hạn ngạch theo hạng. Điểm dựa trên các dấu hiệu đo được như từ ngữ, nhịp nói, thay đổi cảnh và chuyển động vùng mặt. Đây là công cụ so sánh ứng viên trong nguồn, không phải xác suất đạt một số lượt xem cụ thể.

## Phản hồi từ video đã đăng

Sao chép **metrics-template.csv** sang tên riêng trước khi điền. Dùng cùng kênh, ngách và tuổi bài khoảng bảy ngày. Điền hours, views, hold3_pct (giữ 3 giây), avg_view_pct (phần trăm xem trung bình), completion_pct (xem hết). Tỷ lệ là số từ 0 đến 100, phần trăm xem trung bình có thể vượt 100. Tệp phản hồi là tùy chọn. Mỗi dòng cần ít nhất 100 lượt xem và tuổi 168 ± 12 giờ. Từ 4 mẫu mỗi nhóm và 4 mẫu đối chứng, so sánh trung vị để điều chỉnh xếp hạng tối đa ±2 điểm cho kiểu mở và ±2 cho kiểu kết. Chỉ số được nhập thủ công, không tự đăng video hoặc truy cập tài khoản.
