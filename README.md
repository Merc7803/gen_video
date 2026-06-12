# AI News Video Agent

## Tổng quan dự án

### Mục tiêu dự án

Repository này nên được định vị như một hệ thống tạo “AI tech news video” có khả năng:

- tự động ingest tin công nghệ và AI từ RSS, sitemap, feed, nguồn tìm kiếm tin và nguồn hình/video stock;
- lọc trùng, gom cụm chủ đề, chấm điểm giá trị biên tập;
- tạo video khoảng 2 phút với script tiếng Việt, caption, shot plan, voice-over, asset sourcing, render và QA;
- xuất bản có kiểm soát lên YouTube Shorts, TikTok hoặc workflow nội bộ;

Về lớp thu thập dữ liệu, `feedparser` hỗ trợ RSS/Atom và có cả các tính năng HTTP như ETag/Last-Modified; Trafilatura hỗ trợ crawl, discovery, extraction phần nội dung chính và metadata từ web; Playwright hỗ trợ chụp screenshot toàn trang hoặc từng phần tử, rất hữu ích để lấy visual proof cho scene công nghệ. Nếu cần mở rộng phạm vi toàn cầu, GDELT DOC 2.0 API cho phép tìm kiếm tin trong 65 ngôn ngữ, có đầu ra JSON, đồng thời hỗ trợ tìm bài và hình ảnh theo query.

### Phạm vi nên làm trước

**Nên làm trong phiên bản đầu tiên**

- một pipeline sản xuất **1 video/ngày** theo khung giờ cố định;
- chỉ tập trung mảng **AI, startup, big tech, model release, sản phẩm AI, chính sách AI, chip, infra, dev tools**;
- video recap theo cấu trúc ngắn: hook, 3–5 mẩu tin chính, vì sao quan trọng, kết;
- chỉ dùng nguồn có thể truy nguyên, ưu tiên nguồn chính thức hoặc báo uy tín;
- có điểm duyệt tay trước publish.

**Không nên làm quá sớm**

- full auto publish không người duyệt;
- mở quá rộng sang mọi lĩnh vực tin tức;
- tạo avatar MC mặc định ở v1 nếu mục tiêu là style giống Shorts news-recap nhanh;
- phụ thuộc nặng vào một công cụ dựng video đóng kín mà khó xuất JSON/asset timeline.

### Giả định thiết kế

Giả định các chi tiết ban đầu:

- môi trường triển khai có thể là VPS, máy cá nhân luôn bật, hoặc self-hosted runner;
- model OpenAI cụ thể chưa khóa; mặc định nên dùng một model “mini” cho khối công việc lớn, và model mạnh hơn ở bước Evidence/Fact-check hoặc Script khi cần;
- nền tảng publish chính có thể là YouTube Shorts trước, TikTok là tùy chọn mở rộng;
- ngôn ngữ đầu ra chính là tiếng Việt.

## Kiến trúc hệ thống

Kiến trúc đề xuất là một pipeline typed multi-agent có một orchestrator trung tâm điều khiển trạng thái, retry, branch và review gates. Điểm quan trọng là **mọi handoff giữa agent phải đi qua JSON schema**, không truyền prompt tự do. Điều này bám sát hướng dẫn Structured Outputs của OpenAI cho output theo JSON schema và phù hợp với cách Agents SDK hỗ trợ orchestration, guardrails, tracing và multi-agent handoff.

```mermaid
flowchart TD
    A[Source Connectors\nRSS / Sitemap / GDELT / Manual list] --> B[Ingestion Agent]
    B --> C[Raw Store\nHTML / feed items / fetch logs]
    C --> D[Extraction Agent]
    D --> E[Dedupe and Clustering Agent]
    E --> F[Ranking Agent]
    F --> G[Evidence and Fact-check Agent]
    G --> H{Human review gate\noptional or required}
    H -->|approved| I[Script Agent]
    I --> J[Scene Planner Agent]
    J --> K[Asset Finder Agent]
    K --> L[Voice and TTS Agent]
    L --> M[Render Agent]
    M --> N[QA Agent]
    N --> O{Publish ready?}
    O -->|yes| P[Publish Agent]
    O -->|no| Q[Revision loop]
    Q --> I

    subgraph Ops
      R[Orchestrator]
      S[Typed Schemas]
      T[Metrics / Logs / Traces]
      U[Content DB + Search Index]
      V[Object Storage]
    end

    R --- B
    R --- D
    R --- F
    R --- G
    R --- I
    R --- M
    R --- P
    S --- D
    S --- G
    S --- I
    S --- J
    T --- R
    U --- E
    U --- F
    V --- K
    V --- M
```

### Lý do chọn multi-agent thay vì single-agent

crawl/extraction cần scraper và parser; evidence cần policy kiểm chứng khác script; render và publish cần API/media stack khác hoàn toàn. Vì vậy, cách tốt nhất là có một routing/orchestration layer và các specialist agents độc lập. Agents SDK cũng hỗ trợ sẵn handoff, guardrails, session và tracing để theo dõi workflow.

### Kiến trúc lưu trữ đề xuất

Đối với MVP chạy trên một máy, khuyến nghị cấu trúc lưu trữ:

- **SQLite** cho metadata, trạng thái workflow, queue nhẹ, cluster state và index tìm kiếm nội dung;
- **SQLite WAL** để cải thiện hiệu năng và concurrency đọc/ghi;
- **FTS5** làm full-text search cho title, summary, extracted_text;
- **JSON columns/JSON functions** để lưu evidence arrays, scene specs, QA reports;
- **object storage cục bộ hoặc S3-compatible** cho HTML gốc, screenshot, audio, video render, subtitles, thumbnail.

SQLite WAL thường nhanh hơn rollback journal trong đa số kịch bản và cho phép reader không chặn writer; FTS5 là virtual table module dành cho full-text search; JSON functions cho phép trích, gom và thao tác cấu trúc JSON ngay trong SQL. Với quy mô 1 video/ngày, đây là điểm cân bằng rất tốt giữa đơn giản và đủ mạnh. Khi vượt quá một máy hoặc cần nhiều worker phân tán, có thể chuyển metadata sang PostgreSQL nhưng giữ nguyên JSON contracts phía agent.

### Nhịp chạy hằng ngày

Với GitHub Actions, workflow có thể chạy theo cron, nhưng GitHub lưu ý schedule jobs có thể bị trễ vào giờ cao điểm — đặc biệt gần đầu mỗi giờ — và thậm chí có job bị rơi nếu tải quá cao. GitHub cũng cho phép concurrency group để đảm bảo trong cùng một nhóm chỉ có tối đa một job/workflow đang chạy tại một thời điểm; self-hosted runners cho nhiều quyền kiểm soát phần cứng và môi trường hơn, đồng thời miễn phí về phía GitHub Actions nhưng bạn tự chịu chi phí máy. Vì pipeline render video tương đối nặng, một phương án thực tế là dùng GitHub Actions để điều phối và dùng **self-hosted runner** hoặc VPS Docker để render.

```mermaid
flowchart LR
    A[06:05 crawl] --> B[06:10 extract]
    B --> C[06:20 dedupe cluster]
    C --> D[06:30 rank]
    D --> E[06:40 evidence]
    E --> F[06:50 human review]
    F --> G[07:00 script]
    G --> H[07:10 scene plan]
    H --> I[07:20 assets + tts]
    I --> J[07:40 render]
    J --> K[07:55 qa]
    K --> L[08:00 publish or hold]
```

## Danh sách agent và hợp đồng dữ liệu

### Danh sách agent

| Agent | Vai trò chính | Input typed | Output typed | Lỗi phổ biến cần chặn |
| --- | --- | --- | --- | --- |
| Ingestion | Lấy feed/article candidates từ RSS, sitemap, GDELT, manual seeds | `SourceConfig[]` | `RawCandidate[]` | timeout, soft-block, duplicate URL |
| Extraction | Trích text chính, metadata, canonical URL, screenshot refs | `RawCandidate[]` | `ExtractedArticle[]` | lấy nhầm navigation/footer, thiếu ngày |
| Dedupe/Clustering | Gộp bài trùng URL/canonical/sự kiện | `ExtractedArticle[]` | `StoryCluster[]` | merge nhầm 2 sự kiện gần nhau |
| Ranking | Chấm điểm độ mới, độ quan trọng, độ phù hợp niche | `StoryCluster[]` | `RankedStory[]` | ưu tiên clickbait |
| Evidence/Fact-check | Tạo evidence pack, phát hiện claim yếu, yêu cầu nguồn bổ sung | `RankedStory[]` | `EvidencePack[]` | claim không có nguồn, nguồn yếu |
| Script | Viết hook + body + CTA ngắn, bám evidence | `EvidencePack[]` | `ScriptDraft` | phóng đại, tự suy diễn |
| Scene Planner | Chia shot, overlay, subtitle blocks, source cards | `ScriptDraft` | `ScenePlan` | scene quá dài, thiếu visual cue |
| Asset Finder | Gắn screenshot, stock video, icon, chart, source card | `ScenePlan` | `AssetPack` | asset không đúng license/không khớp scene |
| Voice/TTS | Sinh audio, subtitle timing ban đầu | `ScriptDraft` | `VoicePack` | pacing quá nhanh, pronunciation lỗi |
| Render | Dựng timeline dọc 9:16 và export video | `ScenePlan + AssetPack + VoicePack` | `RenderedVideo` | text overflow, drop frame, audio lệch |
| QA | Kiểm tra factual, visual, subtitle, loudness, policy | `RenderedVideo + EvidencePack` | `QAReport` | source card thiếu, caption cắt, fact drift |
| Publish | Upload, set metadata, labels, schedule | `PublishPayload` | `PublishResult` | thiếu disclosure AI, metadata sai |

