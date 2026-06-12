const normalizeSpace = (value) => String(value || "").trim().replace(/\s+/g, " ");
const normalizedKey = (value) => normalizeSpace(value).toLocaleLowerCase("vi");

export const chunkRawArticle = (content, {maxCharacters = 12000} = {}) => {
  const text = normalizeSpace(content);
  if (!text) return [];
  const words = text.split(" ");
  const chunks = [];
  let current = "";
  for (const word of words) {
    const candidate = current ? `${current} ${word}` : word;
    if (current && candidate.length > maxCharacters) {
      chunks.push({chunk_id: `chunk_${chunks.length + 1}`, text: current});
      current = word;
    } else {
      current = candidate;
    }
  }
  if (current) chunks.push({chunk_id: `chunk_${chunks.length + 1}`, text: current});
  return chunks;
};

export const validateNarrativeOutline = (outline) => {
  const errors = [];
  const beats = Array.isArray(outline?.beats) ? outline.beats : [];
  if (beats.length < 6 || beats.length > 8) errors.push("NarrativeOutline must contain 6-8 beats.");
  const seenInformation = new Set();
  for (const beat of beats) {
    if (!normalizeSpace(beat?.transition_in) || !normalizeSpace(beat?.transition_out)) {
      errors.push(`Beat ${beat?.beat_id || "unknown"} requires transition_in and transition_out.`);
    }
    for (const information of beat?.new_information || []) {
      const key = normalizedKey(information);
      if (seenInformation.has(key)) {
        errors.push(`Beat ${beat?.beat_id || "unknown"} repeats new information.`);
      }
      seenInformation.add(key);
    }
    if (!Array.isArray(beat?.citation_ids) || beat.citation_ids.length === 0) {
      errors.push(`Beat ${beat?.beat_id || "unknown"} requires citations.`);
    }
  }
  return {ok: errors.length === 0, errors};
};

export const evaluateEditorialQuality = (script) => {
  const errors = [];
  const narration = normalizeSpace(script?.continuous_narration);
  if (!narration) errors.push("continuous_narration is required.");
  const sections = Array.isArray(script?.sections) ? script.sections : [];
  if (sections.length < 15 || sections.length > 22) {
    errors.push("Professional ScriptDraft must contain 15-22 complete-idea sections.");
  }
  const seen = new Set();
  for (const section of sections) {
    const key = normalizedKey(section?.narration);
    if (key && seen.has(key)) errors.push(`Section ${section?.section_id || "unknown"} repeated narration.`);
    seen.add(key);
  }
  const sectionNarration = normalizeSpace(sections.map((section) => section?.narration).join(" "));
  if (narration && sectionNarration && normalizedKey(narration) !== normalizedKey(sectionNarration)) {
    errors.push("continuous_narration must match the ordered section narration without loss.");
  }
  return {ok: errors.length === 0, errors};
};

const CORE_THRESHOLDS = {
  narrative_coherence: 8,
  grounding: 8,
  citation_coverage: 8,
  transition_quality: 7,
  specificity: 7,
  clarity: 7,
  pacing: 7,
  voice_consistency: 7,
  professional_tone: 7,
};

export const applyProfessionalEvalPolicy = (evaluation) => {
  const reasons = [...(evaluation?.manual_review_reasons || [])];
  for (const [name, threshold] of Object.entries(CORE_THRESHOLDS)) {
    if (Number(evaluation?.scores?.[name] ?? 0) < threshold) {
      reasons.push(`${name} is below ${threshold}/10.`);
    }
  }
  for (const error of evaluation?.hard_gate_errors || []) reasons.push(error);
  const uniqueReasons = [...new Set(reasons)];
  return {
    ...evaluation,
    status: uniqueReasons.length === 0 ? "pass" : "revision_required",
    manual_review_required: uniqueReasons.length > 0,
    manual_review_reasons: uniqueReasons,
  };
};
