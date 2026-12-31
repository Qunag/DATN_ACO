# Học và bảo vệ đồ án điều hướng giao thông bằng ACO

> Tài liệu này được viết như một buổi kèm học. Hãy đọc từng phần, tự làm ví dụ rồi tập giải thích thành lời. Mục tiêu không phải học thuộc ký hiệu mà là hiểu **dữ liệu nào đi vào công thức, công thức tạo ra quyết định gì, code ở đâu và kết quả chứng minh được đến mức nào**.

## 0. Trước hết: chốt câu chuyện của đồ án

Dự án có nhiều giai đoạn và nhiều biến thể. Khi bảo vệ, hãy chọn một phiên bản làm **phương pháp chính**, rồi nói rõ các phiên bản còn lại là đối chứng, thử nghiệm trước đó hay phần mở rộng.

| Phần dự án | Ý nghĩa | Nơi xem |
|---|---|---|
| Ngã tư và lưới 3×3 | Thu thập dữ liệu TraCI, thử ACO và đối chứng trên mạng nhỏ | `traffic-simulation/scripts/core/aco.py`, `routing.py`, Báo cáo 2–3 |
| Chi phí động/BPR | Biến trạng thái giao thông thành chi phí cạnh | `traffic-simulation/scripts/core/aco.py` |
| Điều phối OSM và B6 | Sinh tuyến ứng viên, tính chi phí, phân bổ xe và xét lại tuyến | `traffic-simulation/scripts/osm/fleet.py` |
| Thực nghiệm Hà Nội/Bologna | Đo kết quả trên mạng và nhu cầu khác nhau | Bài báo, `traffic-simulation/output/` |
| Flutter | Cấu hình, chạy và quan sát mô phỏng | `ACO-app/lib/` |

**Không trộn công thức của các biến thể.** Bài báo mô tả ACO tạo tuyến ứng viên rồi Logit/B6 phân bổ xe. `core/aco.py` còn có ACO traffic-aware với chi phí chuẩn hóa và BPR. Đây là những cách tiếp cận khác nhau, không phải một thuật toán duy nhất.

## 1. Bức tranh tổng thể

Mạng đường là đồ thị có hướng ($G=(V,E)$): (V) là các nút/trạng thái đường, (E) là đoạn đường hoặc lượt rẽ hợp lệ. Một tuyến (r) là chuỗi cạnh từ điểm đầu đến điểm cuối.

```text
SUMO mô phỏng xe và đèn
        ↓ TraCI
Đọc tốc độ, hàng đợi, số xe, thời gian chờ
        ↓
Cập nhật chi phí cạnh/lượt rẽ
        ↓
ACO tạo tuyến ứng viên; Logit/B6 phân bổ xe
        ↓ TraCI
Xe nhận tuyến mới, SUMO tiếp tục mô phỏng
        ↓
Ghi TripInfo, quyết định, đổi tuyến và kết quả
```

**Câu trả lời ngắn khi bảo vệ:** “SUMO tạo trạng thái giao thông động. Bộ điều phối dùng dữ liệu đó để ước lượng chi phí tuyến, tạo lựa chọn bằng ACO và phân bổ xe theo xác suất. SUMO mô phỏng tác động của quyết định lên toàn mạng.”

## 2. Ký hiệu và đơn vị phải nắm

| Ký hiệu | Ý nghĩa | Đơn vị thường dùng |
|---|---|---|
| $L_e,D_{ij}$ | Chiều dài đoạn/cạnh | m |
| $v_e,\bar v_e$ | Tốc độ quan sát/làm trơn | m/s |
| $T_e,C_r$ | Thời gian đoạn/chi phí tuyến | s |
| $q_e,N_{ab}$ | Xe dừng, xe đã gán hoặc xe sắp đến | xe |
| $h_{ab}$ | Headway phục vụ lượt rẽ | s/xe |
| $\mu_a$ | Lưu lượng thoát/năng lực phục vụ | xe/s |
| $\tau_{ij}$ | Pheromone trên cạnh | không thứ nguyên trong mô hình |
| $\eta_{ij}$ | Heuristic, thường nghịch đảo chi phí | phụ thuộc cách định nghĩa |
| $\rho$ | Tỷ lệ bay hơi pheromone | không thứ nguyên, thường trong (0,1) |

