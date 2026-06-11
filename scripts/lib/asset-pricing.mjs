const MODEL_PRICES_USD = {
  image: {
    "fixture:fixture-model": 0.001,
    "openai:gpt-image-1-mini": 0.02,
  },
  vision: {
    "fixture:fixture-vision-model": 0,
    "openai:gpt-4o-mini": 0.001,
  },
};

const parseOverride = (value, label) => {
  if (value === null || value === undefined || value === "") return null;
  const amount = Number(value);
  if (!Number.isFinite(amount) || amount < 0) {
    throw new Error(`${label} price override must be a non-negative number`);
  }
  return amount;
};

const resolvePrice = ({kind, provider, model, override}) => {
  const overrideAmount = parseOverride(override, kind);
  if (overrideAmount !== null) return {amount: overrideAmount, source: "override"};
  const amount = MODEL_PRICES_USD[kind][`${provider}:${model}`];
  return amount === undefined
    ? {amount: null, source: "unknown"}
    : {amount, source: "model_table"};
};

export const resolveAssetPricing = ({
  provider,
  imageModel,
  visionProvider,
  visionModel,
  budgetUsd = 0,
  imageOverrideUsd = null,
  visionOverrideUsd = null,
}) => {
  const image = resolvePrice({
    kind: "image",
    provider,
    model: imageModel,
    override: imageOverrideUsd,
  });
  const vision = resolvePrice({
    kind: "vision",
    provider: visionProvider,
    model: visionModel,
    override: visionOverrideUsd,
  });
  if (budgetUsd > 0 && (image.amount === null || vision.amount === null)) {
    throw new Error(
      `Cannot enforce asset budget because price is unknown for image ${provider}/${imageModel} or Vision ${visionProvider}/${visionModel}`,
    );
  }
  return {
    imageEstimatedCostUsd: image.amount || 0,
    imagePricingSource: image.source,
    visionEstimatedCostUsd: vision.amount || 0,
    visionPricingSource: vision.source,
  };
};
