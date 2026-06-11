export const CRITIC_SCORE_WEIGHTS = {
  specificity: 0.2,
  clarity: 0.2,
  structure: 0.2,
  hook_quality: 0.15,
  pacing: 0.15,
  repetition: 0.1,
};

export const computeWeightedScore = (scores = {}) =>
  Math.round(
    Object.entries(CRITIC_SCORE_WEIGHTS).reduce(
      (total, [key, weight]) => total + Number(scores[key] || 0) * weight,
      0,
    ),
  );

export const applyDeterministicScoring = (critique) => {
  const llmWeightedTotal = Number(critique?.scores?.weighted_total || 0);
  const weightedTotal = computeWeightedScore(critique?.scores);
  const findings = [...(Array.isArray(critique?.findings) ? critique.findings : [])];
  if (Math.abs(llmWeightedTotal - weightedTotal) > 5) {
    findings.push({
      finding_id: "scoring_consistency_weighted_total",
      section_id: "script",
      category: "scoring_consistency",
      severity: "warning",
      message: `LLM weighted total ${llmWeightedTotal} differs from computed total ${weightedTotal}.`,
      source_evidence: [],
      suggested_revision: "Use the system-computed weighted total for the final decision.",
      must_fix: false,
    });
  }
  return {
    ...critique,
    scores: {...critique.scores, weighted_total: weightedTotal},
    findings,
  };
};
