import {copyFileSync, existsSync, mkdirSync} from "node:fs";
import path from "node:path";

const DEFAULT_SCRIPT_FIXTURE = "fixtures/mvp/script-draft.json";
const DEFAULT_SCENE_FIXTURE = "fixtures/mvp/scene-plan.json";
const DEFAULT_SCRIPT_OUTPUT = "data/script-drafts/latest.json";
const DEFAULT_SCENE_OUTPUT = "data/scene-plans/latest.json";

const parseArgs = (argv) => {
  const options = {
    scriptFixture: DEFAULT_SCRIPT_FIXTURE,
    sceneFixture: DEFAULT_SCENE_FIXTURE,
    scriptOutput: DEFAULT_SCRIPT_OUTPUT,
    sceneOutput: DEFAULT_SCENE_OUTPUT,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];

    if (arg === "--script-fixture") {
      options.scriptFixture = argv[index + 1];
      index += 1;
    } else if (arg === "--scene-fixture") {
      options.sceneFixture = argv[index + 1];
      index += 1;
    } else if (arg === "--script-output") {
      options.scriptOutput = argv[index + 1];
      index += 1;
    } else if (arg === "--scene-output") {
      options.sceneOutput = argv[index + 1];
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  if (
    !options.scriptFixture ||
    !options.sceneFixture ||
    !options.scriptOutput ||
    !options.sceneOutput
  ) {
    throw new Error("Invalid MVP fixture bootstrap options");
  }

  return options;
};

const copyFixture = (sourcePath, destinationPath) => {
  const source = path.resolve(sourcePath);
  const destination = path.resolve(destinationPath);

  if (!existsSync(source)) {
    throw new Error(`MVP fixture not found: ${sourcePath}`);
  }

  mkdirSync(path.dirname(destination), {recursive: true});
  copyFileSync(source, destination);
};

const main = () => {
  const options = parseArgs(process.argv.slice(2));

  copyFixture(options.scriptFixture, options.scriptOutput);
  copyFixture(options.sceneFixture, options.sceneOutput);

  console.log(
    `Bootstrapped MVP fixtures to ${options.scriptOutput} and ${options.sceneOutput}`,
  );
};

try {
  main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
}
