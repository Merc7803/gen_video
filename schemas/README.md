# Versioning JSON Schema

Schema được tổ chức theo thư mục major version như `schemas/v1/`. Mọi payload
được lưu trữ và mọi handoff giữa các agent đều phải có trường chuỗi bắt buộc
`schema_version`. Giá trị của trường này phải khớp với major version của thư
mục chứa schema.

Mỗi schema phải khai báo:

- JSON Schema Draft 2020-12 trong `$schema`;
- `$id` dạng URN ổn định, thuộc phạm vi dự án và chứa major version;
- thuộc tính bắt buộc `schema_version`, được giới hạn bằng `const`;
- `additionalProperties: false`, trừ khi contract giải thích rõ lý do cho phép
  mở rộng.

Thay đổi tương thích ngược được cập nhật trực tiếp trong schema thuộc
`schemas/v1/`. Ví dụ: làm rõ mô tả hoặc thêm thuộc tính tùy chọn.

Một breaking change phải tạo thư mục major mới như `schemas/v2/`. Ví dụ: xóa
thuộc tính, đổi tên thuộc tính, đổi kiểu dữ liệu hoặc chuyển một thuộc tính tùy
chọn thành bắt buộc. Producer và consumer phải từ chối major version không được
hỗ trợ thay vì âm thầm ép kiểu payload.

Envelope dùng chung tại `schemas/v1/schema-envelope.schema.json` quy định
metadata tối thiểu cho payload version 1. Khi được thêm vào repo, schema nghiệp
vụ phải mirror yêu cầu này. Envelope là contract mẫu độc lập, không phải base
schema để kế thừa.

Schema nghiệp vụ hiện có:

- `schemas/v1/source-config.schema.json`: cấu hình cho một nguồn RSS của
  crawling agent.
- `schemas/v1/script-draft.schema.json`: bản nháp script MVP tiếng Việt cho video
  Shorts Speech AI / Conversational AI, có tham chiếu claim và citation theo từng
  section.
- `schemas/v1/scene-plan.schema.json`: kế hoạch scene MVP cho video Shorts 9:16,
  gồm timeline, visual type, subtitle, asset refs và source card cho scene có claim.
  Format mặc định được dùng lại trong runtime tại `pipelines/video_format.py`.
  Scene có `claims_ref[]` không rỗng phải có `source_card`; hook/outro không
  dùng claim được phép đặt `source_card` là `null`.
