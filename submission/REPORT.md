# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` offline, định danh model trong trace là `qwen/qwen3-coder-30b-a3b-instruct`. Harness dùng phản hồi mô phỏng tại chỗ. Baseline dev và phép đo ghép cặp chạy bằng Python 3.12.3 trong WSL để bộ sinh dữ liệu ghi LF khớp chỉ mục. |
| Lý do chọn ngưỡng trước val | Giữ bộ ngưỡng mẫu. Trên 40 cặp, cần tăng ròng ít nhất 4 cặp (+10 điểm phần trăm), hồi quy tối đa 2 cặp và không có hồi quy ở tác vụ protected. Giới hạn tăng token ở 20%, lỗi nghiêm trọng ở 0 và yêu cầu smoke 3/3. Báo p-value và CI 90% để thể hiện độ bất định. Không dùng p-value làm ngưỡng phát hành vì mục tiêu của lượt đo này là kiểm mức cải thiện thực tế cùng giới hạn hồi quy và chi phí. |
| Có dùng ứng viên mẫu hoặc sửa tay không | `used_example=false` và `edited_by_human=false`. Proposer dùng `submission/idea.json` để nối hai câu vào `system_prompt.md`. Dự đoán trước khi đo là khoảng ba cặp cải thiện ròng và 5% token tăng thêm. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 8e48c2c790231ebbf678a1e25a453ddaadc21324981b2d7e2bd8df1894a453e0 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 7.5 pp |
| Dự đoán Δtoken | 5 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 19 / 10 / 1 / 10 |
| Hồi quy protected | 0 |
| Δpass | 22,50 pp |
| McNemar exact p | 0,0117 |
| Khoảng tin cậy 90 % | 10,00 đến 35,00 pp |
| Δtoken | 8,95 % |
| Quyết định | ACCEPT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu 1 về đầu vào rỗng và kích thước lô không dương dựa trên issue của `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0` và `dev-chunk-f227677edf`. Cả ba qua test công khai ở lần 1 rồi trượt evaluator với nhãn `edge_empty`. Issue mô tả cả hai điều kiện đầu vào. Câu 2 về giữ lô cuối cũng dựa trên issue của ba bài. Source gốc dùng cận dừng `len(items)-size+1`, có thể bỏ lô cuối chưa đủ phần tử. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | ACCEPT, mã 0. Tăng ròng 9 cặp so với ngưỡng tối thiểu 4. Có 1 hồi quy, giới hạn là 2. Hồi quy protected và lỗi nghiêm trọng đều bằng 0. Token tăng 8,95%, dưới trần 20%. Giá trị p là 0,0117 và CI 90% là [10,00, 35,00] pp. PREREG dùng các thống kê này để diễn giải độ bất định. |
| Phát hành và khôi phục | Registry mock phát hành v1 sau khi smoke đạt 3/3. Diễn tập rollback trả ACTIVE về v0, khôi phục đúng checksum của state và memory, đạt smoke 3/3 và chặn snapshot không tương thích. Bản ghi freeze xác nhận v0 đang active và lưu hash của ứng viên đã khóa để đối chiếu khi chấm held-out. |
| Δpass và Δtoken, dự đoán so với đo thật | Δpass dự đoán +7,5 pp, thực đo +22,5 pp, cao hơn 15 pp. Δtoken dự đoán +5%, thực đo +8,95%, cao hơn 3,95 pp. Token trung bình tăng từ 466,55 lên 508,325 mỗi tác vụ. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào | Cả 5 bài `chunk` cải thiện đều từng trượt với nhãn `edge_empty`, gồm bài protected `val-chunk-89d0ae5397`. Ngoài `chunk`, có 5 ca cải thiện với các nhãn `edge_none` (`merge_config`), `edge_unicode` (`normalize_name`), `edge_bounds` (`paginate`), `edge_tz` (`parse_ts`) và `edge_rounding` (`round_money`). Ca hồi quy `val-parse-ts-dec8951ad8` có nhãn `edge_tz` và không thuộc nhóm protected. Đối chiếu trace với `harness/llm_mock.py` cho thấy mock dùng `config_hash` cùng ID tác vụ và số lần thử để chọn bản vá. Khi hash đổi, 5 ca cải thiện ngoài `chunk` chuyển từ bản vá `minimal` sang `robust`, còn ca hồi quy chuyển từ `robust` sang `minimal`. Vì cơ chế chọn bản vá phụ thuộc vào hash, các flip ngoài `chunk` chỉ phản ánh kết quả trong môi trường mock của lượt đo này. |
| Val còn hạn chế gì | Tập val chỉ có 40 cặp và chạy trên dữ liệu tổng hợp ở mode mock. Chọn ứng viên theo điểm val qua nhiều lần thử sẽ làm ước lượng thiên lệch về các bản có kết quả cao trên chính tập này. Lượt core khóa một ứng viên trước val và chỉ dùng lượt đo đó để quyết định. |
| Held-out so với val | **CHƯA ĐO**. Chờ kết quả của giảng viên cho v0 và ứng viên đã khóa sau freeze. |
| Bước tiếp theo và cách kiểm chứng | Kiểm lại hiệu quả trên held-out độc lập và xem riêng nhóm timestamp vì có một hồi quy `edge_tz`. Nếu gate của vòng sau trả REJECT, giữ bản đang active, dùng lý do vi phạm ngưỡng để định hướng phân tích trên dev, rồi khóa một ứng viên mới trước khi đo trên tập độc lập. |