Tự hỏi với mỗi công thức: **hai đại lượng đang cộng có cùng đơn vị không?** Nếu không, cần chuẩn hóa hoặc kiểm tra lại cách viết.

## 3. Chi phí đường: từ trạng thái SUMO đến số giây

### 3.1. Chi phí tuyến

Dạng khái quát của chi phí tuyến là:

$$
C_r(t)=\sum_{e\in r}T_e(t).
$$

Trong đó $T_e$ phụ thuộc chiều dài và tốc độ hiệu dụng; phiên bản dự báo còn tính xe sắp đến. Thuật toán tìm theo **thời gian dự kiến**, không chỉ theo mét.

Ví dụ tuyến A có ba đoạn:

| Đoạn | Dài | Tốc độ hiệu dụng | Thời gian xấp xỉ |
|---|---:|---:|---:|
| 1 | 300 m | 10 m/s | 30 s |
| 2 | 200 m | 5 m/s | 40 s |
| 3 | 500 m | 10 m/s | 50 s |

Tổng khoảng 120 giây, chưa tính hàng chờ và lượt rẽ. Tuyến B dài hơn nhưng chạy nhanh hơn vẫn có thể rẻ hơn.

### 3.2. Tính xe sắp đến

Bài báo cộng ảnh hưởng của xe đã được gán lên tuyến có thể dùng chung đoạn đường. $n_{r,t}$ là số xe dự kiến đến gần thời điểm xe đang xét. Nếu nhiều xe cùng nhận một tuyến, chi phí tuyến đó tăng, giúp hạn chế dồn toàn bộ xe vào nhánh hiện nhanh nhất.

Khi bảo vệ, nói rõ: xe nào được đếm, cửa sổ dự báo dài bao lâu, thời điểm đến được tính thế nào, và cách tránh đếm hai lần xe đã xuất hiện trong số liệu giao thông.

### 3.3. Chi phí chuẩn hóa trong ACO lõi cũ

Một biến thể trong `core/aco.py` tính chi phí cạnh:

$$
C_{ij}=0.2D_{norm}+0.3T_{norm}+0.3Q_{norm}+0.2W_{norm},
$$

với:

$$
D_{norm}=\min(D/500,1),\quad T_{norm}=\min(T/120,1),
Q_{norm}=\min(Q/50,1),\quad W_{norm}=\min(W/300,1).
$$

Ví dụ $D=250$ m, $T=60$ s, $Q=25$ xe, $W=150$ s thì mỗi thành phần chuẩn hóa bằng 0,5, nên $C=0,5$. Trọng số cộng thành 1.

**Đây là biến thể của `core/aco.py`, không tự động là hàm chi phí của B6 trong bài báo.** Chỉ trình bày nó như phương pháp chính nếu kết quả bảo vệ thực sự được tạo bằng biến thể này.

### 3.4. BPR là một biến thể riêng

Code còn có mô hình BPR:

$$
T_{BPR}=T_{free}(1+0.15s^4),\qquad
s=\min(N/C_{max},2.5).
$$

$T_{free}$ là thời gian tự do, (N) là số xe và $C_{max}$ là năng lực thiết kế. Code tiếp tục chuẩn hóa và kết hợp các đại lượng khác. Hãy xác định BPR có thật sự được dùng trong lượt thực nghiệm bạn báo cáo hay chỉ là chế độ thử nghiệm.

## 4. ACO: hiểu từng bước

### 4.1. Heuristic và trọng số chọn cạnh

Trong phiên bản nhiều thành phần của bài báo:

$$
\eta_{ij}=\frac{1}{c_{ij}+\varepsilon},\qquad
\delta_j=\frac{1}{d_{jg}+1}.
$$

$c_{ij}$ là chi phí chuyển tiếp (giây), $d_{jg}$ là khoảng cách đến đích (m), còn $\varepsilon$ tránh chia cho 0.

Trọng số chuyển tiếp:

$$
W_{ij}=\tau_{ij}^{\alpha}\eta_{ij}^{\beta}\delta_j^{\gamma}b_j.
$$

Nếu các yếu tố khác bằng nhau, cạnh rẻ hơn và gần đích hơn thường có trọng số lớn hơn. $b_j$ điều chỉnh theo độ phân nhánh.

### 4.2. Xác suất chọn cạnh

$$
p_{ij}^{(k)}=\frac{W_{ij}}{\sum_{u\in A_i^{(k)}}W_{iu}}.
$$

