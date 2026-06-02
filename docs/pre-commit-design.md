# Thiết kế pre-commit hooks

## Mục tiêu

- Chặn commit khi lint thất bại hoặc phát hiện secret trong working tree.
- Tái sử dụng script đã có thay vì lặp lại logic kiểm tra.
- Giữ cấu hình hook trong repository để mọi developer dùng cùng quy ước.

## Thiết kế

Framework `pre-commit` đọc `.pre-commit-config.yaml` và chạy hai local hook:

- `repository-lint` gọi `scripts/lint.ps1`.
- `check-secrets` gọi `scripts/check-secrets.ps1 -IncludeWorkingTree`.

Hai hook dùng `language: system`, `pass_filenames: false` và `always_run: true`. Các script tự lấy danh sách file qua Git nên hook không cần nhận file từ framework.

## Giả định

- Developer đã cài Python development dependencies và chạy `npm install`.
- Máy local có Git và PowerShell.
- Hook chạy trong vài giây là phù hợp với quy mô hiện tại.
- CI workflow mới nằm ngoài phạm vi này.

## Decision Log

- Chọn framework `pre-commit` thay vì Git hook PowerShell thuần hoặc Husky để cấu hình dễ chia sẻ và mở rộng.
- Chọn local hooks để dùng lại script đã được kiểm thử.
- Quét working tree khi kiểm tra secrets để bắt file mới trước khi commit.
- Chạy hook toàn repository để hành vi local nhất quán với script hiện có.
