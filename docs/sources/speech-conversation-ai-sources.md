# Nguồn tin Speech AI và Conversational AI cho MVP

## Mục tiêu

Danh sách này là nguồn tài liệu chuẩn trong giai đoạn MVP. Phạm vi chỉ gồm tin về Speech AI và Conversational AI để phục vụ pipeline sản xuất một video mỗi ngày. Đây chưa phải cấu hình runtime và chưa thay thế `SourceConfig` schema.

## Phạm vi nội dung

Các chủ đề được phép thu thập:

- speech recognition, ASR, transcription và speech analytics;
- text-to-speech, voice cloning, speech-to-speech và dubbing;
- conversational AI, chatbot, voice agent và realtime API;
- contact center AI và ứng dụng hội thoại thực tế;
- nghiên cứu, benchmark, safety, privacy và chính sách liên quan trực tiếp.

Với feed rộng, connector sau này phải lọc theo các chủ đề trên trước khi tạo article candidate.

## Quy ước

| Trường | Giá trị |
| --- | --- |
| `tier` | `official`, `trade_press`, `community_discovery` |
| `language` | `en`, `vi` |
| `topics` | `speech_ai`, `conversational_ai`, hoặc cả hai |
| `discovery_method` | `rss`, `sitemap`, `html_discovery` |
| `evidence_policy` | `claim_source`, `verify_important_claims`, `discovery_only` |
| `status` | `active`, `manual_review`, `disabled` |

`active` nghĩa là endpoint RSS/XML đã phản hồi thành công khi kiểm tra ngày 2026-06-02. `manual_review` nghĩa là nguồn có giá trị nhưng connector cần xác nhận selector HTML, robots policy, redirect hoặc khả năng truy cập trước khi bật.

## Danh sách nguồn

### Nguồn chính thức

| Nguồn | Ngôn ngữ | Chủ đề | Phương thức | URL | Evidence | Trạng thái | Ghi chú |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OpenAI News | `en` | cả hai | `rss` | <https://openai.com/news/rss.xml> | `claim_source` | `active` | Feed rộng; lọc audio, speech, realtime và voice agent. |
| AWS Machine Learning Blog: Amazon Polly | `en` | cả hai | `rss` | <https://aws.amazon.com/blogs/machine-learning/category/artificial-intelligence/amazon-polly/feed/> | `claim_source` | `active` | Ưu tiên TTS realtime và ứng dụng hội thoại. |
| Google Cloud AI & Machine Learning Blog | `en` | cả hai | `html_discovery` | <https://cloud.google.com/blog/products/ai-machine-learning> | `claim_source` | `manual_review` | Lọc Speech-to-Text, Text-to-Speech, Dialogflow và contact center AI. |
| Microsoft Azure AI Foundry Blog | `en` | cả hai | `html_discovery` | <https://techcommunity.microsoft.com/category/ai/blog/azure-ai-services-blog> | `claim_source` | `manual_review` | Lọc Azure AI Speech; kiểm tra truy cập vì endpoint có thể chặn crawler. |
| ElevenLabs Blog | `en` | cả hai | `html_discovery` | <https://elevenlabs.io/blog> | `claim_source` | `manual_review` | Theo dõi TTS, STT, dubbing và ElevenAgents. |
| Deepgram Learn | `en` | cả hai | `html_discovery` | <https://deepgram.com/learn> | `claim_source` | `manual_review` | Theo dõi STT, TTS, speech analytics và voice agents. |
| AssemblyAI Blog | `en` | cả hai | `html_discovery` | <https://www.assemblyai.com/blog> | `claim_source` | `manual_review` | Theo dõi transcription, streaming STT và voice agents. |
| Speechmatics Articles and News | `en` | `speech_ai` | `html_discovery` | <https://www.speechmatics.com/company/articles-and-news/articles> | `claim_source` | `manual_review` | Theo dõi ASR, realtime transcription và voice AI. |
| Cartesia Blog | `en` | cả hai | `html_discovery` | <https://cartesia.ai/blog> | `claim_source` | `manual_review` | Theo dõi low-latency TTS, STT và voice agent platform. |
| Retell AI Blog | `en` | `conversational_ai` | `html_discovery` | <https://www.retellai.com/blog> | `claim_source` | `manual_review` | Theo dõi voice agent và call automation. |

### Báo và nguồn chuyên ngành