Ví dụ đơn giản: hai cạnh có cùng $\delta$ và (b), $\alpha=1,\beta=3$. Cạnh 1 có $\tau_1=2,c_1=30$ giây; cạnh 2 có $\tau_2=1,c_2=45$ giây. Bỏ qua $\varepsilon$:

$$
\frac{W_1}{W_2}=\frac{2(1/30)^3}{(1/45)^3}=6.75,
\qquad p_1=\frac{6.75}{7.75}\approx0.871.
$$

Kiến chọn cạnh 1 với xác suất khoảng 87,1%, không phải chắc chắn 100%. Đây là sự cân bằng giữa khai thác cạnh tốt và thử lựa chọn khác.

### 4.3. Bay hơi và tăng cường pheromone

$$
\tau_{ij}^{\ell+1}=
\max((1-\rho)\tau_{ij}^{\ell},10^{-6})
+\sum_{k\in S_{ij}^{\ell}}\frac{Q}{C_k}.
$$

- Bay hơi làm giảm ảnh hưởng của kinh nghiệm cũ.
- Kiến có tuyến chi phí thấp đóng góp nhiều pheromone qua $Q/C_k$.
- ($S_{ij}^{\ell}$) là các kiến hoàn tất tuyến qua cạnh $i\to j$ ở vòng $\ell$.
- Sàn $10^{-6}$ tránh pheromone biến mất hoàn toàn.

Bài báo nêu $\alpha=1,\beta=3,\gamma=2,\rho=0.1,Q=100$, bốn kiến và ba vòng tìm cho mỗi lượt ACO đô thị. Lưới 3×3 có cấu hình thí nghiệm riêng. Khi bảo vệ, nêu đúng cấu hình của kết quả đang trình bày.

## 5. Logit và B6: từ tuyến ứng viên đến quyết định xe

ACO **tạo tuyến ứng viên**; nó không tự quyết định mọi xe phải đi theo tuyến tốt nhất. Bộ phân bổ dùng chi phí để tạo xác suất.

### 5.1. Phân phối Logit

$$
q_i=\frac{\exp((C_{min}-C_i)/\theta)}
{\sum_j\exp((C_{min}-C_j)/\theta)}.
$$

Trừ $C_{min}$ giúp phép tính mũ ổn định. Bài báo dùng $\theta=30$ giây. Code thêm một lượng xác suất đều nhỏ:

$$
p_i^{rec}=0.999q_i+\frac{0.001}{m}.
$$

Phần 0,1% bảo đảm mọi tuyến vẫn có xác suất khác 0.

### 5.2. Xác suất áp dụng gợi ý B6

Gọi $C_0$ là chi phí tuyến hiện tại, $C^*$ là tuyến thay thế tốt nhất:

$$
G=\max(0,C_0-C^*-\max(15,0.10C_0)),
A=\max\left(0.01,\frac{0.85G}{G+30}\right),
P_i=A p_i^{rec}+(1-A)\mathbf{1}_{i=0}.
$$

$\mathbf{1}_{i=0}$ bằng 1 với tuyến hiện tại. Vì vậy xe vẫn có thể giữ tuyến cũ ngay cả khi có tuyến thay thế.

#### Ví dụ tính tay

Tuyến hiện tại tốn 700 giây; tuyến thay thế tốt nhất tốn 600 giây.

1. Ngưỡng lợi ích (=\max(15,70)=70) giây.
2. Lợi ích sau ngưỡng $G=700-600-70=30$ giây.
3. Mức áp dụng (A=0.85\times30/(30+30)=0.425).
4. Với hai tuyến và $\theta=30$, Logit cho tuyến thay thế khoảng 0.952, tuyến cũ khoảng 0.048. Sau lớp đều 0,1%, gần như giữ nguyên hai giá trị này.
5. Xác suất đổi tuyến $\approx0.425\times0.952=0.405$, tức khoảng **40,5%**.

Đây là ví dụ hữu ích cho câu hỏi: “Tuyến thay thế nhanh hơn, tại sao không chuyển toàn bộ xe sang đó?” Vì mục tiêu là giảm tổng thời gian toàn mạng; phân bổ xác suất giúp tránh dồn xe cùng lúc vào một nhánh.

### 5.3. Phép thử chia nhánh 3×3