### Hợp đồng dữ liệu khuyến nghị

Khuyến nghị dùng **JSON Schema + Structured Outputs** cho tất cả các bước có model tham gia. Điều này giảm parsing lỗi, làm retry dễ hơn và cho phép lưu/khôi phục state chuẩn hóa hơn. OpenAI xem Structured Outputs là cách tốt nhất để ép mô hình ra dữ liệu đúng schema.

#### Ví dụ schema đầu vào sau Extraction

```json
{
  "article_id": "art_20260529_001",
  "source_name": "Example Source",
  "canonical_url": "https://example.com/news/ai-chip-release",
  "title": "Công ty A công bố chip AI mới",
  "published_at": "2026-05-29T05:30:00Z",
  "language": "vi",
  "author": "Example Author",
  "summary": "Tóm tắt ngắn 1-2 câu",
  "extracted_text": "Nội dung chính đã được làm sạch...",
  "top_image_url": "https://example.com/image.jpg",
  "screenshot_paths": [
    "object://screenshots/art_20260529_001_hero.png"
  ],
  "entities": [
    {"type": "company", "value": "Công ty A"},
    {"type": "product", "value": "Chip X1"}
  ],
  "source_quality": {
    "tier": "primary",
    "reason": "company_blog_or_press_release"
  }
}
```

#### Ví dụ schema sau Evidence/Fact-check

```json
{
  "story_id": "story_20260529_tech_01",
  "angle": "Chip AI mới tác động thế nào tới chi phí inference",
  "claims": [
    {
      "claim_id": "c1",
      "text": "Công ty A công bố chip X1 vào ngày 29/05/2026",
      "verdict": "supported",
      "confidence": 0.96,
      "citations": [
        {
          "url": "https://example.com/news/ai-chip-release",
          "publisher": "Example Source",
          "quote_span": "..."
        }
      ]
    },
    {
      "claim_id": "c2",
      "text": "Chip X1 giảm 30% điện năng so với thế hệ trước",
      "verdict": "needs_review",
      "confidence": 0.58,
      "citations": []
    }
  ],
  "must_not_say": [
    "dẫn đầu thế giới",
    "tốt nhất thị trường"
  ],
  "editorial_note": "Chỉ nói các thông số có nguồn chính thức."
}
```

#### Ví dụ schema ScriptDraft

```json
{
  "story_id": "story_20260529_tech_01",
  "language": "vi",
  "target_duration_sec": 120,
  "hook": "Tin AI đáng chú ý hôm nay: chip mới, model mới, và một động thái chính sách đáng lưu ý.",
  "sections": [
    {
      "section_id": "s1",
      "headline": "Chip AI X1 vừa ra mắt",
      "narration": "Công ty A vừa công bố chip X1, nhấn mạnh hiệu suất và hiệu quả điện năng...",
      "claims_ref": ["c1"]
    }
  ],
  "closing": "Nếu bạn muốn mình làm bản tổng hợp AI mỗi ngày, hãy theo dõi kênh.",
  "tone": "clear_fast_newsroom",
  "risk_flags": ["claim_c2_needs_review"]
}
```

#### Ví dụ schema ScenePlan

```json
{
  "video_format": {
    "aspect_ratio": "9:16",
    "width": 1080,
    "height": 1920,
    "fps": 30
  },
  "scenes": [
    {
      "scene_id": "scene_01",
      "start_sec": 0.0,
      "end_sec": 6.5,
      "visual_type": "headline_card",
      "asset_refs": [],
      "on_screen_text": [
        "TIN AI HÔM NAY",
        "Chip mới • Model mới • Chính sách mới"
      ],
      "subtitle_mode": "burned_in",
      "source_card": null
    },
    {
      "scene_id": "scene_02",
      "start_sec": 6.5,
      "end_sec": 19.0,
      "visual_type": "article_screenshot_plus_broll",
      "asset_refs": [
        "object://screenshots/art_20260529_001_hero.png",
        "stock://pexels/video/12345"
      ],
      "on_screen_text": ["Chip AI X1 vừa ra mắt"],
      "source_card": {
        "label": "Nguồn: Example Source",
        "url": "https://example.com/news/ai-chip-release"
      }
    }
  ]
}
```

#### Ví dụ schema PublishPayload

```json
{
  "platform": "youtube",
  "title": "Tin AI hôm nay: chip mới, model mới, chính sách mới",
  "description": "Tóm tắt tin công nghệ và AI trong ngày. Nguồn đầy đủ ở phần mô tả...",
  "tags": ["AI", "Tin công nghệ", "YouTube Shorts"],
  "visibility": "private",
  "schedule_at": null,
  "contains_synthetic_media": true,
  "source_links": [
    "https://example.com/news/ai-chip-release"
  ]
}
```

### Quy tắc thiết kế hợp đồng dữ liệu

Các contract nên tuân thủ bốn nguyên tắc:

- **immutable by stage**: agent sau không sửa dữ kiện gốc của agent trước; chỉ append;
- **source-bound**: claim luôn mang `citations[]`;
- **review-aware**: object nào có `needs_review` thì không được auto-publish;
- **render-safe**: scene plan phải chứa đủ kích thước, duration, text budget và source card metadata.

## Điều phối, triển khai, logging, monitoring, CI/CD và kiểm thử

### Điều phối và triển khai

Có ba lựa chọn triển khai phù hợp:

**Phương án khuyến nghị cho MVP** là **Docker Compose trên một VPS hoặc máy riêng**, với scheduler, orchestrator, SQLite, object storage local/S3-compatible và một render worker. Phương án này rẻ, dễ debug, đủ cho 1 video/ngày.

**Phương án phù hợp repo công khai** là **GitHub Actions + self-hosted runner**: workflow cron điều phối ingest, rank, QA; phần render chạy ở self-hosted runner để chủ động tài nguyên media. GitHub Actions hỗ trợ schedule, concurrency group và self-hosted runner như đã nêu ở phần kiến trúc.

**Phương án mở rộng** là orchestrator + queue (ví dụ Redis queue hoặc message broker khác) với worker tách riêng cho Extraction, Evidence và Render. Có thể giữ thiết kế này như hướng scale-out nhưng không bắt buộc triển khai ngay.

### Logging và monitoring

Ở tầng vận hành, nên tách ba lớp log:

- **workflow logs**: mỗi run, mỗi agent, thời lượng, retry count, status;
- **content logs**: bao nhiêu candidates, bao nhiêu clusters, bao nhiêu claims unsupported, lý do reject;
- **render logs**: duration, FPS, bitrate, subtitle overflow, loudness.

OpenAI Agents SDK có built-in support cho tracing để theo dõi tools, handoff và guardrails; đây là nền tảng tốt để instrument pipeline. OpenAI cũng khuyến nghị dùng evals để kiểm tra chất lượng workflow.

Khuyến nghị dashboard KPI tối thiểu:

- số candidates/ngày;
- tỉ lệ duplicate;
- số stories vào evidence;
- số claims `needs_review`;
- thời gian trung bình từ crawl đến render;
- tỉ lệ QA pass lần đầu;
- số video publish thành công;
- view-through-rate, retention, CTR theo hook/thumbnail/title sau publish.

### CI/CD và chiến lược kiểm thử

Bộ test cần gồm:

- **unit tests** cho parser, normalizer, text budget, subtitle segmentation;
- **contract tests** để bảo đảm mọi agent output đúng schema;
- **golden tests** cho scene plan và render timeline của một vài fixtures điển hình;
- **evaluation tests** cho ranker, evidence pack và script quality;
- **end-to-end dry run** sinh video private/unlisted;
- **visual regression** cho typography, safe area 9:16, subtitle line breaks;
- **media QA tests** cho audio loudness, duration, missing assets, black frames.

