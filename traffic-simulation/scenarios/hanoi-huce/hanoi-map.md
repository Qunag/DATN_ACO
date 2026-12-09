# Mạng SUMO quanh Đại học Xây dựng Hà Nội

Mạng đường lấy theo khu vực quanh cơ sở 55 Giải Phóng của Trường Đại học Xây dựng Hà Nội. Tâm tham chiếu là 21.003304°N, 105.843209°E. Phạm vi truy vấn kéo dài xấp xỉ 2 km về phía tây, đông và nam, và 2,5 km về phía bắc đến hướng nam hồ Hoàn Kiếm. Mạng có các trục Giải Phóng, Đại Cồ Việt, Trần Đại Nghĩa, Hàng Khay và Tràng Tiền. Ngã Tư Sở nằm ngoài vùng truy vấn. [Địa chỉ của trường](https://huce.edu.vn/lien-he) · [Vị trí cơ sở](https://tools.vietmap.vn/live/ban-do-3d/ha-noi/truong-dai-hoc-xay-dung-ha-noi-huce)

## Dữ liệu và chuyển đổi

Dữ liệu © OpenStreetMap contributors, theo giấy phép ODbL 1.0. Trích xuất ngày 07/12/2026 qua API OSM với vùng W105.8240, S20.9853, E105.8625, N21.0256 và chia ở kinh độ 105.84325, vĩ độ 21.00545. Tệp `hanoi.osm.xml.gz` gộp bốn ô theo ID và phiên bản, giữ 8.062 đối tượng đường (`way`), 27.227 nút thuộc các đường đó và 284 quan hệ hạn chế rẽ có đủ thành phần. Nguồn có 312 nút đường mang thẻ `highway=traffic_signals`. Một số đoạn giao biên vươn ra ngoài hình chữ nhật truy vấn. [Giấy phép OSM](https://www.openstreetmap.org/copyright) · [API truy vấn theo vùng](https://wiki.openstreetmap.org/wiki/API_v0.6#Retrieving_map_data_by_bounding_box:_GET_/api/0.6/map)

SUMO 1.27.1 nhập mạng theo `hanoi.netccfg` với nối các nút giao gần nhau, suy ra vị trí cụm đèn từ các điểm đèn OSM và giữ thành phần liên thông yếu lớn nhất cho ô tô con. Mạng cuối gồm 3.638 cạnh đường có hướng, 1.611 nút và 81 chương trình đèn tại 89 nút điều khiển. [Hướng dẫn nhập OSM của SUMO](https://sumo.dlr.de/docs/Networks/Import/OpenStreetMap.html)

## Rà soát đèn tín hiệu

Đối chiếu vị trí các nút đường trong bản SUMO ban đầu với thẻ đèn trên các nhánh OSM lân cận. Ba cụm sau có nút giao được nhập thành ưu tiên dù OSM đánh dấu đèn trên các nhánh. Cấu hình dùng `tls.set` cho bảy nút tại ba cụm và `tls.join` để điều phối những nút gần nhau trong cùng chương trình.

| Cụm giao | Nút đèn OSM để đối chiếu | Nút SUMO chuyển sang có đèn |
| --- | --- | --- |
| Kim Liên, Đại Cồ Việt–Giải Phóng–Xã Đàn–Lê Duẩn | [10108025389](https://www.openstreetmap.org/node/10108025389), [10108025390](https://www.openstreetmap.org/node/10108025390), [14074976845](https://www.openstreetmap.org/node/14074976845) | `cluster_14074976841_1755146742_1755146759_1755146784_#1more` |
| Ngã Tư Vọng, Giải Phóng–Trường Chinh | [6617377060](https://www.openstreetmap.org/node/6617377060), [6659152700](https://www.openstreetmap.org/node/6659152700), [7985603174](https://www.openstreetmap.org/node/7985603174), [10127776545](https://www.openstreetmap.org/node/10127776545) | `cluster_5689263056_8432307741`, `cluster_5689263057_5689263058` |
| Trần Đại Nghĩa–Đại La | [6658396763](https://www.openstreetmap.org/node/6658396763), [10189109722](https://www.openstreetmap.org/node/10189109722), [10189109729](https://www.openstreetmap.org/node/10189109729), [13508759480](https://www.openstreetmap.org/node/13508759480) | `5662889815`, `9878572066`, `9878572075`, `642960782` |

Các nút Lê Thanh Nghị–Trần Đại Nghĩa, Phương Mai–Giải Phóng và nút Ô Cầu Dền đã có chương trình đèn sau bước nhập ban đầu. Sau hiệu chỉnh, cả 1.035 chỉ số liên kết được đèn điều khiển đều có pha cho phép đi. SUMO sinh chu kỳ 90 giây cho ba cụm chỉnh tay. Vị trí đèn dựa trên OSM, còn thời lượng pha và độ lệch pha cần số đo hiện trường để hiệu chuẩn. Khi nhập mạng, SUMO cảnh báo về một số hạn chế rẽ có điều kiện, hình học nút giao và hai nút đèn không có kết nối điều khiển để tạo chương trình. Mô hình chỉ chạy ô tô con, với nhu cầu tổng hợp.

## Chạy và tái tạo

Trong thư mục kịch bản, mở bản đã dùng cho thực nghiệm với `sumo -c hanoi.sumocfg --seed 51` hoặc `sumo-gui -c hanoi.sumocfg --seed 51`. Tệp nhu cầu cố định có 1.500 chuyến, mỗi chuyến có ID, điểm đầu, điểm cuối, giờ xuất phát theo lịch và tuyến ban đầu. Các giờ xuất phát nằm trong khoảng 0–1.798,8 giây. Mô phỏng dừng ở 3.600 giây và tắt dịch chuyển do ùn tắc.

Lượt kiểm tra SUMO 1.27.1 với tuyến gốc và seed 51 nạp đủ 1.500 chuyến. Có 1.432 xe đến đích (95,47%), 66 xe còn trên mạng và 2 xe đang chờ vào mạng khi dừng. Thời gian di chuyển trung bình của các xe đến đích là 371,33 giây. SUMO ghi nhận 0 va chạm, 0 dịch chuyển và 1 lần phanh khẩn cấp.

Để tái tạo từ bản OSM đã lưu trên PowerShell, chạy từ thư mục kịch bản. Lệnh tạo bản dựng riêng để giữ nguyên dữ liệu đầu vào của bảng kết quả.

```powershell
netconvert -c hanoi.netccfg --output-file hanoi.rebuilt.net.xml.gz
python (Join-Path $env:SUMO_HOME 'tools/randomTrips.py') `
  --net-file hanoi.rebuilt.net.xml.gz --output-trip-file hanoi.rebuilt.trips.xml `
  --route-file hanoi.rebuilt.rou.xml --vehicle-class passenger --edge-permission passenger `
  --validate --begin 0 --end 1800 --period 1.2 --seed 51 --min-distance 700 --max-distance 3500 `
  --lanes --speed-exponent 1 --fringe-factor 5 --fringe-threshold 11.1 --threads 1
sumo -c hanoi.sumocfg --net-file hanoi.rebuilt.net.xml.gz --route-files hanoi.rebuilt.rou.xml --seed 51
```
