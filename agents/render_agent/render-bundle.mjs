import {copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";
import {createHash, randomUUID} from "node:crypto";

const TRANSITIONS = ["fade", "slide_left", "crossfade", "slide_up"];
const MOTIONS = ["slow_zoom", "gentle_pan_left", "gentle_pan_right", "float_up"];
const SUPPORTED_ASSET_FORMATS = new Set(["png", "svg"]);

const readJson = (filePath, label) => {
  if (!filePath || !existsSync(filePath)) {
    throw new Error(`${label} file not found: ${filePath ?? "(missing)"}`);
  }
  return JSON.parse(readFileSync(filePath, "utf-8"));
};

const artifactId = (filePath, field) => readJson(filePath, field)?.[field] ?? null;

const safeAssetName = (sceneId, format) =>
  `${String(sceneId).replaceAll(/[^a-zA-Z0-9_-]/g, "_")}.${format}`;

const publicPathFor = (destination) => {
  const publicRoot = path.resolve("public");
  const relative = path.relative(publicRoot, destination);
  return relative.startsWith("..") ? destination.replaceAll("\\", "/") : relative.replaceAll("\\", "/");
};

const assetIsUsable = (asset) => {
  const format = String(asset?.format ?? "").toLowerCase();
  return (
    asset?.status !== "failed" &&
    asset?.validation?.ok === true &&
    SUPPORTED_ASSET_FORMATS.has(format) &&
    typeof asset?.local_path === "string" &&
    existsSync(asset.local_path)
  );
};

const fallbackTypeFor = (visual) => {
  const type = String(visual?.asset_type ?? "");
  if (["chart", "typography", "motion_graphic"].includes(type)) {
    return type;
  }
  return "typography";
};

const buildVisual = ({asset, publicAssetsDir, sceneId, visual, warnings}) => {
  const fallbackType = fallbackTypeFor(visual);
  if (!assetIsUsable(asset)) {
    warnings.push(`${sceneId}: asset missing or invalid; using ${fallbackType} fallback`);
    return {
      type: fallbackType,
      intent: visual?.visual_intent ?? "",
      fallback_type: fallbackType,
    };
  }

  const format = String(asset.format).toLowerCase();
  const assetName = safeAssetName(sceneId, format);
  const destination = path.resolve(publicAssetsDir, assetName);
  mkdirSync(path.dirname(destination), {recursive: true});
  copyFileSync(asset.local_path, destination);

  return {
    type: asset.generation_method === "ai_image" ? "ai_image" : format,
    intent: visual?.visual_intent ?? asset.visual_intent ?? "",
    asset_id: asset.asset_id ?? null,
    public_path: publicPathFor(destination),
    checksum_sha256: asset.checksum_sha256 ?? null,
    fallback_type: fallbackType,
  };
};

const sourceCardFor = (scene) => {
  if (!scene.source_card) {
    return null;
  }
  return {
    ...scene.source_card,
    required: Array.isArray(scene.claims_ref) && scene.claims_ref.length > 0,
    position: "bottom_safe",
  };
};

export const buildRenderBundle = ({
  assetManifestPath,
  critiquePath,
  outputPath,
  publicAssetsDir,
  scenePlanPath,
  scriptDraftPath,
  storyBriefPath,
  visualPlanPath,
}) => {
  const scenePlan = readJson(scenePlanPath, "ScenePlan");
  const visualPlan = readJson(visualPlanPath, "VisualPlan");
  const assetManifest = readJson(assetManifestPath, "AssetManifest");
  const warnings = [];
  const visuals = new Map((visualPlan.scenes ?? []).map((visual) => [visual.scene_id, visual]));
  const assets = new Map((assetManifest.assets ?? []).map((asset) => [asset.scene_id, asset]));
  const scenes = Array.isArray(scenePlan.scenes) ? scenePlan.scenes : [];
  const durationSeconds = scenes.reduce(
    (maximum, scene) => Math.max(maximum, Number(scene.end_sec) || 0),
    0,
  );

  if (scenes.length < 15 || scenes.length > 22) {
    warnings.push(`ScenePlan has ${scenes.length} scenes; expected 15-22 scenes`);
  }
  if (durationSeconds < 90 || durationSeconds > 120) {
    warnings.push(`ScenePlan duration is ${durationSeconds} seconds; expected 90-120 seconds`);
  }

  const bundle = {
    schema_version: "1",
    render_bundle_id: `render_bundle_${randomUUID()}`,
    created_at: new Date().toISOString(),
    artifact_ids: {
      story_brief_id: artifactId(storyBriefPath, "story_brief_id"),
      script_id: artifactId(scriptDraftPath, "script_id") ?? scenePlan.script_id ?? null,
      critique_id: artifactId(critiquePath, "critique_id"),
      scene_plan_id: scenePlan.scene_plan_id ?? null,
      visual_plan_id: visualPlan.visual_plan_id ?? null,
      asset_manifest_run_id: assetManifest.run_id ?? null,
    },
    video_format: scenePlan.video_format ?? {fps: 30},
    duration_sec: durationSeconds,
    scenes: scenes.map((scene, index) => {
      const sceneId = scene.scene_id ?? `scene_${index + 1}`;
      const claimsRef = Array.isArray(scene.claims_ref) ? scene.claims_ref : [];
      if (claimsRef.length > 0 && !scene.source_card) {
        warnings.push(`${sceneId}: factual scene is missing source card`);
      }
      return {
        scene_id: sceneId,
        start_sec: scene.start_sec,
        end_sec: scene.end_sec,
        narration: scene.subtitle_text ?? "",
        subtitle_text: scene.subtitle_text ?? "",
        on_screen_text: Array.isArray(scene.on_screen_text) ? scene.on_screen_text : [],
        claims_ref: claimsRef,
        visual: buildVisual({
          asset: assets.get(sceneId),
          publicAssetsDir,
          sceneId,
          visual: visuals.get(sceneId),
          warnings,
        }),
        source_card: sourceCardFor(scene),
        transition: TRANSITIONS[index % TRANSITIONS.length],
        motion: MOTIONS[index % MOTIONS.length],
      };
    }),
    warnings,
  };

  mkdirSync(path.dirname(path.resolve(outputPath)), {recursive: true});
  writeFileSync(outputPath, `${JSON.stringify(bundle, null, 2)}\n`, "utf-8");
  return bundle;
};

export const checksumFile = (filePath) =>
  createHash("sha256").update(readFileSync(filePath)).digest("hex");