Với OpenAI, nên tận dụng Structured Outputs để giảm parsing failure, Moderation endpoint để kiểm tra nội dung text/image và Batch API cho các job không cần realtime nhằm tiết kiệm chi phí. Moderation endpoint là miễn phí; Batch API giảm 50% input/output so với giá xử lý tiêu chuẩn.

### Ghi chú quan trọng về dữ liệu và quyền riêng tư

Zero Data Retention/Modified Abuse Monitoring là tuỳ chọn cần phê duyệt. Nếu có các dữ liệu nhạy cảm hay bảo mật, cần đặt `store=false` ở các chặng phù hợp và tránh đẩy asset không cần thiết lên API. Đáng chú ý, `/v1/videos` có quy trình lưu dữ liệu trong lúc xử lý rồi giữ thêm cho download và abuse monitoring, và hiện không tương thích với ZDR/MAM.

## Công cụ tạo video, giọng đọc và giả định chi phí

### So sánh nhóm công cụ tạo video

Video mục tiêu là dạng **Shorts dọc 9:16, nhịp nhanh, caption đốt trực tiếp, dùng screenshot/B-roll/source cards**, nên công cụ “deterministic timeline editor” thường phù hợp hơn công cụ “talking avatar” nếu mục tiêu là news recap gọn, nhiều visual proof.

#### Công cụ miễn phí hoặc thiên về code-first

| Công cụ | Loại | Điểm mạnh chính | Điểm yếu chính | Độ phù hợp với video mục tiêu |
| --- | --- | --- | --- | --- |
| Remotion | code-first video engine | dựng video bằng code, có captions, server-side rendering, hỗ trợ Cloud Run/Lambda trong ecosystem | cần đội dev và quy trình template hóa tốt | **Rất phù hợp** cho style Shorts có typography và motion chuẩn |
| FFmpeg | render/encode engine | subtitles filter, loudness normalization, encode mạnh và ổn định | khó maintain nếu làm toàn bộ logic bằng filter graph thuần | **Rất phù hợp** như backend render và QA media |
| MoviePy | Python video editing | đọc/ghi nhiều format phổ biến, thao tác timeline bằng Python dễ hơn FFmpeg thuần | chậm và kém tối ưu hơn khi project phức tạp | **Phù hợp** cho glue layer/prototype, không nên gánh render nặng một mình |
| edge-tts | TTS miễn phí qua Python | không cần API key, có thể xuất audio và `.srt` trực tiếp | phụ thuộc dịch vụ Edge online, không phải dịch vụ doanh nghiệp có SLA | **Phù hợp** cho MVP tiết kiệm |
| gTTS | TTS Python nhẹ | cực đơn giản để bắt đầu, xuất MP3 nhanh | dùng Google Translate TTS undocumented, có thể vỡ upstream và không phù hợp production nghiêm túc | **Chỉ phù hợp** cho thử nghiệm rất sớm |

Nguồn chính cho bảng trên:

- Remotion docs cho hướng project/captions/rendering;
- FFmpeg docs cho `subtitles` và `loudnorm`;
- MoviePy trên PyPI;
- edge-tts README;
- gTTS trên PyPI.

#### Công cụ trả phí hoặc SaaS

| Công cụ | Điểm mạnh chính | Điều đáng lưu ý | Độ phù hợp với video mục tiêu |
| --- | --- | --- | --- |
| Pictory | script/blog/url-to-video, auto captions, auto summarize, API access, có stock từ Getty/Storyblocks và voice tích hợp | dễ ra MVP, nhưng mức kiểm soát timeline thấp hơn code-first; chất “template SaaS” dễ lộ nếu không tinh chỉnh | **Phù hợp cao** nếu muốn ra sớm với ít code |
| InVideo AI | từ prompt có thể viết script, thêm visuals, voiceover, subtitles; có 16M+ stock và nhiều model/video stack | nhanh và nhiều tính năng, nhưng control chi tiết motion/source card thường không chặt bằng Remotion | **Phù hợp cao** cho MVP tốc độ |
| HeyGen | mạnh về avatar, text/audio/image-to-video, API docs rõ, hỗ trợ nhiều avatars/voices | hợp video presenter hơn video news-recap không lộ MC | **Phù hợp trung bình** |
| Synthesia | mạnh về avatar doanh nghiệp, personal avatars, API access ở plan cao hơn | rất tốt cho training/explainer có presenter, nhưng có thể không đúng thẩm mỹ “news montage nhanh” | **Phù hợp trung bình** |
| D-ID | API talking-head từ một ảnh, scale tốt cho video nói đầu người | thiên về talking head hơn là montage nhiều asset công nghệ | **Phù hợp thấp đến trung bình** nếu không muốn avatar |
| ElevenLabs | TTS/dubbing rất mạnh, từ gói thấp đã có commercial license và API rõ | là lớp giọng đọc tốt, nhưng không thay Render Engine | **Rất phù hợp** như lớp voice cao cấp |
| Google Cloud TTS | API enterprise mạnh, có SSML, giá rõ ràng, free usage theo model | cần cấu hình cloud; chất giọng vẫn cần thử nghiệm với tiếng Việt cho đúng tone kênh | **Phù hợp cao** như lớp voice ổn định |

Nguồn chính cho bảng trên:

- Pictory pricing/features;
- InVideo pricing và AI Video Generator;
- HeyGen pricing;
- Synthesia pricing;
- D-ID API page;
- ElevenLabs pricing/API;
- Google Cloud TTS docs/pricing.

#### TTS cost estimate

| Tool | Giá tham khảo | Phù hợp | Ước tính cho 30 video × 2 phút |
| --- | --- | --- | --- |
| edge-tts | Free | MVP tiết kiệm | **$0** |
| gTTS | Free library | Fallback/dev | **$0** |
| ElevenLabs Free | $0, 10k credits/tháng | Test nhỏ | thường không đủ 60 phút/tháng |
| ElevenLabs Starter | $6/tháng, 30k credits/tháng | Voice tốt hơn MVP | có thể thiếu nếu 60 phút/tháng |
| ElevenLabs Creator | $11/tháng, 121k credits/tháng | Khuyến nghị cho 1 video/ngày | **\~$11/tháng** |
| Google Cloud TTS Chirp 3 HD | 0–1M chars free; sau đó $30/1M chars | Production ổn định | 60 phút voice thường vẫn dưới 1M chars ⇒ **$0 nếu trong free tier** |
| Google Cloud TTS Standard/WaveNet | 0–4M chars free; sau đó $4/1M chars | Tiết kiệm/ổn định | **$0 nếu trong free tier** |

Nguồn tham khảo:

- ElevenLabs pricing: https://elevenlabs.io/pricing/
- Google Cloud TTS pricing: https://cloud.google.com/text-to-speech/pricing
- edge-tts: https://github.com/rany2/edge-tts
- gTTS: https://pypi.org/project/gTTS/

#### Video SaaS / avatar cost estimate

| Tool | Giá tham khảo | Khả năng đáp ứng 30 video × 2 phút/tháng | Nhận định |
| --- | --- | --- | --- |
| Pictory API Self-Serve | **$79/tháng**, billed annually, gồm **120 video minutes** | Đủ cho 60 phút/tháng nếu retry không quá cao | SaaS video tốt nhất nếu muốn giảm effort render |
| HeyGen Creator | **$29/tháng**, 600 credits | Cần kiểm tra credit mapping thực tế | Hợp avatar/presenter hơn montage |
| HeyGen Pro | **$49/tháng**, 1,000 credits | Cần kiểm tra credit mapping thực tế | Hợp nếu cần video avatar nhiều hơn |
| Synthesia Starter | **$29/tháng**, khoảng 10 phút video/tháng | Không đủ cho 60 phút/tháng | Không hợp nếu 1 video/ngày, 2 phút/video |
| Synthesia Creator | **$89/tháng**, khoảng 30 phút video/tháng | Vẫn thiếu cho 60 phút/tháng | Hợp corporate/presenter, không tối ưu cost |
| InVideo | credit-based, pricing thay đổi theo model/agent | Cần kiểm tra live | Hợp demo/creative generation, chưa nên lock-in |
| D-ID | API pricing cần kiểm tra live | Cần kiểm tra live | Chỉ dùng nếu cần talking-head |

Nguồn tham khảo:

- Pictory API pricing: https://pictory.ai/pictory-api-pricing
- HeyGen pricing: https://www.heygen.com/pricing
- Synthesia pricing: https://www.synthesia.io/pricing
- InVideo pricing: https://invideo.io/pricing/
- D-ID API: https://www.d-id.com/api/

