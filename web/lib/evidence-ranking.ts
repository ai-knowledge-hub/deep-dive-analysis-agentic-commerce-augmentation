import type { EvidenceAnalyzeResponse } from "./types";

// Only rank products returned for this intent. Confidence is a separate measure.
export function rankEvidence(analysis: EvidenceAnalyzeResponse) {
  const evidenceProducts = analysis.evidence_products ?? [];
  const scoreMap = new Map(
    analysis.alignment_scores?.map((score) => [score.product_id, score]),
  );
  const normalizedEvidenceProducts = evidenceProducts.map((product) => {
    const score = scoreMap.get(product.id);
    const metadata = {
      ...(product.metadata ?? {}),
      alignment_score: score?.score ?? product.metadata?.alignment_score,
      alignment_reasoning:
        score?.alignment_reasoning ?? product.metadata?.alignment_reasoning,
    };
    const name = product.name?.trim() ? product.name : product.description || "Unnamed product";
    const description =
      product.description?.trim() || product.raw_text || product.name;
    return {
      ...product,
      name,
      description,
      metadata,
    };
  });
  const sortedScores = normalizedEvidenceProducts.flatMap((product) => {
    const score = product.metadata.alignment_score;
    if (typeof score !== "number" || !Number.isFinite(score)) return [];
    return [{ ...scoreMap.get(product.id), product_id: product.id, score }];
  }).sort((a, b) => b.score - a.score);
  const positions = new Map(sortedScores.map((score, index) => [score.product_id, index]));
  const last = sortedScores.length;
  normalizedEvidenceProducts.sort(
    (a, b) => (positions.get(a.id) ?? last) - (positions.get(b.id) ?? last),
  );
  return { normalizedEvidenceProducts, positions, sortedScores, scoreMap };
}