| Nguồn | Ngôn ngữ | Chủ đề | Phương thức | URL | Evidence | Trạng thái | Ghi chú |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Voicebot.ai | `en` | cả hai | `rss` | <https://voicebot.ai/feed/> | `verify_important_claims` | `active` | Nguồn chuyên ngành conversational AI, voice AI và synthetic media. |
| Speech Technology Magazine | `en` | `speech_ai` | `rss` | <https://feeds.infotoday.com/SpeechTechMag-AllArticles> | `verify_important_claims` | `manual_review` | Trang RSS chính thức công bố feed nhưng cần kiểm tra lại TLS từ crawler. |
| TechCrunch AI | `en` | cả hai | `rss` | <https://techcrunch.com/tag/artificial-intelligence/feed/> | `verify_important_claims` | `active` | Feed rộng; chỉ giữ bài đúng phạm vi. |
| VentureBeat AI | `en` | cả hai | `rss` | <https://venturebeat.com/category/ai/feed> | `verify_important_claims` | `active` | Feed rộng; chỉ giữ bài đúng phạm vi. |

### Nguồn tiếng Việt

| Nguồn | Ngôn ngữ | Chủ đề | Phương thức | URL | Evidence | Trạng thái | Ghi chú |
| --- | --- | --- | --- | --- | --- | --- | --- |
| VnExpress Số hóa | `vi` | cả hai | `rss` | <https://vnexpress.net/rss/so-hoa.rss> | `verify_important_claims` | `active` | Feed rộng; lọc AI giọng nói, chatbot và trợ lý ảo. |
| VietNamNet Công nghệ | `vi` | cả hai | `rss` | <https://vietnamnet.vn/rss/cong-nghe.rss> | `verify_important_claims` | `active` | Feed rộng; lọc theo phạm vi MVP. |
| Tuổi Trẻ Nhịp sống số | `vi` | cả hai | `rss` | <https://tuoitre.vn/rss/nhip-song-so.rss> | `verify_important_claims` | `active` | Feed rộng; lọc theo phạm vi MVP. |

### Nghiên cứu và cộng đồng

| Nguồn | Ngôn ngữ | Chủ đề | Phương thức | URL | Evidence | Trạng thái | Ghi chú |
| --- | --- | --- | --- | --- | --- | --- | --- |
| arXiv Computational Linguistics | `en` | cả hai | `rss` | <https://export.arxiv.org/rss/cs.CL> | `claim_source` | `active` | Feed nghiên cứu rộng; lọc speech, dialogue và conversational agent. |
| Hugging Face Blog | `en` | cả hai | `rss` | <https://huggingface.co/blog/feed.xml> | `discovery_only` | `active` | Lọc audio, speech, ASR, TTS và conversational agent. |
| Reddit r/LocalLLaMA | `en` | `conversational_ai` | `rss` | <https://www.reddit.com/r/LocalLLaMA/.rss> | `discovery_only` | `active` | Chỉ phát hiện chủ đề; không dùng trực tiếp cho claim. |
| Reddit r/MachineLearning | `en` | cả hai | `rss` | <https://www.reddit.com/r/MachineLearning/.rss> | `discovery_only` | `active` | Chỉ phát hiện chủ đề nghiên cứu; xác minh bằng paper hoặc nguồn chính thức. |

## Vận hành và độ tin cậy

- Ưu tiên `rss`, sau đó `sitemap`; chỉ dùng `html_discovery` sau khi review.
- Kiểm tra health endpoint hằng ngày.
- Cảnh báo sau 3 lần lỗi liên tiếp và chuyển nguồn sang `manual_review`.
- Không tự động fallback từ RSS sang HTML discovery nếu chưa được duyệt.
- Rà soát danh sách thủ công mỗi tháng để loại nguồn kém chất lượng.
- Không crawl nội dung sau đăng nhập hoặc dữ liệu cá nhân.
- Tôn trọng robots policy, timeout và rate limit của từng nguồn.
- Claim quan trọng phải ưu tiên nguồn chính thức hoặc được xác minh chéo.

## Decision Log

- Giới hạn danh sách trong Speech AI và Conversational AI thay vì toàn bộ tin AI.
- Dùng 21 nguồn tiếng Anh và tiếng Việt để đủ độ phủ cho MVP nhưng vẫn dễ bảo trì.
- Chia nguồn thành `official`, `trade_press` và `community_discovery`.
- Chỉ dùng nguồn cộng đồng để phát hiện chủ đề.
- Cho phép HTML discovery cho nguồn giá trị cao nhưng yêu cầu review trước khi bật.