### Khuyến nghị công cụ theo giai đoạn

**Khuyến nghị mạnh nhất cho production có kiểm soát cao**

- Render: **Remotion + FFmpeg**
- Glue/edit ops: **MoviePy**
- TTS: **ElevenLabs** hoặc **Google Cloud TTS**; nếu tối ưu chi phí thì bắt đầu bằng **edge-tts**
- Asset stock: **Pexels trước**, **Unsplash** cho ảnh tĩnh khi cần, sau đó mở rộng paid stock nếu thương mại hóa cao

Lý do là Pexels cho phép dùng ảnh/video miễn phí, có API cho cả photo/video, có lựa chọn orientation portrait và video size tới Full HD/4K theo endpoint; Unsplash cũng cho phép dùng ảnh miễn phí nhưng API yêu cầu hotlinking trực tiếp tới URL của họ. Với video dọc, Pexels đặc biệt thuận lợi vì endpoint hỗ trợ orientation `portrait` cho ảnh và video.

**Khuyến nghị nhanh nhất để lên MVP**

- Dựng video: **Pictory** hoặc **InVideo AI**
- TTS: voice tích hợp sẵn hoặc ElevenLabs nếu muốn chất giọng tốt hơn
- Nếu cần presenter/MC AI: bổ sung **HeyGen** hoặc **Synthesia**, nhưng chỉ khi định hướng hình thức video thay đổi sang có “người dẫn ảo”

### Giả định chi phí

- OpenAI dùng cho **ranking, evidence extraction, script, QA reasoning**;
- asset sourcing và render giữ ngoài OpenAI để kiểm soát chi phí;
- nếu dùng OpenAI cho moderation thì endpoint này miễn phí;
- nếu có batch hóa các bước offline, Batch API giảm 50% chi phí input/output;
- web search của OpenAI chỉ nên dùng ở bước fact-check cho các story top-ranked vì có giá theo số lần gọi.

#### Ước lượng chi phí OpenAI hằng tháng cho 1 video/ngày

Giả sử phần lớn bước reasoning chạy bằng model mini có giá vào khoảng **$0.75 / 1M input tokens** và **$4.50 / 1M output tokens** ở processing tiêu chuẩn, có thể ước lượng như sau:

| Mức dùng | Giả định mỗi ngày | Ước lượng/tháng |
| --- | --- | --- |
| Thấp | 120k input + 8k output | khoảng **USD 3.78/tháng** |
| Cơ sở | 200k input + 10k output | khoảng **USD 5.85/tháng** |
| Cao | 500k input + 20k output | khoảng **USD 13.95/tháng** |

Các phép tính trên dùng đúng đơn giá nêu trên và chỉ là **giả định vận hành** để ra quyết định kiến trúc, không phải báo giá cuối cùng.

## Đạo đức, pháp lý, review thủ công và bảo mật

### Bản quyền, license và sử dụng nguồn

Mặc định làm theo nguyên tắc **evidence-first, asset-licensed, source-attributed**. Với asset stock, Pexels cho phép tải và dùng ảnh/video miễn phí, kể cả chỉnh sửa; nhưng không được bán bản sao nguyên trạng và không nên dùng hình người nhận diện được theo cách gây hại hay xúc phạm. Unsplash cũng cho phép dùng ảnh miễn phí, nhưng không được bán nguyên trạng và không được gom ảnh để tạo dịch vụ cạnh tranh tương tự; API của Unsplash còn yêu cầu hotlinking thay vì mirror ảnh tùy tiện.

Với nội dung báo chí, nêu rõ chính sách nội bộ:

- không đọc lại nguyên văn cả bài báo;
- chỉ trích ngắn khi cần, ưu tiên paraphrase;
- lưu link nguồn đầy đủ trong description và source card;
- ưu tiên nguồn chính thức cho claim kỹ thuật, chính sách, pricing, product release;
- mọi claim không đủ bằng chứng phải bị hạ cấp, bỏ hoặc chuyển `needs_review`.

### Disclosure cho nội dung AI

Nếu publish lên YouTube, YouTube yêu cầu creator disclose khi dùng AI để tạo hoặc thay đổi có ý nghĩa các nội dung mang tính photorealistic; YouTube Data API cũng có trường `status.containsSyntheticMedia`. Với TikTok, nền tảng này yêu cầu gắn nhãn cho nội dung AI-generated chứa hình/âm thanh/video realistic và có thể tự động gắn nhãn qua Content Credentials/C2PA. Đây là lý do Publish Agent phải có cờ disclosure trong payload, thay vì coi đây là việc làm thủ công ngoài hệ thống.

### Điểm review thủ công bắt buộc

Dù mục tiêu là tự động hóa cao, vẫn nên chốt rõ những điểm **human-in-the-loop** sau là bắt buộc trong ít nhất giai đoạn đầu:

- sau bước **Evidence/Fact-check**, nếu còn claim `needs_review`;
- sau bước **Script**, để kiểm tra giọng văn có phóng đại hay không;
- sau bước **Asset Finder**, để bảo đảm asset đúng license và không gây hiểu lầm;
- sau bước **QA**, trước khi publish public;
- ngay sau publish, kiểm tra description/source links/disclosure.

### Bảo mật và riêng tư

Yêu cầu các nguyên tắc tối thiểu:

- secrets không commit vào repo; dùng secret manager hoặc GitHub Secrets;
- tách API keys theo môi trường;
- logs không chứa toàn bộ raw article text trừ khi thật cần debug;
- nếu dùng OpenAI Responses API, đặt `store=false` cho các step không cần state;
- mã hóa object storage hoặc ít nhất phân quyền đọc tách biệt giữa internal assets và publish-ready assets;
- log quyền truy cập và thao tác publish;
- xóa artifact trung gian theo retention policy rõ ràng.

### Quản lý secrets cho local và CI

- Sao chép `.env.example` thành `.env` cho môi trường local và chỉ điền secret trong `.env`.
- Không commit `.env`, `.env.*`, private keys hoặc API keys thật. `.gitignore` loại trừ các file local này.
- Chạy `.\scripts\check-secrets.ps1 -IncludeWorkingTree` trước khi commit để quét cả file tracked và file local chưa track nhưng không bị ignore.
- CI chạy `.\scripts\check-secrets.ps1` khi push và pull request để quét toàn bộ file Git đang track.
- Khi workflow cần secret thật, lưu từng giá trị trong GitHub repository secrets và tham chiếu bằng `${{ secrets.SECRET_NAME }}`. Không ghi secret trực tiếp vào workflow.
- Dùng API key riêng theo môi trường và thu hồi key ngay nếu phát hiện đã commit nhầm.

### Pre-commit hooks

Cài Python development dependencies và Node lint dependencies trước:

```powershell
venv\Scripts\python.exe -m pip install -e ".[dev]"
npm install
```

Cài hook vào Git repository local:

```powershell
venv\Scripts\pre-commit.exe install
```

Hook sẽ chạy lint và quét secrets trước mỗi commit. Có thể chạy thủ công toàn bộ hook bằng lệnh:

```powershell
venv\Scripts\pre-commit.exe run --all-files
```

## TODO checklist và các câu hỏi còn mở

### TODO cho phần nền tảng

- [x] Tạo cấu trúc repo chuẩn: `agents/`, `schemas/`, `orchestrator/`, `pipelines/`, `render/`, `tests/`, `docs/`

- [x] Chuẩn hóa `README.md` là nguồn tài liệu chính

- [ ] Thêm quy ước export sang `docs/README.pdf` và `docs/README.docx`

- [x] Viết file `.env.example`

- [x] Thiết lập quản lý secrets cho local và CI

- [x] Chọn chiến lược versioning cho JSON schemas

- [x] Tạo rule lint cho JSON, Python/TypeScript, Markdown

- [x] Tạo pre-commit hooks

### TODO cho ingestion và extraction

- [x] Lập danh sách nguồn RSS/sitemap chính thức mảng AI/công nghệ (giới hạn trong Speech AI và Conversational AI): `docs/sources/speech-conversation-ai-sources.md`

- [x] Tạo `SourceConfig` schema: `schemas/v1/source-config.schema.json`

- [x] Viết connector RSS bằng `feedparser`

- [x] Viết connector sitemap/feed discovery

- [x] Tạo connector GDELT query theo chủ đề Speech AI và Conversation AI

- [x] Chuẩn hóa fetch timeout, retry, user-agent, robots awareness

- [x] Lưu raw HTML/feed payload vào object store

- [x] Tích hợp Trafilatura để extract text chính và metadata

