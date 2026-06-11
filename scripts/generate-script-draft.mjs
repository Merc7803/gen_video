import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";

const DEFAULT_INPUT_PATH = "data/ranked-stories/latest.json";
const DEFAULT_OUTPUT_PATH = "data/script-drafts/latest.json";
const MAX_STORIES = 3;
const TARGET_DURATION_SEC = 60;

const parseArgs = (argv) => {
  const options = {
    inputPath: DEFAULT_INPUT_PATH,
    outputPath: DEFAULT_OUTPUT_PATH,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];

    if (arg === "--input") {
      options.inputPath = argv[index + 1];
      index += 1;
    } else if (arg === "--output") {
      options.outputPath = argv[index + 1];
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  if (!options.inputPath || !options.outputPath) {
    throw new Error("Missing input or output path");
  }

  return options;
};

const readJson = (filePath) => JSON.parse(readFileSync(path.resolve(filePath), "utf-8"));

const normalizeUrl = (value) => {
  if (typeof value !== "string") {
    return null;
  }

  const normalized = value.trim().replace(/\s+/g, "");

  try {
    const url = new URL(normalized);
    if (url.protocol !== "https:" && url.protocol !== "http:") {
      return null;
    }

    return url.toString();
  } catch {
    return null;
  }
};

const normalizeText = (value, fallback, maxLength) => {
  const text = typeof value === "string" && value.trim() ? value.trim() : fallback;
  return text.slice(0, maxLength);
};

const toStoryId = (story, index) => {
  const rawId = story.article_id ?? story.story_id ?? `story_${index + 1}`;
  const normalized = String(rawId)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");

  return normalized ? `story_${normalized}`.slice(0, 120) : `story_${index + 1}`;
};

const toCitation = (story) => {
  const url = normalizeUrl(story.url);
  const sourceId = normalizeText(story.source_id, "", 120);
  const title = normalizeText(story.title, "", 300);

  if (!url || !sourceId || !title) {
    return null;
  }

  return {url, source_id: sourceId, title};
};

const toNarration = (story, index) => {
  const headline = normalizeText(story.title, `Tin AI ${index + 1}`, 160);
  const reasons = Array.isArray(story.reasons) ? story.reasons.filter(Boolean).join("; ") : "";
  const reasonText = reasons ? ` Lý do được chọn: ${reasons}.` : "";

  return `Tin thứ ${index + 1}: ${headline}. Đây là một bản tin liên quan tới Speech AI hoặc Conversational AI được hệ thống xếp hạng từ dữ liệu nguồn thật.${reasonText}`;
};

const buildScriptDraft = (rankedStories) => {
  const stories = Array.isArray(rankedStories.stories) ? rankedStories.stories : [];
  const sections = [];
  const sourceLinks = [];
  const claimMappings = [];

  for (const story of stories) {
    if (sections.length >= MAX_STORIES) {
      break;
    }

    const citation = toCitation(story);
    if (!citation) {
      continue;
    }

    const sectionNumber = sections.length + 1;
    sections.push({
      section_id: `section_${sectionNumber}`,
      story_id: toStoryId(story, sectionNumber - 1),
      headline: normalizeText(story.title, `Tin AI ${sectionNumber}`, 160),
      narration: toNarration(story, sectionNumber - 1),
      claims_ref: [`claim_${sectionNumber}`],
      citations: [citation],
    });
    claimMappings.push({
      claim_id: `claim_${sectionNumber}`,
      fact_id: `claim_${sectionNumber}`,
      citation_ids: [`citation_${sectionNumber}`],
    });
    sourceLinks.push(citation.url);
  }

  if (sections.length === 0) {
    throw new Error("No valid ranked stories with complete citations were found");
  }

  if (sections.length < MAX_STORIES) {
    console.warn(`Only ${sections.length} valid ranked story/stories found for ScriptDraft`);
  }

  return {
    schema_version: "1",
    script_id: "script_mvp_latest",
    language: "vi",
    target_duration_sec: TARGET_DURATION_SEC,
    hook: "Ba tin Speech AI và Conversational AI đáng chú ý hôm nay, được chọn từ dữ liệu bản tin thật.",
    sections,
    closing: "Theo dõi để cập nhật nhanh các chuyển động mới nhất của AI giọng nói và AI hội thoại.",
    source_links: [...new Set(sourceLinks)],
    claim_mappings: claimMappings,
  };
};

const main = () => {
  const options = parseArgs(process.argv.slice(2));
  const outputPath = path.resolve(options.outputPath);
  const scriptDraft = buildScriptDraft(readJson(options.inputPath));

  mkdirSync(path.dirname(outputPath), {recursive: true});
  writeFileSync(outputPath, `${JSON.stringify(scriptDraft, null, 2)}\n`, "utf-8");
  console.log(`Generated ScriptDraft with ${scriptDraft.sections.length} section(s): ${options.outputPath}`);
};

try {
  main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
}
