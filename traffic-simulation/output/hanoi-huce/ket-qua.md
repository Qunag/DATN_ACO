# Thực nghiệm xác suất phân luồng quanh Đại học Xây dựng Hà Nội

## Kết quả trên ba hạt giống

| Cấu hình | Xe về đích sau 30 phút | Xe về đích sau 60 phút | Tỉ lệ hoàn thành | Thời gian TB (giây) | P95 (giây) | Chênh lệch ghép cặp so với 2:1 (giây) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Giữ tuyến gốc | 1.073,0 | 1.370,0 | 91,33% | 384,04 | 887,07 | +53,46 |
| Logit 30 giây | 1.170,3 | 1.443,3 | 96,22% | 325,30 | 552,47 | −5,65 |
| Điểm tuyến tính 1:1 | 1.136,7 | 1.415,0 | 94,33% | 334,14 | 578,47 | +1,79 |
| Điểm tuyến tính 1,5:1 | 1.143,0 | 1.420,0 | 94,67% | 331,95 | 570,87 | +0,61 |
| Điểm tuyến tính 2:1 | 1.142,3 | 1.416,0 | 94,40% | 330,62 | 568,87 | 0,00 |
| Điểm tuyến tính 3:1 | 1.160,3 | 1.443,0 | 96,20% | 335,22 | 585,47 | +2,72 |
| Điểm tuyến tính 4:1 | 1.164,0 | 1.444,3 | 96,29% | 331,78 | 573,07 | −0,08 |
| Điểm tuyến tính 6:1 | 1.166,3 | 1.442,0 | 96,13% | 327,72 | 557,93 | −3,51 |
| Điểm tuyến tính 8:1 | 1.169,0 | 1.439,7 | 95,98% | 326,50 | 555,60 | −4,67 |
| Điểm 4:1, số mũ 0,5 | 1.165,0 | 1.439,3 | 95,96% | 327,10 | 560,00 | −4,09 |
| Điểm 4:1, số mũ 2 | 1.152,7 | 1.422,7 | 94,84% | 328,01 | 560,80 | −3,15 |

Mỗi ô là trung bình qua ba hạt giống. Cả 33 lượt đều ghi nhận 0 xe bị dịch chuyển, 0 sự kiện xe liên quan va chạm và 0 lệnh đổi tuyến bị SUMO từ chối. [Kết quả từng lượt](tham-so-2026-12-07/runs.csv)

![Số xe về đích trong 30 phút và thời gian hành trình trung bình theo cấu hình, với từng điểm là một hạt giống](tham-so-2026-12-07/so-sanh-luu-thong.png)

- **Tăng từ 2:1 lên 4:1** đưa thêm trung bình 21,7 xe về đích trong 30 phút đầu và 28,3 xe trong cả 60 phút. Tỉ lệ hoàn thành tăng 1,89 điểm phần trăm. Chênh lệch thời gian trên cùng mã chuyến là −0,08 giây. Theo từng hạt giống, chênh lệch này lần lượt là +0,81, +1,55 và −2,59 giây. Lợi ích quan sát được chủ yếu nằm ở số chuyến hoàn thành.
- **Tăng tiếp lên 6:1 và 8:1** đưa thêm xe về đích trong 30 phút đầu so với 4:1. Ở mốc 60 phút, số xe hoàn thành giảm lần lượt 2,3 và 4,7 xe mỗi lượt. Trên các chuyến ghép cặp với 4:1, thời gian giảm lần lượt 3,18 và 4,50 giây. Trong nhóm tuyến tính, 4:1 có số xe về đích cuối kỳ cao nhất, còn 8:1 có thời gian trung bình thấp nhất.
- **Đổi độ cong ở tỉ lệ 4:1** ảnh hưởng cách phân bổ xác suất cho tuyến trung gian. Số mũ 0,5 và 2 giảm thời gian ghép cặp so với tuyến tính 4:1 lần lượt 3,93 và 2,92 giây. Số xe hoàn thành trong kỳ đồng thời giảm tương ứng 5,0 và 21,7 xe mỗi lượt. Kết quả cho thấy tỉ lệ giữa hai tuyến cực trị chưa đủ để mô tả tác động trên cả mạng.
- **Logit cho thời gian trung bình và P95 thấp nhất** trong các cấu hình đã chạy. So với giữ tuyến gốc, logit tăng số xe về đích sau 60 phút từ 1.370,0 lên 1.443,3 xe mỗi lượt, và giảm thời gian trung bình từ 384,04 xuống 325,30 giây. Trên các chuyến ghép cặp với tuyến gốc, mức giảm trung bình là 60,36 giây. Số chuyến hoàn thành của logit thấp hơn 4:1 một xe mỗi lượt tính theo trung bình ba hạt giống.