- [ ] Tích hợp Playwright để chụp screenshot bài báo khi cần

- [ ] Viết canonical URL normalizer

- [ ] Viết ngôn ngữ phát hiện và chuẩn hóa timezone/ngày giờ

- [ ] Viết bộ lọc bài quá ngắn, bài gallery, bài forum không phù hợp

- [ ] Viết parser cho ngày publish bị thiếu hoặc format lạ

### TODO cho clustering, ranking và evidence

- [ ] Thiết kế schema `StoryCluster`

- [ ] Viết rule dedupe theo canonical URL

- [ ] Viết rule dedupe theo title similarity

- [ ] Viết rule cluster theo entity + event keywords + thời gian

- [x] Thiết kế scoring: recency, source quality, novelty, relevance, evidence availability

- [ ] Tạo blacklist cho clickbait/headline rác

- [ ] Thiết kế `EvidencePack` schema

- [ ] Ép mọi claim phải có `citations[]`

- [ ] Tạo danh sách từ/cụm từ cấm dùng khi không có bằng chứng

- [ ] Viết prompt/fn cho fact-check pass đầu

- [ ] Viết policy `needs_review`

- [ ] Tạo giao diện review đơn giản cho editor xác nhận top stories

### TODO cho script và scene planning

- [ ] Thiết kế `ScriptDraft` schema

- [x] Chốt format video 9:16 mặc định

- [ ] Tạo guideline hook 3–5 giây

- [ ] Tạo guideline narrative theo nhịp ngắn, rõ, ít mệnh đề phụ

- [ ] Tạo guideline không phóng đại/không suy diễn

- [ ] Thiết kế `ScenePlan` schema

- [ ] Định nghĩa loại scene: hook card, article screenshot, stock B-roll, quote card, source card, outro

- [ ] Thiết kế text budget cho từng scene

- [ ] Thiết kế subtitle segmentation rules

- [x] Thêm source card bắt buộc cho mọi scene dùng claim thực tế

- [ ] Tạo template motion và typography cho Shorts

### TODO cho asset finder

- [ ] Tạo connector Pexels API

- [ ] Tạo connector Unsplash API cho ảnh tĩnh

- [ ] Tạo rule ưu tiên screenshot nguồn trước stock

- [ ] Tạo rule fallback stock khi bài không có visual tốt

- [ ] Lưu license metadata đi kèm từng asset

- [ ] Tạo cache asset để tránh tải lại

- [ ] Viết bộ lọc asset theo orientation dọc

- [ ] Viết bộ lọc asset theo brand safety

- [ ] Tạo style guide cho icon, background, overlay

### TODO cho voice và audio

- [ ] Thiết kế `VoicePack` schema

- [x] Tích hợp edge-tts cho MVP

- [ ] Tích hợp một phương án TTS trả phí để A/B test chất lượng

- [ ] Chuẩn hóa speaking rate mặc định

- [ ] Viết từ điển pronunciation cho tên người/công ty/model

- [x] Sinh SRT ban đầu từ TTS

- [ ] Viết bước align subtitle timing

- [ ] Tạo rule nhạc nền thấp hơn voice

- [ ] Chuẩn hóa loudness sau render

### TODO cho render

- [x] Chọn core render engine: Remotion

- [x] Chọn backend encode: FFmpeg

- [x] Tạo composition `DailyTechNewsShort`

- [x] Tạo component subtitle burned-in

- [x] Tạo component headline/source card

- [ ] Tạo component asset layers và transitions

- [ ] Tạo safe-area rules cho Shorts/TikTok

- [ ] Tạo thumbnail frame selector

- [x] Tạo bước export MP4 + SRT + thumbnail + metadata JSON

- [ ] Tạo fallback render nếu thiếu asset ở một scene

### TODO cho QA và publish

- [ ] Thiết kế `QAReport` schema

- [x] Kiểm tra video duration trong ngưỡng mục tiêu

- [ ] Kiểm tra subtitle overflow

- [ ] Kiểm tra source card hiệu lực

- [ ] Kiểm tra asset missing

- [ ] Kiểm tra black frame / silent segment

- [ ] Kiểm tra loudness

- [x] Kiểm tra claim nào không có citation

- [ ] Kiểm tra disclosure AI cho từng platform

- [ ] Tạo `PublishPayload` schema

- [ ] Tích hợp YouTube upload flow

- [ ] Tích hợp TikTok flow nếu cần

- [ ] Mặc định publish ở chế độ private/unlisted trong giai đoạn đầu

- [ ] Tạo rollback checklist khi video publish sai

### TODO cho dữ liệu, logging và observability

- [ ] Khởi tạo SQLite với WAL

- [ ] Tạo FTS index cho articles và clusters

- [ ] Tạo bảng workflow runs

- [ ] Tạo bảng agent tasks

- [ ] Tạo bảng content lineage

- [ ] Tạo bảng asset licenses

- [ ] Tạo retention policy cho raw HTML, screenshots, audio, renders

- [ ] Gắn trace ID cho toàn bộ pipeline

- [ ] Tạo dashboard KPI cơ bản

- [ ] Gắn alert cho render fail, publish fail, thiếu stories, thiếu evidence

### TODO cho CI/CD và chất lượng

- [ ] Bật unit tests trong CI

- [ ] Bật schema validation tests trong CI

- [ ] Bật golden tests cho scene plan

- [ ] Bật snapshot tests cho vài frame render chuẩn

- [ ] Tạo end-to-end dry-run command

- [ ] Tạo fixture datasets cho regression

- [ ] Viết eval set cho ranking và script

- [ ] Viết mock connectors để test offline

- [ ] Tạo release workflow cho docs, README PDF/DOCX và build artifacts

- [ ] Cấu hình GitHub Actions concurrency để tránh đụng run

- [ ] Nếu render nặng, cấu hình self-hosted runner riêng

### TODO cho pháp lý, đạo đức và vận hành biên tập

- [ ] Soạn chính sách nguồn được phép sử dụng

- [ ] Soạn chính sách trích dẫn/paraphrase

- [ ] Soạn checklist disclosure AI cho từng nền tảng

- [ ] Soạn checklist review thủ công

- [ ] Soạn danh sách claim nhạy cảm cần nguồn chính thức

- [ ] Soạn chính sách asset license

- [ ] Soạn chính sách xóa dữ liệu và retention

- [ ] Soạn incident playbook khi video sai fact

- [ ] Soạn incident playbook khi asset vi phạm license

- [ ] Soạn quy trình tạm dừng auto publish

### Câu hỏi còn mở và giới hạn

- môi trường triển khai cuối cùng là VPS, laptop luôn bật, hay cloud runner;
- model chính xác cho từng agent;
- nền tảng publish ưu tiên là YouTube Shorts, TikTok hay chỉ nội bộ;
- có chấp nhận presenter/avatar hay chỉ montage + caption;
- mức “manual review” mong muốn là bắt buộc 100% hay chỉ ở step có cờ rủi ro;
- có cần tiếng Anh/đa ngôn ngữ ở giai đoạn đầu hay không.

Nếu phải chốt ngay cho một phiên bản đầu tiên có xác suất thành công cao, lựa chọn tốt nhất là: **typed multi-agent, SQLite WAL + FTS5, Feedparser + Trafilatura + Playwright, Remotion + FFmpeg, Pexels/Unsplash, edge-tts để thử nhanh và ElevenLabs/Google Cloud TTS khi lên production, có human review trước publish**. Đây là cấu hình giữ được sự cân bằng tốt nhất giữa chi phí, độ kiểm soát, độ tin cậy và khả năng tạo video gần với style Shorts công nghệ/AI.

## MVP v3

Mục tiêu MVP v3 là tạo được **1 video Shorts nội bộ dài khoảng 60-90 giây** từ dữ liệu bản tin thật về **Speech AI / voice-focused Conversational AI**, có voice, subtitle, source card, citation, metadata và file MP4 local. MVP v3 gộp MVP tối thiểu, MVP v1 và MVP v2 thành một pipeline multi-agent gọn hơn.

### Luồng tổng quát

```text
Ingestion -> Extraction -> Relevance Filter -> Database/Storage -> Ranking -> Script Writer -> Scene Planner -> Voice/Subtitle -> Render -> QA/Dry-run
```

### 1. Ingestion Agent

