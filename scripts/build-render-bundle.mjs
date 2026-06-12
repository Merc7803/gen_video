import path from "node:path";
import {fileURLToPath} from "node:url";

import {buildRenderBundle} from "../agents/render_agent/render-bundle.mjs";

const DEFAULTS = {
  scenePlanPath: "data/scene-plans/latest.json",
  visualPlanPath: "data/visual-plans/latest.json",
  assetManifestPath: "data/assets/latest-manifest.json",
  storyBriefPath: "data/story-briefs/latest.json",
  scriptDraftPath: "data/script-drafts/latest.json",
  critiquePath: "data/script-critiques/latest.json",
  publicAssetsDir: "public/mvp/render-assets",
  outputPath: "data/render-bundles/latest.json",
};

const parseArgs = (argv) => {
  const options = {...DEFAULTS};
  const mappings = {
    "--scene-plan": "scenePlanPath",
    "--visual-plan": "visualPlanPath",
    "--asset-manifest": "assetManifestPath",
    "--story-brief": "storyBriefPath",
    "--script-draft": "scriptDraftPath",
    "--script-critique": "critiquePath",
    "--public-assets-dir": "publicAssetsDir",
    "--output": "outputPath",
  };

  for (let index = 0; index < argv.length; index += 2) {
    const field = mappings[argv[index]];
    if (!field || !argv[index + 1]) {
      throw new Error(`Unknown or incomplete argument: ${argv[index]}`);
    }
    options[field] = argv[index + 1];
  }
  return options;
};

export const main = (argv = process.argv.slice(2)) => {
  const bundle = buildRenderBundle(parseArgs(argv));
  for (const warning of bundle.warnings) {
    console.warn(`[render-bundle] warning: ${warning}`);
  }
  console.log(
    `[render-bundle] wrote ${bundle.scenes.length} scenes to ${DEFAULTS.outputPath}`,
  );
};

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  try {
    main();
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exit(1);
  }
}

