export const RENDER_PRESETS = {
  demo: {
    name: "demo",
    width: 540,
    height: 960,
    fps: 30,
    codec: "h264",
    crf: 28,
    scale: 0.5,
    thumbnailFrame: 90,
  },
  "high-quality": {
    name: "high-quality",
    width: 1080,
    height: 1920,
    fps: 30,
    codec: "h264",
    crf: 18,
    scale: 1,
    thumbnailFrame: 90,
  },
};

export const DEFAULT_RENDER_PRESET = "high-quality";

export const resolveRenderPreset = (presetName = DEFAULT_RENDER_PRESET) => {
  const preset = RENDER_PRESETS[presetName];

  if (!preset) {
    throw new Error(`Unknown render preset: ${presetName}`);
  }

  return preset;
};