- [x] Giới hạn lần crawl đầu tiên chỉ lấy bài trong cửa sổ thời gian gần đây
- [x] Lưu cursor/checkpoint theo từng source gồm `last_successful_scan_at`, `last_seen_published_at` và `last_seen_item_id` nếu source hỗ trợ
- [x] Những lần crawl tự động tiếp theo chỉ lấy bài mới hơn cursor của source đó
- [x] Ghi log số candidate bị bỏ qua vì quá cũ hoặc đã nằm trước cursor
- [x] Thêm cơ chế backfill thủ công khi cần quét lại dữ liệu cũ hơn cửa sổ mặc định
- [x] Chuẩn hóa danh sách nguồn ưu tiên cho Speech AI / voice-focused Conversational AI
- [x] Thêm cấu hình bật/tắt source nhiễu ngay trong `config/sources.yaml`

### 2. Extraction Agent

- [x] Tích hợp Trafilatura để extract text chính và metadata
- [x] Thiết kế schema `ArticleLLMReviewPayload` cho đầu vào LLM gồm `article_id`, `source_id`, `url`, `canonical_url`, `title`, `summary`, `published_at`, `language`, `author`, `full_text`, `metadata` và `raw_payload_ref`
- [x] Gửi payload bài viết đầy đủ đã extract vào LLM relevance gate thay vì chỉ gửi đoạn `content_text` rút gọn
- [x] Tạo chiến lược cắt/trích nội dung có cấu trúc khi bài quá dài: giữ title, lead, headings, đoạn đầu, đoạn có keyword Speech/Conversational AI và metadata nguồn
- [x] Giới hạn token gửi sang LLM để kiểm soát chi phí
- [x] Chuẩn hóa output extraction để luôn có `title`, `summary`, `content_text`, `published_at`, `url`, `source_id` và `raw_payload_ref`
- [x] Thêm test/eval cho bài extract thiếu body, bài quá ngắn, bài chỉ có RSS summary và bài cần fallback metadata

### 3. Relevance Filter Agent

- [x] Thiết kế schema `ArticleRelevanceDecision`
- [x] Cập nhật prompt để LLM phân loại dựa trên `ArticleLLMReviewPayload` đầy đủ
- [x] Thêm `topic_scope`: `speech_ai`, `conversational_ai`, `both`, hoặc `out_of_scope`
- [x] Chỉ pass bài có `is_relevant=true`, `confidence` đạt ngưỡng tối thiểu và có ít nhất một `matched_evidence`
- [x] Reject bài chỉ nhắc AI chung chung, agent/tooling/model release/dev infra nếu không có liên hệ rõ với speech, voice, audio, TTS, ASR, chatbot hoặc conversational UX
- [x] Lưu `topic`, `confidence`, `reason` và `reject_reason` để audit/debug nguồn nhiễu
- [x] Làm rõ scope mới: Speech AI / Conversational AI ở đây ưu tiên các bài liên quan tới giọng nói, voice interface, speech recognition, TTS, audio AI, voice agent hoặc hội thoại bằng giọng nói
- [x] Ép LLM trả `decision`, `reason`, `matched_evidence[]`, `confidence`, `topic_scope` và `reject_reason` theo JSON schema cố định
- [x] Tạo eval set nhỏ gồm bài đúng Speech AI, đúng voice-focused Conversational AI, bài AI chung chung dễ lọt và bài không liên quan
- [x] Thêm metric theo source: số bài gửi LLM, số bài accepted, số bài rejected, acceptance rate và top reject reasons
- [x] Có chế độ fallback keyword filter cho local dev khi thiếu OpenAI key

### 4. Database / Storage

- [x] Chỉ insert article vào database sau khi đã qua LLM relevance gate
- [x] Lưu rejected candidates vào bảng/log riêng để debug nhưng không đưa vào ranking
- [x] Gắn metadata `relevance_decision_id` hoặc `relevance_decision` vào article đã pass
- [x] Lưu raw HTML/feed payload vào local object-store-compatible path
- [x] Lưu raw LLM response cho từng agent vào `data/llm-runs/<run_id>/<agent>/<item_id>.json`
- [x] Lưu prompt input rút gọn, model, latency, token/cost ước tính và validation result cho mỗi lần gọi LLM
- [x] Thêm retention policy cho raw payload, rejected candidates và LLM debug artifacts
- [x] Thêm command xem nhanh LLM run gần nhất để debug output kỳ lạ

### 5. Ranking Agent

- [x] Thiết kế scoring: recency, source quality, novelty, relevance, evidence availability
- [x] Ranking chỉ nhận các bài đã pass LLM relevance gate
- [x] Dùng `topic` và `confidence` từ LLM làm tín hiệu bổ sung cho relevance score
- [x] Ép mọi claim phải có `citations[]`
- [x] Cải thiện ranking để ưu tiên bài có `matched_evidence` rõ về voice/speech/conversation thay vì AI chung chung
- [x] Chuyển Ranking Agent sang LLM-first ranking, dùng LLM chọn bài đáng làm video nhất thay vì rule-based scoring
- [x] Thiết kế prompt ranking để LLM nhận các bài đã pass Relevance Filter Agent và chỉ được chọn bài nằm trong input
- [x] Tạo schema JSON cố định cho LLM ranking output gồm `article_id`, `rank`, `video_worthiness_score`, `topic_fit_score`, `newsworthiness_score`, `evidence_score`, `freshness_score`, `reason`, `best_angle` và `risks`
- [x] Giới hạn input ranking ở tối đa N bài đã pass relevance để kiểm soát token/cost nhưng không dùng rule-based scoring để chọn top cuối
- [x] Validate LLM ranking output: `article_id` phải tồn tại trong input, bài được chọn phải có `citations[]` và `matched_evidence`
- [x] Ghi raw LLM ranking run vào `data/llm-runs/<run_id>/ranking-agent/<item_id>.json`
- [x] Ghi kết quả LLM ranking vào `data/ranked-stories/latest.json` theo format hiện có để các agent sau không bị vỡ luồng
- [x] Thêm CLI/dashboard xem top stories trước khi render: title, source, score, topic, confidence, reason và citation
- [x] Thêm command xuất `data/ranked-stories/preview.md` để review thủ công nhanh
- [x] Thêm eval set cho ranking để đo precision của top 1/top 3

### 6. Script Writer Agent

- [x] Thiết kế `ScriptDraft` schema
- [x] Tạo generator `ScriptDraft` từ `data/ranked-stories/latest.json`
- [x] Thiết kế prompt tạo `ScriptDraft` từ `data/ranked-stories/latest.json`
- [x] Chỉ chọn 1 bài có `total_score` cao nhất để đưa vào video
- [x] Chia toàn bộ `content_text` của bài top 1 thành `content_chunks` để LLM viết script có chiều sâu hơn
- [x] Ép LLM chỉ được sử dụng dữ liệu từ bài viết đầu vào và citation đã lưu
- [x] Cấm LLM thêm số liệu, tên sản phẩm, kết luận hoặc bối cảnh không có trong bài viết
- [x] Bắt buộc mỗi claim trong `ScriptDraft` có `citations[]`
- [x] Validate `ScriptDraft` bằng JSON schema trước khi lưu
- [x] Lưu output vào `data/script-drafts/latest.json`
- [x] Chia script thành các section ngắn hơn để tránh subtitle quá dài
- [x] Chuẩn hóa cấu trúc video: hook -> bối cảnh -> điểm mới -> vì sao đáng chú ý -> kết
- [x] Thêm rule kiểm tra script không nói chung chung nếu bài viết có chi tiết cụ thể trong `content_chunks`
- [x] Lưu raw LLM response và normalized `ScriptDraft` để so sánh khi debug

### 7. Scene Planner Agent

- [x] Thiết kế `ScenePlan` schema
- [x] Chốt format video 9:16 mặc định
- [x] Tạo generator `ScenePlan` từ `data/script-drafts/latest.json`
- [x] Thiết kế prompt tạo `ScenePlan` từ `data/script-drafts/latest.json`
- [x] Bắt buộc mọi scene dùng claim thực tế phải có source card
- [x] Validate `ScenePlan` bằng JSON schema trước khi render
- [x] Lưu output vào `data/scene-plans/latest.json`
- [x] Cho render đọc `ScenePlan` thật thay vì default scene mẫu
- [x] Chia scene linh hoạt thành nhiều micro-scene để subtitle ngắn hơn
- [x] Align scene timing theo SRT để tiếng và hình khớp hơn
- [x] Thêm rule giới hạn số ký tự subtitle/on-screen text mỗi scene
- [x] Thêm preview/debug report cho scene duration, subtitle length và source card coverage

### 8. Voice / Subtitle Agent

- [x] Tích hợp edge-tts cho MVP
- [x] Sinh SRT ban đầu từ TTS
- [x] Tạo voice/SRT từ nội dung `ScriptDraft` thật thay vì text demo cố định
- [x] Thêm fallback voice khi edge-tts không nhận voice mặc định
- [x] Chuẩn hóa speaking rate mặc định
- [x] Viết từ điển pronunciation cho tên người/công ty/model
- [x] Thêm kiểm tra subtitle overflow theo từng scene