Với hai nhánh C và E, bài báo dùng dạng Logistic:

$$
P_C=\frac{1}{1+\exp((C_C-C_E)/30)},\qquad P_E=1-P_C.
$$

Nếu C tốn 400 giây, E tốn 430 giây thì $P_C=1/(1+e^{-1})\approx0.731$, $P_E\approx0.269$. Quy tắc chọn nhanh nhất đưa 100% xe qua C; quy tắc xác suất phân một phần xe sang E.

## 6. Hàng đợi, đèn tín hiệu và tải dự kiến

Bài báo dùng hàng đợi và lưu lượng thoát để ước lượng phần chậm trễ mà tốc độ tức thời chưa thể hiện đầy đủ.

### 6.1. Thời gian thông thoáng

$$
T_b^0=\min_{\lambda\in L_b}
\frac{L_\lambda}{\max(0.1,\min(v_\lambda,v_{xe}))}.
$$

$L_b$ là các làn xe được phép đi; $v_{xe}$ giới hạn tốc độ loại xe đang mô phỏng.

### 6.2. Độ trễ quan sát và làm trơn

Tốc độ giảm làm thời gian đi tăng. Bài báo tính một mẫu trễ ($\delta_a(t)$), giới hạn nó theo ngưỡng 180 giây và ước lượng giải tỏa hàng đợi $q_a/\mu_a$, sau đó làm trơn:

$$
D_a(t)=D_a(t-\Delta t)+
\left(1-e^{-\Delta t/60}\right)(\delta_a(t)-D_a(t-\Delta t)).
$$

($D_a(t)$) là độ trễ đã làm trơn; 60 giây là hằng số trong thiết lập bài báo. Làm trơn tránh chi phí nhảy do một mẫu bất thường, nhưng làm phản ứng chậm hơn khi sự cố mới xuất hiện.

### 6.3. Năng lực phục vụ và chi phí lượt rẽ

$\mu_a$ là lưu lượng thoát ước lượng theo chu kỳ đèn, tính bằng xe/giây. $h_{ab}$ là headway của lượt rẽ, tính bằng giây/xe. Chi phí lượt rẽ có dạng:

$$
c_{ab}(t)=T_b^0+w_{ab}+
\max(D_a(t),N_{ab}(t)h_{ab}-0.8H),
$$

với $w_{ab}$ là thời gian chờ cơ sở, $N_{ab}$ là tải đã gán và $H=120$ giây là cửa sổ giữ đặt chỗ. Chi phí tuyến bằng thời gian đoạn đầu cộng chi phí các lượt rẽ tiếp theo.

Phép `max` dùng độ trễ quan sát hoặc tải dự báo, tùy cái nào lớn hơn; tránh cộng chồng hai ước lượng có thể mô tả cùng một hàng đợi. Tham số khởi tạo năng lực/thời gian chờ là giả định mô phỏng, không phải mặc nhiên là số đo ngoài thực địa.

## 7. Công thức khác trong repository: học để phân biệt

### Pheromone thích nghi

Trong `core/aco.py` có tùy chọn:

$$
\rho(t)=\rho_{max}-\frac{t}{T}(\rho_{max}-\rho_{min}).
$$

Đây là một biến thể; bài báo chính dùng $\rho=0.1$. Code còn có chế độ bay hơi theo mật độ, trong đó $\rho_{ij}$ tăng khi cạnh bão hòa. Không trình bày chúng như công thức đã dùng trong mọi thí nghiệm.

### Chấm điểm tuyến theo ratio/exponent

`fleet.py` có `RouteScoring(ratio, exponent)`, một cách phân bổ tuyến khác với Logit/B6. Hãy kiểm tra cấu hình thực nghiệm có bật nó không trước khi đưa vào phương pháp chính.

### Dijkstra và A*

- Dijkstra tối ưu tổng trọng số không âm đã chọn; trạng thái giao thông chỉ có tác dụng nếu trọng số được cập nhật.
- Dijkstra tĩnh dùng khoảng cách; Dijkstra theo thời gian dùng thời gian đi; Dijkstra động dùng nhiều thành phần.
- A* dùng (f(n)=g(n)+h(n)), trong đó (h(n)) ước lượng chi phí còn lại. Điều kiện heuristic phù hợp quyết định khả năng bảo đảm tối ưu.

Đây là các đối chứng, không phải phần cập nhật pheromone của ACO.

