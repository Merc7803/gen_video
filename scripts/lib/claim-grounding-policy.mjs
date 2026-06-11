const FACT_FIELDS = [
  "main_event",
  "context",
  "what_is_new",
  "important_details",
  "numbers",
  "entities",
  "impacts",
  "risks",
];

const collectFacts = (storyBrief) =>
  FACT_FIELDS.flatMap((field) => {
    const value = storyBrief?.[field];
    return Array.isArray(value) ? value : value ? [value] : [];
  });

const groundingFinding = (sectionId, claimId, message) => ({
  finding_id: `grounding_${sectionId}_${claimId}`.replace(/[^a-z0-9_-]+/gi, "_").toLowerCase(),
  section_id: sectionId,
  category: "grounding",
  severity: "critical",
  message,
  source_evidence: [],
  suggested_revision: "Remove the claim or map it to a supported StoryBrief fact and citation.",
  must_fix: true,
});

export const validateClaimGrounding = ({script, storyBrief, groundingReport}) => {
  const findings = [];
  const mappings = new Map(
    (script?.claim_mappings || []).map((mapping) => [mapping.claim_id, mapping]),
  );
  const facts = new Map(collectFacts(storyBrief).map((fact) => [fact.fact_id, fact]));
  const citations = new Set((storyBrief?.citations || []).map((citation) => citation.citation_id));
  const supportedPairs = new Set(
    (groundingReport?.results || [])
      .filter((result) => result.decision === "supported")
      .map((result) => `${result.fact_id}:${result.citation_id}`),
  );

  for (const section of script?.sections || []) {
    const sectionId = section.section_id || "missing_section";
    for (const claimId of section.claims_ref || []) {
      const mapping = mappings.get(claimId);
      if (!mapping) {
        findings.push(groundingFinding(sectionId, claimId, `Claim ${claimId} has no claim mapping.`));
        continue;
      }
      const fact = facts.get(mapping.fact_id);
      if (!fact) {
        findings.push(
          groundingFinding(sectionId, claimId, `Claim ${claimId} maps to unknown fact ${mapping.fact_id}.`),
        );
        continue;
      }
      const citationIds = Array.isArray(mapping.citation_ids) ? mapping.citation_ids : [];
      const invalidCitation = citationIds.find(
        (citationId) =>
          !citations.has(citationId) ||
          !(fact.citations || []).includes(citationId) ||
          !supportedPairs.has(`${mapping.fact_id}:${citationId}`),
      );
      if (citationIds.length === 0 || invalidCitation) {
        findings.push(
          groundingFinding(
            sectionId,
            claimId,
            `Claim ${claimId} is not backed by a supported StoryBrief fact/citation pair.`,
          ),
        );
      }
    }
  }

  return {ok: findings.length === 0, findings};
};