### 9. Render Agent

- [x] Chọn core render engine: Remotion
- [x] Chọn backend encode: FFmpeg
- [x] Tạo composition `DailyTechNewsShort`
- [x] Tạo component subtitle burned-in
- [x] Tạo component headline/source card
- [x] Tạo bước export MP4 + SRT + thumbnail + metadata JSON
- [x] Lưu artifact dữ liệu thật vào `data/script-drafts/latest.json` và `data/scene-plans/latest.json`
- [x] Thêm render preset cho demo nhanh và render chất lượng cao
- [x] Thêm metadata JSON đầy đủ gồm story id, source links, script id, scene plan id và render settings

### 10. QA / Dry-run Agent

- [x] Kiểm tra video duration trong ngưỡng mục tiêu
- [x] Kiểm tra claim nào không có citation
- [x] Tạo end-to-end dry-run command chạy từ crawl/filter/rank đến render MP4
- [x] Dry-run phải in ra summary: số candidate, accepted, rejected, top story, script sections, scenes, duration và output path
- [x] Fail pipeline nếu script/scene có claim không có citation hoặc citation không tồn tại trong ranked story gốc
- [x] Tạo fixture nhỏ gồm bài đúng Speech AI, đúng voice-focused Conversational AI và bài nhiễu để test end-to-end offline
- [x] Thêm command `npm run mvp:v3:dry-run`

### Cách chạy hiện tại

```powershell
npm run mvp:v3:dry-run
```

Chạy fixture offline để kiểm tra nhanh mà không gọi crawl, LLM, voice hoặc render:

```powershell
npm run mvp:v3:dry-run -- --fixture --skip-voice --skip-render
```

Chạy thủ công từng bước khi cần debug pipeline:

```powershell
.\scripts\run-worker.ps1 -Once
npm run mvp:rank
npm run mvp:v2:generate-script
npm run mvp:v3:generate-scene-plan
npm run mvp:generate-voice-text
npm run mvp:generate-voice
npm run mvp:align-scene-plan-timing
npm run qa:check-citations
npm run subtitles:check-overflow
npm run render:export -- --preset demo --srt data\voice-renders\latest.srt
npm run render:check-duration
```

### Kết quả mong muốn của MVP v3

- Database chỉ chứa bài đã qua relevance gate và có evidence rõ.
- Ranking chọn được top story đúng phạm vi voice/speech/conversation.
- Script tiếng Việt dựa trên dữ liệu bài viết thật, không thêm claim ngoài nguồn.
- Scene nhỏ, dễ xem, subtitle không chiếm quá nhiều màn hình.
- Video MP4 local có voice, subtitle, headline/source card, thumbnail, SRT và metadata JSON.
- Có log/debug artifact đủ để biết vì sao một bài được nhận, bị loại, được rank cao hoặc được đưa vào video.

## MVP v4 - Video phân tích chuyên sâu

Mục tiêu MVP v4 là tạo một video tiếng Việt dài **90-120 giây** từ duy nhất
bài viết top 1. Video mở đầu theo phong cách bản tin nhanh, sau đó giải thích
chuyên sâu nội dung công nghệ và kết thúc bằng tác động thực tế.

Video dự kiến gồm **15-22 scene**, mỗi scene dài khoảng **4-7 giây**. Pipeline
tự động kiểm tra và sửa nội dung tối đa hai lần, sau đó xuất preview để người
dùng duyệt trước khi tạo voice và render cuối.

### Luồng tổng quát

```text
Top 1 Ranked Story
-> Story Brief
-> Script Writer
-> Script Critic
-> Scene Planner
-> Visual Planner
-> AI Asset Generator
-> Content Review
-> Voice / Subtitle
-> Render
-> Video Content QA
```

### 1. Story Brief Agent

- [x] Thiết kế schema `StoryBrief` gồm sự kiện chính, bối cảnh, điểm mới,
  chi tiết quan trọng, số liệu, thực thể, tác động, rủi ro và citations
- [x] Tạo `StoryBrief` từ toàn bộ nội dung và metadata của bài viết top 1
- [x] Ép mọi dữ kiện trong `StoryBrief` phải liên kết với citation hợp lệ
- [x] Phân biệt dữ kiện từ bài viết, diễn giải được phép và thông tin không đủ bằng chứng
- [x] Validate `StoryBrief` trước khi chuyển sang Script Writer Agent
- [x] Lưu artifact vào `data/story-briefs/latest.json`

### 2. Script Writer Agent

- [x] Cập nhật mục tiêu độ dài script phù hợp video 90-120 giây
- [x] Viết script theo cấu trúc: hook nhanh -> bối cảnh -> giải thích chuyên
  sâu -> điểm mới -> tác động thực tế -> kết luận
- [x] Chỉ sử dụng nội dung từ `StoryBrief` và bài viết top 1
- [x] Bắt buộc sử dụng chi tiết cụ thể khi bài viết có số liệu, tên sản phẩm,
  công ty, nhân vật hoặc mô tả kỹ thuật
- [x] Chia script thành các narrative beat ngắn để hỗ trợ 15-22 scene
- [x] Giữ giọng văn tiếng Việt tự nhiên, dễ nghe và giải thích thuật ngữ khó
- [x] Ép mọi claim thực tế trong script phải có citations

#### Professional Script Pipeline

- [x] Thiết kế schema `NarrativeOutline` gồm thông điệp trung tâm, góc kể chuyện,
  câu hỏi dẫn dắt, narrative arc, chi tiết bắt buộc và mục tiêu của từng beat
- [x] Tạo Narrative Planner Agent để lập outline từ `StoryBrief` và bài viết top 1
  trước khi Script Writer bắt đầu viết
- [x] Cung cấp raw article đã làm sạch cho Narrative Planner và Script Writer;
  chia bài quá dài thành chunk có `chunk_id` và citation ổn định
- [x] Cấu hình model, timeout, retry và response-size limit riêng cho Narrative
  Planner, Script Writer, Script Critic và Professional Script Eval Agent
- [x] Validate outline chỉ sử dụng dữ kiện có citation và không bỏ sót chi tiết
  quan trọng trong `StoryBrief`
- [x] Validate `NarrativeOutline` có 6-8 beat lớn; tự sửa tối đa hai vòng và dừng
  pipeline nếu outline vẫn không hợp lệ
- [x] Yêu cầu mỗi narrative beat có vai trò rõ ràng, thông tin mới và câu chuyển
  tiếp `transition_in`/`transition_out` tự nhiên sang beat tiếp theo
- [x] Viết một bản narration liền mạch hoàn chỉnh từ outline trước khi chia thành
  15-22 narrative beat ngắn, mỗi beat giữ một ý hoàn chỉnh cho Scene Planner
- [x] Giữ một thông điệp trung tâm, góc kể chuyện và giọng văn nhất quán xuyên
  suốt toàn bộ script
- [x] Thêm rule chống lặp ý, liệt kê thông tin rời rạc và chuyển đoạn đột ngột
- [x] Thêm rule kiểm tra script khai thác đủ số liệu, thực thể, chi tiết kỹ thuật
  và tác động thực tế có trong nguồn
- [x] Thêm chỉ số editorial quality gồm narrative coherence, transition quality,
  information progression, voice consistency và professional tone
- [x] Kết hợp điểm Script Critic với tiêu chí cứng: thời lượng 90-120 giây,
  citations hợp lệ, đủ chi tiết cụ thể, không lặp ý và chuyển đoạn liền mạch
- [x] Cho Script Writer tự sửa tối đa hai vòng dựa trên critique có hướng dẫn
  sửa cụ thể theo từng beat
- [x] Tạo Professional Script Eval Agent chạy trước render; nếu chưa đạt thì yêu
  cầu thêm một vòng revision cuối
- [x] Sau vòng revision cuối chưa đạt, vẫn tiếp tục pipeline nhưng ghi
  `manual_review_required: true` và lý do cần duyệt thủ công
- [x] Lưu `NarrativeOutline`, narration trước khi chia beat, critique và lịch sử
  revision để so sánh khi debug
- [x] Lưu raw response, normalized output, validation, model, latency, token và
  cost của từng agent vào `data/llm-runs`
- [x] Tạo Professional Script Orchestrator và command
  `npm run mvp:v4:professional-script` để chạy toàn bộ flow, đồng thời giữ
  command riêng cho từng agent để debug
- [ ] In tiến trình, số vòng sửa, điểm chất lượng, token/cost và trạng thái duyệt
  thủ công khi chạy orchestrator