## 8. SUMO, sự cố và tái định tuyến

Phân biệt mô hình với cơ chế chạy:

- ACO, chi phí tuyến, Logit/B6 và dự báo tải là mô hình/công thức.
- TraCI `simulationStep()`, đọc trạng thái và `setRoute()` là cơ chế kết nối.
- Sự cố giảm tốc theo mức/thời lượng là kịch bản kiểm thử.
- Flutter gửi cấu hình và hiển thị; nó không quyết định thuật toán tối ưu.

Trong B6, hệ thống giữ lượt rẽ kế tiếp và các điểm bắt buộc, tạo tối đa ba tuyến thay thế hợp lệ, bỏ qua xe đang trong nút hoặc bị ràng buộc, rồi xét lại theo chu kỳ 60 giây. Phân biệt **đổi tuyến lúc xuất phát** với **xét lại tuyến khi xe đang chạy**.

## 9. Đánh giá kết quả: tự tính được

Thời gian chuyến trong bài báo:

$$
T_i=arrival_i-depart_i+departDelay_i.
$$

Tổng thời gian $TT=\sum_i T_i$, trung bình $ATT=TT/N$. Mức cải thiện:

$$
\text{Improvement (\%)} =\frac{TT_{baseline}-TT_{method}}{TT_{baseline}}\times100.
$$

Baseline 100.000 giây, phương pháp 94.000 giây thì cải thiện 6%. Nếu phương pháp mất 106.000 giây thì kết quả là $-6\%$, tức xấu hơn 6%.

P95 là phân vị 95 sau khi sắp xếp thời gian chuyến. Nó cho biết phần lớn chuyến hoàn tất dưới mức nào và giúp phát hiện một nhóm xe bị chậm nặng dù trung bình tốt.

So sánh phải giữ cùng mạng, nhu cầu, lịch sự cố và seed. Báo cáo xe đến đích, teleport và chuyến chưa hoàn tất; chỉ tính xe đến đích có thể bỏ qua các xe bị ảnh hưởng nặng.

## 10. Câu hỏi hội đồng thường hỏi

### “Tại sao dùng ACO thay Dijkstra?”

“Dijkstra là đối chứng mạnh với một bộ trọng số không âm cố định. ACO tạo nhiều tuyến ứng viên trong môi trường có chi phí đổi theo trạng thái. Phân bổ xác suất giúp tránh dồn xe. Đồ án không khẳng định ACO luôn tốt hơn Dijkstra; kết quả phụ thuộc tải, chi phí và quy tắc phân bổ.”

### “ACO bảo đảm tối ưu toàn cục không?”

Không. ACO là metaheuristic; nó tìm nghiệm tốt qua lấy mẫu và cập nhật pheromone, nhưng không bảo đảm tối ưu toàn cục trong số vòng hữu hạn.

### “Tại sao không chọn tuyến nhanh nhất cho tất cả xe?”

Vì tuyến nhanh nhất cho một xe có thể trở nên chậm khi nhiều xe cùng đi vào đó. Logit/B6 chia xác suất và tính tải dự kiến để giảm dồn xe.

### “B6 quyết định đổi tuyến ra sao?”

“B6 tính lợi ích sau ngưỡng, chuyển lợi ích thành mức áp dụng (A), rồi trộn phân phối tuyến đề xuất với xác suất giữ tuyến hiện tại.” Sau đó dùng ví dụ mục 5 để minh họa.

### “Tại sao hiệu quả đổi dấu khi tải cao?”

Các tuyến thay thế có thể hội tụ vào nút gần bão hòa; mô hình tải dự báo có thể chưa phản ánh đủ hàng đợi hoặc làm một nhóm xe chịu chậm trễ lớn. Vì vậy phải xem cả tổng thời gian, P95, teleport và nhiều seed.

### “Đã chứng minh hiệu quả ngoài đời chưa?”

Chưa. Đây là kết quả SUMO theo mạng, nhu cầu, tín hiệu và hành vi mô phỏng. Muốn suy rộng cần hiệu chuẩn dữ liệu thực, đo tỷ lệ tài xế làm theo gợi ý và thử nhiều ngày/mức tải.

### “Tham số chọn bằng cách nào?”

Nói rõ tham số lấy từ code/tài liệu, tham số chọn qua thử nghiệm và tham số hiệu chuẩn. Nếu chưa làm phân tích độ nhạy, không khẳng định bộ tham số tối ưu.

