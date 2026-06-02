# Thiết kế SourceConfig schema

## Mục tiêu

`SourceConfig` mô tả cấu hình của một nguồn RSS cho crawling agent. Schema giúp connector nhận dữ liệu nhất quán, từ chối cấu hình sai sớm và giữ rõ ranh giới giữa metadata nguồn với policy vận hành.

## Phạm vi

Phiên bản đầu tiên chỉ hỗ trợ RSS. Sitemap và HTML discovery sẽ được thêm sau khi có connector tương ứng. Schema chưa mô tả catalog runtime, keyword filtering, timeout, retry, user-agent, lịch crawl hoặc health monitoring.

## Contract

Schema được lưu tại `schemas/v1/source-config.schema.json`. Mỗi object có các trường bắt buộc:

| Trường | Quy ước |
| --- | --- |
| `schema_version` | Luôn là `"1"` |
| `source_id` | Slug kebab-case ổn định |
| `name` | Tên hiển thị, tối đa 120 ký tự |
| `url` | URL RSS HTTPS tuyệt đối |
| `discovery_method` | Luôn là `rss` trong v1 |
| `language` | `en` hoặc `vi` |
| `topics` | Mảng không trùng gồm `speech_ai`, `conversational_ai` |
| `tier` | `official`, `trade_press`, `community_discovery` |
| `evidence_policy` | `claim_source`, `verify_important_claims`, `discovery_only` |
| `status` | `active`, `manual_review`, `disabled` |

Trường `notes` là tùy chọn và dài tối đa 500 ký tự. Schema không cho phép thuộc tính ngoài contract.

## Giả định

- Catalog runtime sẽ là contract riêng nếu cần.
- MVP có khoảng 21 nguồn và chạy một lần mỗi ngày.
- Connector xử lý timeout, retry, user-agent, filtering và health monitoring.
- `SourceConfig` không lưu secret, credential, dữ liệu cá nhân hoặc nội dung bài viết.

## Decision Log

- Chọn một object cho một nguồn thay vì gộp catalog vào cùng schema.
- Chọn schema phẳng thay vì `$defs` hoặc kế thừa envelope để contract dễ đọc.
- Chỉ hỗ trợ RSS trong v1 để không đi trước connector sitemap và HTML discovery.
- Bắt buộc toàn bộ metadata cốt lõi để connector không phải đoán giá trị mặc định.
- Chỉ cho phép HTTPS để giữ bảo mật mặc định.