- [ ] Tạo LLM eval set gồm script rời rạc, chung chung, lặp ý và script chuyên
  nghiệp; chạy eval thật trước render cuối

### 3. Script Critic Agent

- [x] Thiết kế schema `ScriptCritique` gồm hook quality, specificity,
  grounding, clarity, repetition, pacing và citation coverage
- [x] Kiểm tra script có nói chung chung dù nguồn có chi tiết cụ thể hay không
- [x] Kiểm tra script có thêm claim, kết luận hoặc bối cảnh ngoài nguồn hay không
- [x] Kiểm tra cấu trúc bản tin nhanh kết hợp giải thích chuyên sâu
- [x] Tự động yêu cầu Script Writer sửa tối đa hai vòng khi chưa đạt tiêu chuẩn
- [x] Dừng vòng sửa và xuất cảnh báo nếu vẫn không đạt sau hai lần
- [x] Lưu raw critique và lịch sử sửa để debug

### 4. Scene Planner Agent

- [x] Cập nhật `ScenePlan` để hỗ trợ video 90-120 giây
- [x] Lập kế hoạch từ 15-22 scene, mỗi scene mục tiêu khoảng 4-7 giây
- [x] Ánh xạ từng narrative beat trong script sang một hoặc nhiều scene
- [x] Giới hạn lượng narration, subtitle và on-screen text của từng scene
- [x] Tránh giữ một bố cục hoặc visual quá lâu gây đơn điệu
- [x] Bắt buộc scene có claim thực tế phải có source card phù hợp
- [x] Validate tổng thời lượng scene nằm trong khoảng 90-120 giây

### 5. Visual Planner Agent

- [x] Thiết kế schema `VisualPlan` cho từng scene gồm visual intent, asset type,
  search query, source requirements, fallback strategy và license metadata
- [x] Đề xuất visual phù hợp từ ảnh bài viết, screenshot sản phẩm, logo, stock
  footage, biểu đồ, typography và motion graphic
- [x] Ưu tiên visual giúp giải thích nội dung thay vì chỉ mang tính trang trí
- [x] Không đề xuất visual tạo cảm giác như bằng chứng nếu nguồn không xác nhận
- [x] Giới hạn số scene liên tiếp dùng cùng một loại visual
- [x] Lưu output vào `data/visual-plans/latest.json`

### 6. AI Asset Generator

- [x] Thiết kế interface `ImageGenerationProvider`; dùng OpenAI làm provider mặc
  định cho MVP và cho phép thay provider sau này
- [x] Tạo một ảnh minh họa editorial/công nghệ riêng cho mỗi scene từ
  `VisualPlan`
- [x] Xây dựng prompt an toàn, không tái tạo khuôn mặt người thật, logo hoặc giao
  diện sản phẩm giả và không làm ảnh AI trông như bằng chứng sự kiện thật
- [x] Tạo tối đa 3 ảnh song song, retry tối đa 2 lần cho mỗi ảnh và làm sạch prompt
  để thử lại một lần khi provider từ chối
- [x] Liên kết asset với `scene_id`, `visual_intent`, prompt, provider và model
  tương ứng
- [x] Validate định dạng, kích thước, tỷ lệ khung hình, dung lượng và khả năng đọc
  asset; giữ nguyên tỷ lệ để Render Agent tự bố trí
- [x] Cache asset theo prompt hash, lưu asset theo từng run và dọn cache không còn
  được tham chiếu sau 30 ngày
- [x] Sinh file SVG/PNG fallback bằng code với typography, biểu đồ hoặc motion
  graphic khi tạo ảnh AI thất bại
- [x] Không làm pipeline thất bại chỉ vì thiếu visual phụ; luôn ghi warning và tiếp
  tục xử lý các scene khác
- [x] Theo dõi request, retry, latency và chi phí ước tính; tiếp tục tạo đủ ảnh khi
  vượt ngân sách dự kiến nhưng phải ghi cảnh báo
- [x] Tạo manifest tại `data/assets/latest-manifest.json`, đánh dấu rõ asset
  AI-generated, trạng thái validation, cache và fallback

### 7. Content Review

- [ ] Tạo preview gồm Story Brief, script, scene plan, visual plan và citations
- [ ] Hiển thị cảnh báo cho claim thiếu citation, visual AI thiếu validation hoặc
  fallback và scene có quá nhiều nội dung
- [ ] Cho phép duyệt hoặc từ chối kế hoạch trước khi tạo voice và render cuối
- [ ] Lưu trạng thái review cùng người duyệt, thời gian và ghi chú
- [ ] Chỉ cho pipeline tiếp tục khi preview được duyệt

### 8. Voice / Subtitle Agent

- [ ] Điều chỉnh speaking rate để narration 90-120 giây vẫn tự nhiên
- [ ] Sinh voice và subtitle sau khi Content Review được duyệt
- [ ] Tạo timestamp subtitle chi tiết để đồng bộ narration với từng scene
- [ ] Giới hạn mỗi subtitle khoảng 5-10 từ và tránh che visual quan trọng
- [ ] Nhấn mạnh từ khóa chính nhưng không lạm dụng hiệu ứng
- [ ] Cập nhật scene timing theo audio và subtitle thực tế

### 9. Render Agent

- [x] Render đầy đủ 15-22 scene từ `ScenePlan` và `VisualPlan` đã duyệt
- [x] Đọc asset manifest và hỗ trợ ảnh AI-generated, SVG/PNG fallback, biểu đồ,
  typography và motion graphic
- [x] Hiển thị source card rõ ràng nhưng không che nội dung chính
- [x] Thêm chuyển cảnh và chuyển động vừa đủ để giữ nhịp xem
- [x] Xuất MP4, SRT, thumbnail, metadata JSON và asset manifest
- [x] Ghi ID của story brief, script, critique, scene plan và visual plan vào metadata

### 10. Video Content QA Agent

- [ ] Thiết kế schema `VideoContentQAReport`
- [ ] Kiểm tra hook strength, specificity, grounding, narration clarity,
  pacing, visual variety và citation coverage
- [ ] Kiểm tra thời lượng video cuối nằm trong khoảng 90-120 giây
- [ ] Kiểm tra audio, subtitle, scene timing và visual có đồng bộ hay không
- [ ] Kiểm tra visual asset có manifest, trạng thái validation và nhãn AI-generated
  hợp lệ
- [ ] Kiểm tra source card xuất hiện đúng ở scene có claim thực tế
- [ ] Fail pipeline nếu có claim không có citation hoặc asset không rõ nguồn
- [ ] Lưu QA report vào `data/qa-reports/latest.json`

### 11. End-to-end MVP v4

- [ ] Thêm command `npm run mvp:v4:prepare-review` để chạy từ top story đến
  preview chờ duyệt
- [ ] Thêm command `npm run mvp:v4:render-approved` để tạo voice, render và QA
  sau khi preview được duyệt
- [ ] Thêm command `npm run mvp:v4:dry-run` dùng fixture offline
- [ ] In summary gồm top story, script duration, critic rounds, số scene,
  asset coverage, citation coverage, QA result và output path
- [ ] Tạo fixture end-to-end cho video 90-120 giây gồm đủ asset và trường hợp
  phải fallback visual

### Tiêu chí hoàn thành MVP v4

- Video chỉ sử dụng bài viết top 1 và phân tích đủ sâu nội dung bài.
- Video dài 90-120 giây, gồm 15-22 scene có nhịp dựng cân bằng.
- Script kết hợp bản tin nhanh và giải thích chuyên sâu, không nói chung chung.
- Mọi claim thực tế đều có citation hợp lệ từ bài viết gốc.
- Visual AI-generated đa dạng, có ích cho việc giải thích, không gây hiểu nhầm là
  bằng chứng thật và có manifest rõ ràng.
- Script Critic tự sửa tối đa hai lần trước khi yêu cầu review thủ công.
- Người dùng duyệt được toàn bộ nội dung và visual trước khi render cuối.
- Video cuối có voice, subtitle, source card, asset manifest và QA report.

### Decision log

- Chỉ sử dụng bài viết top 1 để có đủ chiều sâu cho video.
- Chọn phong cách kết hợp bản tin nhanh và giải thích chuyên sâu.
- Mục tiêu thời lượng video là 90-120 giây.
- Chọn nhịp dựng cân bằng với 15-22 scene, mỗi scene khoảng 4-7 giây.
- Visual Planner tự động lập kế hoạch và AI Asset Generator tạo một ảnh editorial
  riêng cho mỗi scene; khi tạo ảnh thất bại sẽ fallback sang SVG/PNG sinh bằng code.
- Script Critic và QA được tự sửa tối đa hai vòng, sau đó bắt buộc review thủ
  công trước khi tạo voice và render cuối.