## 11. Việc cần rà soát trước bảo vệ

1. Lập bảng cấu hình cho từng thí nghiệm: mạng, số xe, seed, sự cố, số kiến/vòng, $\alpha,\beta,\gamma,\rho,Q,\theta$, cửa sổ tải.
2. Đối chiếu công thức với code thực chạy, không chỉ đọc comment hoặc báo cáo giai đoạn cũ.
3. Kiểm tra đơn vị. Nếu $\kappa n$ được cộng vào tốc độ thì $\kappa$ phải có đơn vị tốc độ trên xe; nếu tài liệu ghi giây/xe, cần soát lại công thức/diễn giải.
4. Nêu giới hạn: tham số năng lực phục vụ, nhu cầu tổng hợp, teleport, số seed, hiệu chuẩn chưa hoàn tất.
5. Tách tác động ACO, Logit/B6, dự báo tải và xét lại giữa chuyến. Nếu chưa có ablation study, đừng kết luận thành phần riêng lẻ nào tạo ra cải thiện.
6. Không nhận thuật toán tối ưu tuyệt đối; báo cáo đúng các kịch bản đã đo.
7. Hoàn thiện placeholder tên tác giả và đơn vị trong bản bài báo.

## 12. Lịch ôn tập năm buổi

**Buổi 1 — Mạng và dữ liệu:** Vẽ đồ thị; giải thích cạnh, lượt rẽ, tuyến, TraCI. Kể dữ liệu đọc ở mỗi bước mô phỏng.

**Buổi 2 — ACO:** Tự tính $\eta,\delta,W,p$ cho hai cạnh; giải thích bay hơi, tăng cường pheromone, seed và số vòng.

**Buổi 3 — Logit/B6 và hàng đợi:** Tính lại ví dụ 700/600 giây; giải thích $G,A,p_i^{rec},P_i$. Nêu cách tải dự kiến đổi chi phí.

**Buổi 4 — SUMO và thực nghiệm:** Mô tả một quyết định từ TraCI tới TripInfo; tự tính cải thiện, ATT, P95.

**Buổi 5 — Diễn tập:** Trình bày 5 phút không nhìn tài liệu: bài toán, phương pháp, ví dụ, kết quả tốt, kết quả xấu, giới hạn. Nhờ người khác hỏi mục 10.

## 13. Tờ ghi nhớ một phút

- Bài toán là định tuyến động: trạng thái đường đổi theo xe và sự cố.
- ACO dùng pheromone và heuristic để tạo nhiều tuyến.
- Logit biến chênh lệch chi phí thành xác suất; B6 giữ ngưỡng lợi ích và xác suất giữ tuyến.
- Mục tiêu là giảm tổng thời gian toàn mạng, không chỉ thời gian một xe.
- Bằng chứng phải so sánh cùng mạng/nhu cầu/seed/sự cố và báo cáo P95, xe đến đích, teleport.
- Giới hạn: kết quả mô phỏng không tự chứng minh hiệu quả ngoài đời; ACO không bảo đảm tối ưu toàn cục.

## Tệp nên học cùng

- [Bài báo điều hướng giao thông ACO](</D:/DATN_ACOO/DATN_ACO/Bài báo điều hướng giao thông ACO.docx>)
- [Báo cáo 1 — cơ sở ACO](</D:/DATN_ACOO/DATN_ACO/BÁO CÁO 1 – NGHIÊN CỨU GIẢI THUẬT ĐÀN KIẾN TRONG BÀI TOÁN ĐIỀU HƯỚNG GIAO THÔNG.md>)
- [Báo cáo 3 — tích hợp SUMO](</D:/DATN_ACOO/DATN_ACO/BÁO CÁO 3 – TÍCH HỢP GIẢI THUẬT ĐÀN KIẾN VÀO MÔ HÌNH MÔ PHỎNG SUMO.md>)
- [`aco.py`](</D:/DATN_ACOO/DATN_ACO/traffic-simulation/scripts/core/aco.py>)
- [`routing.py`](</D:/DATN_ACOO/DATN_ACO/traffic-simulation/scripts/core/routing.py>)
- [`fleet.py`](</D:/DATN_ACOO/DATN_ACO/traffic-simulation/scripts/osm/fleet.py>)