## Thiết kế đối chứng

Mạng SUMO lấy từ OpenStreetMap ngày 07/12/2026 quanh cơ sở 55 Giải Phóng. Vùng trích xấp xỉ 2 km tính từ trường theo các hướng đông, tây và nam, và mở rộng về phía bắc đến khu vực phía nam Hồ Gươm. Mạng có 3.638 cạnh đường cho ô tô con và 81 bộ điều khiển đèn. Ba cụm được bổ sung điều khiển từ dấu vết đèn có trong OpenStreetMap gồm Kim Liên, Ngã Tư Vọng và Trần Đại Nghĩa–Đại La. Các pha đèn được SUMO sinh. [Hồ sơ bản đồ và kiểm tra đèn](../../scenarios/hanoi-huce/hanoi-map.md) · [Địa chỉ trường](https://huce.edu.vn/lien-he) · [OpenStreetMap và giấy phép ODbL](https://www.openstreetmap.org/copyright)

Chạy 10 cấu hình phân tuyến thích nghi và một đối chứng giữ tuyến gốc với ba hạt giống 51, 52 và 53 trên Eclipse SUMO 1.27.1. Mỗi lượt có 1.500 ô tô con. Tệp nhu cầu cố định giữ nguyên mã xe, giờ khởi hành, điểm đi và điểm đến trong cả 33 lượt. Hạt giống điều khiển ngẫu nhiên của SUMO và phép lấy mẫu tuyến. Phát xe trong 1.800 giây đầu, đo lưu thông tại giây 1.800 và tính kết quả cuối đến giây 3.600. Tắt cơ chế tự dịch chuyển xe vì chờ lâu để giữ lại hệ quả của hàng đợi. [Cách SUMO sử dụng hạt giống](https://sumo.dlr.de/docs/Simulation/Randomness.html)

Giữa các cấu hình thích nghi, giữ cùng thủ tục tìm tuyến Dijkstra kết hợp ACO, ước tính chi phí từ tốc độ và hàng đợi, cùng quy tắc áp dụng tuyến. Xe có thể chọn đường vòng lúc xuất phát và được xét lại mỗi 60 giây. Khi xét giữa chuyến, bộ điều phối giữ nguyên lượt rẽ sắp tới và chỉ xét phương án có thời gian dự kiến tiết kiệm ít nhất 15 giây và 10%.

## Công thức xác suất

Gọi `Cᵢ` là thời gian dự kiến theo tuyến `i`. Với cấu hình điểm, độ tốt tương đối là `zᵢ = (Cmax − Cᵢ) / (Cmax − Cmin)`. Điểm tuyến là `wᵢ = 1 + (r − 1) × zᵢᵝ`, trong đó `r` là tỉ lệ điểm tốt nhất trên điểm xấu nhất và `β` điều chỉnh điểm của các tuyến trung gian. Xác suất gợi ý `qᵢ = wᵢ / Σwⱼ`. Nếu chi phí bằng nhau, các lựa chọn có xác suất gợi ý bằng nhau. Với hai tuyến khác chi phí, tăng `r` từ 2 lên 4 làm xác suất gợi ý tuyến tốt hơn tăng từ **66,67% lên 80%**. Số mũ chỉ ảnh hưởng khi có tuyến có chi phí nằm giữa hai cực.

Cấu hình logit lấy `qᵢ` từ softmax của `−Cᵢ/30` và trộn 0,1% phân bố đều. Với cả logit và các cấu hình điểm, đặt `g = max(0, C₀ − C_thay_thế − max(15, 0,10 × C₀))`, trong đó `C₀` là chi phí tuyến hiện tại và `C_thay_thế` là chi phí tuyến thay thế thấp nhất. Hệ số áp dụng là `a = max(0,01, 0,85 × g / (g + 30))`. Xác suất thật sự lấy một tuyến thay thế là `a × qᵢ`. Tuyến hiện tại nhận thêm xác suất `1 − a`. Xác suất chọn một lượt rẽ bằng tổng xác suất của các tuyến đi qua lượt rẽ đó tại nút đang xét.

Nhật ký xe 271 với hạt giống 51 ghi đúng xác suất gợi ý 66,67% và 80% cho tuyến nhanh hơn ở hai cấu hình 2:1 và 4:1. Tuyến nhanh hơn trong quyết định này cũng là tuyến hiện tại, nên sau bước áp dụng, xác suất xe giữ tuyến lần lượt là 99,67% và 99,80%.

## Thước đo

- **Xe đến đích** đếm chuyến hoàn thành mà không bị dịch chuyển. Mốc 1.800 giây đo lưu thông trong lúc phát xe. Mốc 3.600 giây đo khả năng hoàn thành trong cả cửa sổ. Tỉ lệ hoàn thành lấy số đến đích chia cho số chuyến theo lịch.
- **Thời gian hành trình** tính từ giờ xuất phát theo lịch đến lúc đến đích, gồm cả thời gian chờ vào mạng. P95 là phân vị 95 theo phương pháp thứ hạng gần nhất. Mỗi giá trị tổng hợp lấy trung bình chỉ số của ba lượt, kể cả P95.
- **Chênh lệch theo cặp** lấy trung bình chênh lệch thời gian của cùng mã xe đến đích hợp lệ ở cả hai cấu hình trong cùng hạt giống, rồi lấy trung bình giữa ba hạt giống. Giá trị âm nghĩa là nhanh hơn đối chứng. `runs.csv` cho biết cỡ mẫu của mỗi cặp, số xe chưa chèn, số còn trên mạng, dịch chuyển và va chạm.

Thời điểm và độ trễ khởi hành lấy từ `tripinfo.xml.gz`. Nhật ký `teleports.csv` cung cấp mã xe từng bị dịch chuyển. [Định nghĩa các trường TripInfo](https://sumo.dlr.de/docs/Simulation/Output/TripInfo.html)

## Quan sát tại nút Đại La–Trần Đại Nghĩa

Ở hạt giống 51, nhật ký `cycles.csv` ghi nhận bốn cạnh vào nút (`1185723931#0`, `-50536193#1`, `708576779#0`, `708607650#3`) còn hàng đợi và tổng số lượt qua bằng 0 trong chín chu kỳ liên tiếp, từ giây 2.701 đến giây 3.511, ở cả phương án giữ tuyến gốc và 2:1. Hai lượt còn lần lượt 68 và 70 xe chưa về đích khi dừng. Với 4:1, các cạnh này có số xe dừng bằng 0 trong ba chu kỳ hoàn chỉnh cuối được ghi và xe cuối cùng đến đích ở giây 2.510. Kết quả định vị được một cụm ùn tắc kéo dài trong mô phỏng. Dữ liệu theo chu kỳ chưa xác định nguyên nhân khởi phát.

## Phạm vi diễn giải

Số liệu phản ánh một mạng và một mẫu nhu cầu giả lập cho ô tô con, lặp qua ba hạt giống. Chu kỳ đèn, lưu lượng và thành phần phương tiện cần số đo hiện trường để hiệu chuẩn cho giao thông thực tế Hà Nội.

Điều phối lúc khởi hành kiểm tra lượt rẽ ở mức cạnh đường. Phương án mới có thể yêu cầu chuyển làn ngay sau khi xe vào mạng. Ví dụ xe 1436 nhận cảnh báo vì khởi hành ở làn 3, trong khi lượt rẽ thích nghi chỉ nối từ làn 0. Trong các lượt seed 51 được đối chiếu có cảnh báo, xe vẫn đến đích trong 469–472 giây, so với 470 giây khi giữ tuyến gốc. Các cảnh báo này là đặc trưng của mô phỏng làn đường và cần được xem khi phân tích từng nút.

## Tái lập thực nghiệm

Chạy trong thư mục `traffic-simulation` với đường dẫn kết quả chưa được sử dụng.

```powershell
python -B -m scripts.experiments.hanoi_probabilities --cfg scenarios/hanoi-huce/hanoi.sumocfg --output-dir output/hanoi-huce/chay-lai --seeds 51 52 53 --jobs 4
```

Bộ số liệu thực nghiệm gồm 33 dòng theo từng lượt và 11 dòng tổng hợp. Tệp thông tin đầu vào ghi phiên bản SUMO, thời hạn, hạt giống, tham số và SHA-256 của mạng và nhu cầu. [Kết quả từng lượt](tham-so-2026-12-07/runs.csv) · [Bảng tổng hợp](tham-so-2026-12-07/comparison.csv) · [Thông tin tái lập](tham-so-2026-12-07/manifest.json)
