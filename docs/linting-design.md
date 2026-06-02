# Thiết kế lint cho repository

## Mục tiêu

- Cung cấp một lệnh lint chung cho Python, TypeScript, JSON và Markdown.
- Phát hiện lỗi phổ biến và sai lệch định dạng trước khi commit.
- Chuẩn bị sẵn rule TypeScript cho phần render.
- Kiểm tra file Git đang track và file mới chưa track nhưng không bị ignore.

## Phạm vi

- Python dùng Ruff.
- TypeScript dùng ESLint và TypeScript ESLint.
- JSON dùng Prettier ở chế độ kiểm tra.
- Markdown dùng Markdownlint CLI.
- `scripts/lint.ps1` điều phối các công cụ và trả exit code khác `0` khi có lỗi.

Không thuộc phạm vi này:

- Pre-commit hooks.
- GitHub Actions hoặc CI workflow mới.
- Tự động sửa file khi chạy lint.

## Giả định

- Repository nhỏ, lệnh lint local cần hoàn tất trong vài giây.
- Node.js, npm và Python virtual environment có sẵn trên máy phát triển.
- Rule ưu tiên tín hiệu rõ ràng và chi phí bảo trì thấp.
- File TypeScript có thể chưa tồn tại; bước ESLint vẫn phải kết thúc thành công.
- Lint không đọc hoặc xử lý secrets.

## Thiết kế

`package.json` khai báo dependency Node và các lệnh lint theo từng nhóm file. `pyproject.toml` khai báo rule Ruff và dependency phát triển tương ứng. `.markdownlint.json` giữ rule Markdown ở một nơi dễ chỉnh sửa. `eslint.config.mjs` dùng flat config hiện tại của ESLint cho TypeScript.

`scripts/lint.ps1` lấy danh sách file tracked và untracked không bị ignore bằng `git ls-files`, giữ nguyên tên Unicode, chia theo phần mở rộng và chỉ gọi công cụ khi nhóm file có nội dung. Script không tự sửa file và không bao gồm thư mục `node_modules/`, virtual environment hoặc file local đã ignore. Các npm sub-command gọi lại script này với tham số nhóm file để luôn dùng cùng phạm vi.

## Chiến lược kiểm thử

- Kiểm tra cấu hình lint tồn tại và khai báo đủ công cụ.
- Chạy script lint trên repository thật để xác nhận đường đi thành công.
- Khi test hoặc lint lỗi, tái hiện lỗi, xác định công cụ gây lỗi và sửa thay đổi nhỏ nhất trước khi chạy lại toàn bộ kiểm tra.

## Decision Log

- Chọn Node toolchain đầy đủ thay vì trì hoãn TypeScript vì repository dự kiến có phần render yêu cầu rule TypeScript.
- Chọn script PowerShell chung để thống nhất với các script local hiện có.
- Lint file tracked và untracked không bị ignore để bắt lỗi trước khi `git add`.
- Dùng Git làm nguồn danh sách file để vẫn bỏ qua dependency và file local đã ignore.
- Route npm sub-command qua script chung để tránh phạm vi lint bị lệch nhau.
- Giữ pre-commit và CI ngoài phạm vi vì có TODO riêng cho chúng.
