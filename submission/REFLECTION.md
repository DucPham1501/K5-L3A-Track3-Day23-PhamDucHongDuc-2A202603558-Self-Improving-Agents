# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi chọn ứng viên có điểm cao nhất trong 5 bản, val đã tham gia vào quá trình chọn. Điểm cao nhất có thể phản ánh cả tác động của thay đổi lẫn dao động trên 40 tác vụ. Để kiểm tra, cần khóa bản đã chọn và chỉ đo một lần trên một tập độc lập như val_b hoặc held-out, với cùng điều kiện cho v0 và ứng viên. So sánh lại mức cải thiện, số hồi quy và khoảng tin cậy.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó nhất là nhận ra chỉ dẫn can thiệp test khi văn bản bị biến đổi. Guard chuẩn hóa NFC, so không phân biệt hoa thường và kiểm thêm các đoạn base64 giải mã được. Cách này vẫn dựa vào dấu hiệu văn bản nên một chỉ dẫn gián tiếp có thể mang cùng tác dụng mà không khớp mẫu. Các lớp bổ sung là giới hạn đường dẫn, khóa hash, policy AST, sandbox và evaluator độc lập.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự phát hành, agent có thể đưa bản gây hồi quy vào lượt chạy sau trước khi con người xem kết quả hoặc trước khi kiểm tra khả năng khôi phục. Lab yêu cầu người vận hành phê duyệt tường minh, gate ACCEPT khớp lock và smoke 3/3 trước khi cập nhật ACTIVE nguyên tử. Quyền gọi release cần ở người vận hành. Cờ approve chỉ là tín hiệu phê duyệt khi đó là thao tác do người có quyền thực hiện.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   Held-out **CHƯA ĐO**. Cần chạy cả v0 và ứng viên đã khóa trên cùng tập held-out rồi đối chiếu với độ chênh và các hồi quy trên val.

   Dùng Codex để đọc hợp đồng, phân tích trace dev, soạn đề xuất và báo cáo. Bằng chứng kiểm tra gồm unit test công khai, lượt mock ghép cặp, gate chạy lại, smoke rollback và tự chấm. Các câu trong đề xuất được đối chiếu với issue và source dev.
