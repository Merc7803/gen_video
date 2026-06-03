# Thiết kế RSS connector

## Mục tiêu

RSS connector dùng `feedparser` làm parser runtime chính cho nguồn RSS. Thay đổi này khóa RSS runtime vào `SourceConfig` v1 và thêm lớp chống SSRF trước khi gọi mạng.

## Phạm vi

- RSS source bắt buộc dùng `SourceConfig` v1.
- GDELT giữ format cấu hình cũ trong giai đoạn này.
- URL nguồn RSS được validate ở loader và validate lại trong RSS adapter.
- Redirect được phép, nhưng từng bước redirect phải đi qua cùng URL safety guard.
- Feed malformed theo `feedparser.bozo` vẫn được ingest nếu có entries, nhưng metadata candidate ghi lại cảnh báo.

Không bao gồm sitemap, HTML discovery, keyword filtering, retry policy, robots awareness hoặc lưu raw payload vào object storage.

## URL Safety

Helper `validate_fetch_url` chặn:

- URL không dùng HTTPS;
- credential nhúng trong URL;
- `localhost`;
- loopback, private, link-local, multicast, unspecified và reserved IP;
- domain resolve lỗi hoặc domain có bất kỳ IP nguy hiểm nào.

Guard fail closed khi DNS lỗi. RSS adapter dùng fakeable opener/resolver để unit test redirect an toàn và redirect nguy hiểm mà không cần mở HTTP server thật.

## Runtime Mapping

RSS `SourceConfig` map sang domain `Source` như sau:

| SourceConfig | Source |
| --- | --- |
| `source_id` | `id` |
| `name` | `name` |
| `discovery_method` | `type` |
| `url` | `url` |
| `topics` | `tags` |
| `language` | `language` |
| `status == "active"` | `enabled` |

`tier`, `evidence_policy`, `status`, `schema_version` và `notes` được giữ trong `Source.metadata`.

## Decision Log

- Từ chối RSS format cũ để không còn bypass `SourceConfig` validation.
- Giữ GDELT format cũ để không mở rộng ngoài RSS.
- Đặt SSRF guard ở cả loader và fetcher để có defense-in-depth.
- Cho phép redirect nhưng validate từng bước để tránh redirect SSRF.
- Bắt buộc dùng `feedparser` vì dependency đã có trong `pyproject.toml`.
- Chấp nhận bozo feed có entries nhưng ghi metadata cảnh báo.

## Rủi ro còn lại

URL safety hiện validate DNS trước khi fetch, nhưng chưa pin IP vào connection thực tế. Vì vậy vẫn còn residual risk kiểu DNS rebinding trong khe thời gian nhỏ giữa bước validate và bước mở kết nối.
