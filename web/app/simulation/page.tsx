"use client";

import React, {
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { rankEvidence } from "../../lib/evidence-ranking";
import { useAppUser } from "../../lib/auth";
import type {
  EvidenceAnalyzeResponse,
  SimulationLesson,
  SimulationOptimizeResponse,
  SimulationProduct,
  SimulationRetestResponse,
  SimulationRunResponse,
  SimulationRunSummary,
  SessionSummary,
  ConversationResponse,
  Experiment,
} from "../../lib/types";
import {
  listSimulationLessons,
  listSimulationRuns,
  optimizeSimulation,
  retestSimulation,
  runSimulation,
  getSimulationRun,
  getConversationSnapshot,
  requestBrandTone,
  updateSimulationTone,
  listProductsByBrand,
  getBrand,
  attachSimulationProduct,
  listConversationSessions,
  deleteConversationSession,
  deleteExperiment,
  deleteSimulationRun,
  listExperiments,
} from "../../lib/api";
import { Sidebar } from "../../components/layout/Sidebar";
import { LabGuide } from "../../components/layout/LabGuide";
import { focusSection } from "../../components/layout/SectionLinks";
import { DetailHeader } from "../../components/layout/DetailHeader";
import { HistoryDrawer } from "../../components/layout/HistoryDrawer";
import { SimulationPanel } from "../../components/simulation/SimulationPanel";
import { SimulationHistory } from "../../components/simulation/SimulationHistory";
import { SimulationLessons } from "../../components/simulation/SimulationLessons";
import { useTenant } from "../../components/tenant/TenantProvider";
import { buildExperimentHref, buildSimulationHref, buildValidationHref } from "../../lib/routes";
import { buildTenantStorageKey } from "../../lib/storage";

function filterProductsForBrand(
  products: SimulationProduct[],
  activeBrandId: string | null,
): SimulationProduct[] {
  if (!activeBrandId) return products;
  return products.filter((product) => {
    if (typeof product.brand_id === "string" && product.brand_id === activeBrandId) {
      return true;
    }
    return product.source === "catalog";
  });
}

function simulationGuidance(state: {
  hasScenario: boolean;
  hasProducts: boolean;
  dirty: boolean;
  hasRun: boolean;
  selected: string | null;
  hasGap: boolean;
  copy: boolean;
  optimized: boolean;
  retested: boolean;
}) {
  if (!state.hasScenario) return {
    title: "Describe the buyer’s question", label: "Enter scenario", target: "simulation-scenario",
    helper: "Include what the buyer needs and any constraints, such as price or delivery.",
  };
  if (!state.hasProducts) return {
    title: "Add a product to compare", label: "Open catalog", target: "catalog",
    helper: "Choose a brand with products or add a product in Admin.",
  };
  if (!state.hasRun) return {
    title: state.dirty ? "Check your changes" : "Check the scenario",
    label: "Review scenario", target: "simulation-scenario",
    helper: "Run the simulation when you’re ready to score products against this question.",
  };
  if (!state.selected) return {
    title: "Choose a product", label: "Review products", target: "simulation-products",
    helper: "Compare scores and select the product you want to improve.",
  };
  if (!state.copy) return {
    title: "Inspect the feed previews", label: "Review feeds", target: "simulation-feeds",
    helper: "Compare the feed fields with the buyer’s requirements.",
  };
  if (state.retested) return {
    title: "Compare the retest", label: "View retest", target: "simulation-lift",
    helper: "Check how the simulated result changed before planning an experiment.",
  };
  if (state.optimized) return {
    title: "Review the proposed copy", label: "Compare copy", target: "simulation-diff",
    helper: "Check the changes before choosing whether to retest.",
  };
  if (!state.hasGap) return {
    title: "Review the product scores", label: "Review products", target: "simulation-products",
    helper: "No gap report is available for this product. Select a product with a report to generate copy.",
  };
  return {
    title: "Review the product description", label: "Review copy", target: "simulation-copy",
    helper: `Check the missing details for ${state.selected} before generating a revision.`,
  };
}

function formatSimulationProductLabel(
  productId: string | null | undefined,
  products: SimulationProduct[],
  currentProductId: string | null | undefined,
  currentProductName: string | null | undefined,
): string {
  if (!productId) return "No product selected";
  const matchedName = products.find((product) => product.id === productId)?.name;
  if (matchedName) return matchedName;
  if (productId === currentProductId && currentProductName) return currentProductName;
  return "Product not in current list";
}

function SimulationPageContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user } = useAppUser();
  const userId = user?.id ?? null;
  const { clientId, productId, productName, brandId, setProductId, setClientId } =
    useTenant();
  const storageClientId =
    clientId ??
    (typeof window !== "undefined"
      ? window.localStorage.getItem("client_id")
      : null) ??
    undefined;
  const storageKey = useMemo(
    () => buildTenantStorageKey("intentionality.simulation", userId, storageClientId),
    [storageClientId, userId],
  );
  const simulationLatestStorageKey = useMemo(
    () => buildTenantStorageKey("intentionality.simulation.latest", userId, storageClientId),
    [storageClientId, userId],
  );
  const runIdParam = searchParams.get("run_id")?.trim() || "";
  const experimentIdParam = searchParams.get("experiment_id")?.trim() || "";
  const evidenceStorageKey = useMemo(() => {
    const clientTag = storageClientId ? `.${storageClientId}` : "";
    return userId
      ? `intentionality.evidence.${userId}${clientTag}`
      : `intentionality.evidence.anonymous${clientTag}`;
  }, [storageClientId, userId]);
  const lastSessionKey = useMemo(() => {
    const clientTag = storageClientId ? `.${storageClientId}` : "";
    return userId
      ? `intentionality.last_session.${userId}${clientTag}`
      : `intentionality.last_session.anonymous${clientTag}`;
  }, [storageClientId, userId]);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [simulationScenario, setSimulationScenario] = useState("");
  const [simulationScenarioDirty, setSimulationScenarioDirty] = useState(false);
  const [simulationProducts, setSimulationProducts] = useState<SimulationProduct[]>([]);
  const [simulationRun, setSimulationRun] = useState<SimulationRunResponse | null>(null);
  const [simulationOptimized, setSimulationOptimized] =
    useState<SimulationOptimizeResponse | null>(null);
  const [simulationRetest, setSimulationRetest] =
    useState<SimulationRetestResponse | null>(null);
  const [simulationRuns, setSimulationRuns] = useState<SimulationRunSummary[]>([]);
  const [simulationLessons, setSimulationLessons] = useState<SimulationLesson[]>([]);
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [selectedSimulationProductId, setSelectedSimulationProductId] =
    useState<string | null>(null);
  const [simulationToneSuggestion, setSimulationToneSuggestion] = useState<string | null>(null);
  const [simulationTone, setSimulationTone] = useState("");
  const [simulationToneNotice, setSimulationToneNotice] = useState<string | null>(null);
  const [productCopy, setProductCopy] = useState("");
  const [feedPreview, setFeedPreview] = useState<{ acp?: string; ucp?: string } | null>(
    null,
  );
  const [brandToneSummary, setBrandToneSummary] = useState<string | null>(null);
  const [pending, setPending] = useState<"run" | "optimize" | "retest" | null>(null);
  const [hasHydrated, setHasHydrated] = useState(false);
  const [evidenceSummary, setEvidenceSummary] = useState<{
    intentSignal: string | null;
    total: number;
    rank: number | null;
    alignment: number | null;
    discovered: boolean | null;
    focusHint: string | null;
  } | null>(null);
  const [optimizationMode, setOptimizationMode] = useState<"copy" | "feed" | "both">(
    "both",
  );
  const [simulationSourceSession, setSimulationSourceSession] = useState<string | null>(null);
  const [isSidebarOpen, setSidebarOpen] = useState(false);
  const [isHistoryOpen, setHistoryOpen] = useState(false);
  const [isHistoryClosing, setHistoryClosing] = useState(false);
  const [deleteTargetId, setDeleteTargetId] = useState<string | null>(null);
  const [simulationError, setSimulationError] = useState<string | null>(null);
  const loadedLink = useRef<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const legacyUserKey = userId
      ? `intentionality.simulation.${userId}`
      : "intentionality.simulation.anonymous";
    const keys = [
      storageKey,
      simulationLatestStorageKey,
      legacyUserKey,
      "intentionality.simulation.latest",
      "intentionality.simulation.anonymous",
    ];
    const raw = keys.map((key) => localStorage.getItem(key)).find(Boolean);
    if (!raw) {
      setHasHydrated(true);
      return;
    }
    try {
      const data = JSON.parse(raw) as Record<string, unknown>;
      setSimulationScenarioDirty(data.scenario_dirty === true);
      setSimulationScenario((data.scenario as string) || "");
      setSimulationProducts((data.products as SimulationProduct[]) || []);
      setSimulationRun((data.run as SimulationRunResponse) || null);
      setSimulationOptimized((data.optimized as SimulationOptimizeResponse) || null);
      setSimulationRetest((data.retest as SimulationRetestResponse) || null);
      setSelectedSimulationProductId((data.selected_product_id as string) || null);
      setSimulationToneSuggestion((data.tone_suggestion as string) || null);
      setSimulationTone((data.tone as string) || "");
    } catch {
      localStorage.removeItem(storageKey);
    } finally {
      setHasHydrated(true);
    }
  }, [simulationLatestStorageKey, storageKey, userId]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const rawEvidence = localStorage.getItem(evidenceStorageKey);
    if (!rawEvidence) {
      setEvidenceSummary(null);
      return;
    }
    try {
      const parsed = JSON.parse(rawEvidence) as {
        analysis?: EvidenceAnalyzeResponse;
      };
      const analysis = parsed.analysis;
      if (!analysis) {
        setEvidenceSummary(null);
        return;
      }
      const intentSignal =
        analysis.intent?.primary_goal ??
        (analysis.intent as { label?: string } | undefined)?.label ??
        analysis.goals?.[0] ??
        null;
      const { positions, sortedScores, normalizedEvidenceProducts } = rankEvidence(analysis);
      const total = normalizedEvidenceProducts.length;
      const targetId = selectedSimulationProductId ?? productId;
      const idx = targetId ? positions.get(targetId) : undefined;
      const discovered = targetId
        ? normalizedEvidenceProducts.some((product) => product.id === targetId)
        : null;
      const rank = idx === undefined ? null : idx + 1;
      const alignment = idx === undefined ? null : sortedScores[idx].score;
      const focusHint = !discovered
        ? "depth"
        : rank && rank > 3
        ? "depth"
        : "breadth";
      setEvidenceSummary({
        intentSignal,
        total,
        rank,
        alignment,
        discovered,
        focusHint,
      });
    } catch {
      setEvidenceSummary(null);
    }
  }, [
    evidenceStorageKey,
    productId,
    selectedSimulationProductId,
  ]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    if (!hasHydrated) return;
    const payload = {
      scenario: simulationScenario,
      scenario_dirty: simulationScenarioDirty,
      products: simulationProducts,
      run: simulationRun,
      optimized: simulationOptimized,
      retest: simulationRetest,
      selected_product_id: selectedSimulationProductId,
      tone_suggestion: simulationToneSuggestion,
      tone: simulationTone,
    };
    localStorage.setItem(storageKey, JSON.stringify(payload));
    localStorage.setItem(simulationLatestStorageKey, JSON.stringify(payload));
  }, [
    hasHydrated,
    simulationScenarioDirty,
    simulationOptimized,
    simulationProducts,
    simulationRetest,
    simulationRun,
    simulationScenario,
    simulationTone,
    simulationToneSuggestion,
    selectedSimulationProductId,
    storageKey,
    simulationLatestStorageKey,
  ]);

  useEffect(() => {
    void listSimulationRuns(userId).then((response) => {
      setSimulationRuns(response.runs ?? []);
    });
    void listSimulationLessons(userId).then((response) => {
      setSimulationLessons(response.lessons ?? []);
    });
    if (userId) {
      void listConversationSessions(userId).then((response) => {
        setSessions(response.sessions ?? []);
      });
    }
    if (userId) {
      void listExperiments(userId).then((response) => {
        setExperiments(response.experiments ?? []);
      });
    }
  }, [userId, clientId]);

  useEffect(() => {
    if (!brandId) return;
    let cancelled = false;
    void listProductsByBrand(brandId, userId).then((response) => {
      if (cancelled) return;
      const items = response.products ?? [];
      if (items.length === 0) return;
      const toText = (value: unknown, fallback = "") =>
        typeof value === "string" && value.trim() ? value : fallback;
      const mapped = items.map((product) => ({
        id: product.id,
        name: product.name,
        description: toText(
          product.description ??
            toText((product.metadata as Record<string, unknown> | undefined)?.description),
          product.name,
        ),
        source: "catalog",
        brand_id: product.brand_id ?? brandId ?? undefined,
        url:
          (product.metadata as Record<string, unknown> | undefined)?.product_url as
            | string
            | undefined,
        price:
          typeof product.metadata?.price === "number"
            ? product.metadata?.price
            : undefined,
        confidence: 0.6,
        metadata: {
          ...(product.metadata ?? {}),
          feed_description:
            toText((product.metadata as Record<string, unknown>)?.feed_description) ||
            toText(product.description) ||
            toText((product.metadata as Record<string, unknown>)?.description) ||
            product.name,
          acp: {
            item_id: product.id,
            title: product.name,
            description:
              toText(
                (
                  ((product.metadata as Record<string, unknown>)?.acp as
                    | Record<string, unknown>
                    | undefined)
                )?.description,
              ) ||
              toText((product.metadata as Record<string, unknown>)?.feed_description) ||
              toText(product.description) ||
              toText((product.metadata as Record<string, unknown>)?.description) ||
              product.name,
            url:
              (product.metadata?.product_url as string | undefined) ??
              (product.metadata?.site_url as string | undefined) ??
              undefined,
            image_url:
              (product.metadata?.image_url as string | undefined) ??
              (product.metadata?.image as string | undefined) ??
              undefined,
            price:
              typeof product.metadata?.price === "number"
                ? product.metadata?.price
                : undefined,
            availability:
              (product.metadata?.availability as string | undefined) ?? "in_stock",
            brand:
              (product.metadata?.brand as string | undefined) ?? product.name,
            seller_name:
              (product.metadata?.merchant_name as string | undefined) ??
              product.name,
            seller_url:
              (product.metadata?.site_url as string | undefined) ??
              (product.metadata?.product_url as string | undefined) ??
              undefined,
            is_eligible_search: true,
            is_eligible_checkout: true,
            updated_at: new Date().toISOString(),
          },
          ucp: {
            offer_url:
              (product.metadata?.product_url as string | undefined) ??
              (product.metadata?.site_url as string | undefined) ??
              undefined,
            merchant_name:
              (product.metadata?.merchant_name as string | undefined) ??
              product.name,
            description:
              toText(
                (
                  ((product.metadata as Record<string, unknown>)?.ucp as
                    | Record<string, unknown>
                    | undefined)
                )?.description,
              ) ||
              toText((product.metadata as Record<string, unknown>)?.feed_description) ||
              toText(product.description) ||
              toText((product.metadata as Record<string, unknown>)?.description) ||
              product.name,
            price:
              typeof product.metadata?.price === "number"
                ? product.metadata?.price
                : undefined,
            currency: "USD",
            availability:
              (product.metadata?.availability as string | undefined) ?? "in_stock",
            available_for_sale: true,
          },
        },
      }));
      setSimulationProducts((current) => {
        const currentById = new Map(current.map((item) => [item.id, item]));
        return mapped.map((item) => {
          const existing = currentById.get(item.id);
          if (!existing) return item;
          return {
            ...item,
            description: existing.description || item.description,
            confidence: existing.confidence ?? item.confidence,
            metadata: {
              ...item.metadata,
              ...(existing.metadata ?? {}),
            },
          };
        });
      });
      const initial =
        productId && mapped.some((p) => p.id === productId)
          ? productId
          : mapped[0].id;
      setSelectedSimulationProductId((prev) => prev ?? initial);
      if (!productId) {
        setProductId(initial);
      }
      const selected =
        mapped.find((item) => item.id === (productId ?? initial)) ?? mapped[0];
      const creative = (selected?.metadata as Record<string, unknown> | undefined)?.creative as
        | Record<string, unknown>
        | undefined;
      setProductCopy(
        (creative?.manual_copy as string | undefined) ??
          selected?.description ??
          "",
      );
    });
    return () => {
      cancelled = true;
    };
  }, [brandId, productId, setProductId, userId]);

  useEffect(() => {
    if (!brandId) {
      setBrandToneSummary(null);
      return;
    }
    let cancelled = false;
    void getBrand(brandId, userId).then((response) => {
      if (cancelled) return;
      const tone = (response.brand?.metadata as Record<string, unknown> | undefined)?.tone as
        | Record<string, unknown>
        | undefined;
      setBrandToneSummary((tone?.summary as string | undefined) ?? null);
    });
    return () => {
      cancelled = true;
    };
  }, [brandId, userId]);

  useEffect(() => {
    if (!selectedSimulationProductId) return;
    const selected = simulationProducts.find(
      (item) => item.id === selectedSimulationProductId,
    );
    if (!selected) return;
    const creative = (selected.metadata as Record<string, unknown> | undefined)?.creative as
      | Record<string, unknown>
      | undefined;
    const metadata = (selected.metadata as Record<string, unknown> | undefined) ?? {};
    const acpMeta = (metadata.acp as Record<string, unknown> | undefined) ?? {};
    const ucpMeta = (metadata.ucp as Record<string, unknown> | undefined) ?? {};
    setProductCopy(
      (creative?.manual_copy as string | undefined) ??
        selected.description ??
        "",
    );
    const acp = {
      item_id: selected.id,
      title: selected.name,
      description:
        (acpMeta.description as string | undefined) ??
        (metadata.feed_description as string | undefined) ??
        selected.description ??
        "",
      price: selected.price ? `${selected.price} USD` : undefined,
      url:
        (acpMeta.url as string | undefined) ??
        (metadata.product_url as string | undefined) ??
        selected.url,
      availability: "in_stock",
      is_eligible_search: true,
      is_eligible_checkout: true,
    };
    const ucp = {
      product_id: selected.id,
      name: selected.name,
      description:
        (ucpMeta.description as string | undefined) ??
        (metadata.feed_description as string | undefined) ??
        selected.description ??
        "",
      price: selected.price ?? null,
      currency: "USD",
      available_for_sale: true,
      product_url:
        (ucpMeta.product_url as string | undefined) ??
        (metadata.product_url as string | undefined) ??
        selected.url ??
        null,
    };
    setFeedPreview({
      acp: JSON.stringify(acp, null, 2),
      ucp: JSON.stringify(ucp, null, 2),
    });
  }, [selectedSimulationProductId, simulationProducts]);

  useEffect(() => {
    const runIdParam = searchParams.get("run_id");
    if (!runIdParam) {
      loadedLink.current = null;
      return;
    }
    const link = JSON.stringify([userId, brandId, runIdParam]);
    if (loadedLink.current === link) return;
    let cancelled = false;
    void getSimulationRun(runIdParam, userId).then((response) => {
      if (cancelled) return;
      loadedLink.current = link;
      setSimulationRun({ run_id: response.run.id, result: response.run.result });
      setSimulationRetest(
        response.run.retest
          ? { run_id: response.run.id, result: response.run.retest }
          : null,
      );
      setSimulationOptimized(null);
      setSimulationScenario(response.run.query ?? "");
      setSimulationScenarioDirty(false);
      const scopedProducts = filterProductsForBrand(response.run.products ?? [], brandId);
      if (scopedProducts.length > 0) {
        setSimulationProducts(scopedProducts);
      } else if (!brandId) {
        setSimulationProducts(response.run.products ?? []);
      }
      if (
        response.run.product_id &&
        (!brandId || scopedProducts.some((item) => item.id === response.run.product_id))
      ) {
        setSelectedSimulationProductId(response.run.product_id);
        setProductId(response.run.product_id);
      }
      setSimulationToneSuggestion(response.run.result?.tone?.summary ?? null);
      setSimulationTone((tone) => tone || response.run.result?.tone?.summary || "");
    }).catch(() => {
      if (!cancelled) setSimulationError("Unable to open the linked simulation. Choose a saved run below.");
    });
    return () => {
      cancelled = true;
    };
  }, [brandId, searchParams, setProductId, userId]);

  useEffect(() => {
    const runIdParam = searchParams.get("run_id");
    if (runIdParam) return;
    const sessionParam = searchParams.get("session");
    if (!sessionParam) return;
    let cancelled = false;
    const hydrateFromSession = async () => {
      let resolvedClientId: string | null = storageClientId ?? clientId ?? null;
      if (!resolvedClientId && userId) {
        try {
          const response = await listConversationSessions(userId);
          const match = response.sessions.find((session) => session.id === sessionParam);
          resolvedClientId =
            typeof match?.client_id === "string" ? match.client_id : null;
        } catch {
          // ignore and fall back to current client scope
        }
      }
      if (resolvedClientId && resolvedClientId !== clientId) {
        setClientId(resolvedClientId);
      }
      const response = await getConversationSnapshot(
        sessionParam,
        userId,
        resolvedClientId ?? clientId ?? storageClientId ?? undefined,
      );
      if (cancelled) return;
      const state =
        (response.snapshot?.session?.state as Record<string, unknown> | undefined) ?? undefined;
      const scenario =
        (state?.last_query as string | undefined) ??
        response.plan?.query ??
        "";
      const stateProducts = (state?.last_products as SimulationProduct[]) ?? [];
      const research = response.plan?.research_results ?? response.plan?.products ?? [];
      const researchProducts = research.map((item) => ({
        id: item.id ?? item.name ?? "",
        name: item.name ?? "Result",
        description: item.description ?? item.name ?? "",
        source: item.source ?? "research",
        url: item.offer_url ?? undefined,
        price: item.price ?? undefined,
        confidence: item.confidence ?? undefined,
        metadata: {
          alignment_score: item.alignment_score,
          alignment_reasoning: item.alignment_reasoning,
        },
      })) as SimulationProduct[];
      const products = stateProducts.length > 0 ? stateProducts : researchProducts;
      const scopedProducts = filterProductsForBrand(products, brandId);
      if (scenario) {
        setSimulationScenario(scenario);
        setSimulationRun(null);
        setSimulationOptimized(null);
        setSimulationRetest(null);
        setSimulationScenarioDirty(false);
      }
      if (!brandId && scopedProducts.length > 0) {
        setSimulationProducts(scopedProducts);
      }
      if (scopedProducts.length > 0) {
        const selected =
          (state?.last_product_id as string | undefined) ?? scopedProducts[0]?.id ?? null;
        if (!brandId || scopedProducts.some((item) => item.id === selected)) {
          setSelectedSimulationProductId(selected);
          if (selected) {
            setProductId(selected);
          }
        }
      }
      setSimulationSourceSession(sessionParam);
    };
    void hydrateFromSession();
    return () => {
      cancelled = true;
    };
  }, [brandId, clientId, searchParams, setClientId, setProductId, storageClientId, userId]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    if (!userId || simulationScenario || simulationScenarioDirty) return;
    const runIdParam = searchParams.get("run_id");
    if (runIdParam) return;
    const sessionParam = searchParams.get("session");
    if (sessionParam) return;
    const lastSessionId = window.localStorage.getItem(lastSessionKey);
    if (!lastSessionId) return;
    let cancelled = false;
    void getConversationSnapshot(
      lastSessionId,
      userId,
      storageClientId ?? clientId ?? undefined,
    ).then((snapshot) => {
      if (cancelled) return;
      const scenario = snapshot.plan?.query ?? "";
      const research =
        snapshot.plan?.research_results ?? snapshot.plan?.products ?? [];
      if (scenario) {
        setSimulationScenario(scenario);
        setSimulationRun(null);
        setSimulationOptimized(null);
        setSimulationRetest(null);
        setSimulationScenarioDirty(false);
      }
      if (research.length > 0) {
        const products = research.map((item) => ({
          id: item.id ?? item.name ?? "",
          name: item.name ?? "Result",
          description: item.description ?? item.name ?? "",
          source: item.source ?? "research",
          url: item.offer_url ?? undefined,
          price: item.price ?? undefined,
          confidence: item.confidence ?? undefined,
          metadata: {
            alignment_score: item.alignment_score,
            alignment_reasoning: item.alignment_reasoning,
          },
        })) as SimulationProduct[];
        const scopedProducts = filterProductsForBrand(products, brandId);
        if (!brandId && scopedProducts.length > 0) {
          setSimulationProducts(scopedProducts);
          const selected = scopedProducts[0]?.id ?? null;
          setSelectedSimulationProductId(selected);
        }
      }
      setSimulationSourceSession(lastSessionId);
    });
    return () => {
      cancelled = true;
    };
  }, [
    brandId,
    clientId,
    lastSessionKey,
    searchParams,
    simulationScenario,
    simulationScenarioDirty,
    storageClientId,
    userId,
  ]);

  const handleRunSimulation = useCallback(async () => {
    if (!simulationScenario.trim()) return;
    if (simulationProducts.length === 0) return;
    setSimulationError(null);
    setPending("run");
    try {
      const response = await runSimulation(
        simulationScenario.trim(),
        simulationProducts,
        userId,
      );
      setSimulationRun(response);
      setSimulationScenarioDirty(false);
      setSimulationOptimized(null);
      setSimulationRetest(null);
      const winnerId = response.result?.winner_id;
      if (winnerId && simulationProducts.some((item) => item.id === winnerId)) {
        setSelectedSimulationProductId(winnerId);
      }
      setSimulationToneSuggestion(response.result?.tone?.summary ?? null);
      if (!simulationTone) {
        setSimulationTone(response.result?.tone?.summary ?? "");
      }
      void listSimulationLessons(userId).then((next) => {
        setSimulationLessons(next.lessons ?? []);
      });
      void listSimulationRuns(userId).then((next) => {
        setSimulationRuns(next.runs ?? []);
      });
    } catch (err) {
      setSimulationError(err instanceof Error ? err.message : "Unable to run the simulation.");
    } finally {
      setPending(null);
    }
  }, [simulationProducts, simulationScenario, simulationTone, userId]);

  const handleOptimizeSimulation = useCallback(
    async (productId?: string) => {
      if (optimizationMode === "feed") {
        return;
      }
      const runId = simulationRun?.run_id;
      const gaps = simulationRun?.result?.gap_analysis ?? [];
      if (!runId || gaps.length === 0) return;
      const targetGap = gaps.find((gap) => gap.product_id === productId);
      if (!targetGap) return;
      setPending("optimize");
      try {
        const response = await optimizeSimulation(
          runId,
          targetGap.product_id,
          simulationTone || undefined,
          userId,
        );
        setSimulationOptimized(response);
        setSimulationRetest(null);
        setSelectedSimulationProductId(targetGap.product_id);
        setSimulationError(null);
      } catch (err) {
        setSimulationError(err instanceof Error ? err.message : "Unable to generate copy.");
      } finally {
        setPending(null);
      }
    },
    [optimizationMode, simulationRun, simulationTone, userId],
  );

  const handleRetestSimulation = useCallback(async () => {
    if (!simulationRun || !simulationOptimized) return;
    const optimizedId = simulationOptimized.optimized.id;
    const updated = simulationProducts.map((product) =>
      product.id === optimizedId
        ? { ...product, description: simulationOptimized.optimized.after }
        : product,
    );
    setSimulationError(null);
    setPending("retest");
    try {
      const response = await retestSimulation(simulationRun.run_id, updated, userId);
      setSimulationRetest(response);
      setSimulationError(null);
    } catch (err) {
      setSimulationError(err instanceof Error ? err.message : "Unable to run the simulation.");
    } finally {
      setPending(null);
    }
  }, [simulationOptimized, simulationProducts, simulationRun, userId]);

  const handleSelectSimulationRun = useCallback(
    async (runId: string) => {
      if (pending) return;
      const response = await getSimulationRun(runId, userId);
      const run = response.run;
      setSimulationRun({ run_id: run.id, result: run.result });
      setSimulationError(null);
      setSimulationOptimized(null);
      setSimulationRetest(run.retest ? { run_id: run.id, result: run.retest } : null);
      const scopedProducts = filterProductsForBrand(run.products ?? [], brandId);
      if (scopedProducts.length > 0) {
        setSimulationProducts(scopedProducts);
      } else if (!brandId) {
        setSimulationProducts(run.products ?? []);
      }
      setSimulationScenario(run.query ?? "");
      setSimulationScenarioDirty(false);
      const scenario = (run.scenario as Record<string, unknown> | undefined) || {};
      const confirmedTone = (scenario.confirmed_tone as string | undefined) ?? "";
      const suggestedTone = (scenario.tone_suggestion as string | undefined) ?? null;
      setSimulationToneSuggestion(run.result?.tone?.summary ?? suggestedTone ?? null);
      setSimulationTone(confirmedTone || run.result?.tone?.summary || "");
      if (scopedProducts.length) {
        const selected = scopedProducts.find((product) => product.id === run.product_id);
        setSelectedSimulationProductId(selected?.id ?? scopedProducts[0].id);
      }
    },
    [brandId, pending, userId],
  );

  const handleOpenExperiments = useCallback(
    (activeRunId: string, runProductId?: string | null) => {
      if (runProductId) {
        setProductId(runProductId);
      }
      router.push(buildExperimentHref(experimentIdParam || null, { runId: activeRunId }));
    },
    [experimentIdParam, router, setProductId],
  );

  const handleSaveTone = useCallback(async () => {
    if (!simulationRun) return;
    await updateSimulationTone(simulationRun.run_id, simulationTone, userId);
  }, [simulationRun, simulationTone, userId]);

  const handleClearTone = useCallback(async () => {
    setSimulationTone("");
    if (!simulationRun) return;
    await updateSimulationTone(simulationRun.run_id, "", userId);
  }, [simulationRun, userId]);

  const handleProductCopyChange = useCallback(
    (value: string) => {
      setProductCopy(value);
      setSimulationScenarioDirty(true);
      if (!selectedSimulationProductId) return;
      setSimulationProducts((current) =>
        current.map((item) =>
          item.id === selectedSimulationProductId
            ? {
                ...item,
                description: value,
                metadata: {
                  ...item.metadata,
                  creative: { ...(item.metadata?.creative as object), manual_copy: value },
                },
              }
            : item,
        ),
      );
    },
    [selectedSimulationProductId],
  );

  const handleToneFromBrand = useCallback(async () => {
    try {
      const response = await requestBrandTone(simulationRun?.run_id, userId);
      setSimulationToneNotice(response.message);
      if (response.tone) {
        setSimulationToneSuggestion(response.tone);
        if (!simulationTone) {
          setSimulationTone(response.tone);
        }
      }
      window.setTimeout(() => setSimulationToneNotice(null), 2600);
    } catch {
      setSimulationToneNotice("Brand tone import is not ready yet.");
    }
  }, [simulationRun, simulationTone, userId]);

  const handleAttachRun = useCallback(
    async (runId: string) => {
      if (!productId) return;
      const response = await attachSimulationProduct(
        runId,
        productId,
        brandId ?? undefined,
        userId,
      );
      setSimulationRuns((current) =>
        current.map((run) =>
          run.id === runId
            ? {
                ...run,
                product_id: response.product_id ?? productId,
                brand_id: response.brand_id ?? brandId ?? null,
              }
            : run,
        ),
      );
    },
    [brandId, productId, userId],
  );

  const handleCloseHistory = useCallback(() => {
    if (isHistoryClosing) return;
    setHistoryClosing(true);
    window.setTimeout(() => {
      setHistoryOpen(false);
      setHistoryClosing(false);
    }, 200);
  }, [isHistoryClosing]);

  const handleDeleteSimulationRun = useCallback(
    async (runId: string) => {
      if (!userId) return;
      try {
        await deleteSimulationRun(runId, userId, clientId ?? undefined);
        setSimulationRuns((current) => current.filter((run) => run.id !== runId));
      } catch {
        // ignore delete errors
      }
    },
    [clientId, userId],
  );

  const handleDeleteExperiment = useCallback(
    async (experimentId: string) => {
      if (!userId) return;
      try {
        await deleteExperiment(experimentId, userId, clientId ?? undefined);
        setExperiments((current) =>
          current.filter((experiment) => experiment.id !== experimentId),
        );
      } catch {
        // ignore delete errors
      }
    },
    [clientId, userId],
  );

  const confirmDeleteSession = useCallback(async () => {
    if (!deleteTargetId) return;
    try {
      await deleteConversationSession(deleteTargetId, userId);
      setSessions((current) => current.filter((item) => item.id !== deleteTargetId));
    } finally {
      setDeleteTargetId(null);
    }
  }, [deleteTargetId, userId]);

  const handleBulkDeleteSessions = useCallback(
    async (sessionIds: string[]) => {
      if (!sessionIds.length || !userId) return;
      const ok = window.confirm(
        `Delete ${sessionIds.length} chat session${sessionIds.length === 1 ? "" : "s"}?`,
      );
      if (!ok) return;
      await Promise.all(
        sessionIds.map((id) =>
          deleteConversationSession(id, userId).catch(() => null),
        ),
      );
      setSessions((current) => current.filter((item) => !sessionIds.includes(item.id)));
      setDeleteTargetId(null);
    },
    [userId],
  );

  const handleBulkDeleteSimulations = useCallback(
    async (runIds: string[]) => {
      if (!runIds.length || !userId) return;
      const ok = window.confirm(
        `Delete ${runIds.length} simulation run${runIds.length === 1 ? "" : "s"}?`,
      );
      if (!ok) return;
      await Promise.all(
        runIds.map((id) =>
          deleteSimulationRun(id, userId, clientId ?? undefined).catch(() => null),
        ),
      );
      setSimulationRuns((current) => current.filter((run) => !runIds.includes(run.id)));
    },
    [clientId, userId],
  );

  const handleBulkDeleteExperiments = useCallback(
    async (experimentIds: string[]) => {
      if (!experimentIds.length || !userId) return;
      const ok = window.confirm(
        `Delete ${experimentIds.length} experiment${experimentIds.length === 1 ? "" : "s"}?`,
      );
      if (!ok) return;
      await Promise.all(
        experimentIds.map((id) =>
          deleteExperiment(id, userId, clientId ?? undefined).catch(() => null),
        ),
      );
      setExperiments((current) =>
        current.filter((experiment) => !experimentIds.includes(experiment.id)),
      );
    },
    [clientId, userId],
  );

  const simulationBestScore = useMemo(() => {
    const scores = simulationRun?.result?.scores ?? [];
    if (!scores.length) return null;
    return [...scores].sort((a, b) => b.score - a.score)[0] ?? null;
  }, [simulationRun?.result?.scores]);

  const simulationSelectedScore = useMemo(() => {
    if (!selectedSimulationProductId) return null;
    return (
      simulationRun?.result?.scores?.find(
        (score) => score.product_id === selectedSimulationProductId,
      ) ?? null
    );
  }, [selectedSimulationProductId, simulationRun?.result?.scores]);

  const simulationSelectedProductLabel = useMemo(() => {
    return formatSimulationProductLabel(
      selectedSimulationProductId,
      simulationProducts,
      productId,
      productName,
    );
  }, [productId, productName, selectedSimulationProductId, simulationProducts]);

  const simulationProductLabels = useMemo(() => {
    const labels = Object.fromEntries(
      simulationProducts.map((product) => [product.id, product.name]),
    );
    if (productId && productName) labels[productId] = productName;
    return labels;
  }, [productId, productName, simulationProducts]);

  const simulationBestProductLabel = useMemo(() => {
    if (!simulationBestScore?.product_id) return "No run yet";
    return formatSimulationProductLabel(
      simulationBestScore.product_id,
      simulationProducts,
      productId,
      productName,
    );
  }, [productId, productName, simulationBestScore?.product_id, simulationProducts]);

  const simulationLift = useMemo(() => {
    const targetId = simulationOptimized?.optimized.id;
    if (!targetId) return null;
    const beforeScore =
      simulationRun?.result?.scores?.find((score) => score.product_id === targetId)?.score ??
      null;
    const afterScore =
      simulationRetest?.result?.scores?.find((score) => score.product_id === targetId)?.score ??
      null;
    if (beforeScore === null || afterScore === null) return null;
    return (afterScore - beforeScore) * 100;
  }, [simulationOptimized?.optimized.id, simulationRetest?.result?.scores, simulationRun?.result?.scores]);

  const currentRun = simulationScenarioDirty ? null : simulationRun;
  const targetGap = currentRun?.result?.gap_analysis?.find(
    (gap) => gap.product_id === selectedSimulationProductId,
  );
  const copy = optimizationMode !== "feed";
  const optimized = currentRun && simulationOptimized?.optimized.id === selectedSimulationProductId
    ? simulationOptimized : null;
  const guide = simulationGuidance({
    hasScenario: Boolean(simulationScenario.trim()),
    hasProducts: simulationProducts.length > 0,
    dirty: simulationScenarioDirty,
    hasRun: Boolean(currentRun),
    selected: selectedSimulationProductId ? simulationSelectedProductLabel : null,
    hasGap: Boolean(targetGap),
    copy,
    optimized: Boolean(optimized),
    retested: Boolean(simulationRetest),
  });
  const sections: [string, string][] = [
    ["Scenario", "simulation-scenario"], ["Products", "simulation-products"],
  ];
  if (copy && selectedSimulationProductId) sections.push(["Copy", "simulation-copy"]);
  if (optimizationMode !== "copy") sections.push(["Feeds", "simulation-feeds"]);
  sections.push(["Analysis", "simulation-analysis"], ["Past runs", "simulation-history"]);

  return (
    <div className="app">
      <Sidebar
        mobileOpen={isSidebarOpen}
        onMobileClose={() => setSidebarOpen(false)}
        onNewConversation={() => router.push("/")}
        sessions={sessions}
        activeSessionId={null}
        onSelectSession={(sessionId) => router.push(`/?session=${sessionId}`)}
        onDeleteSession={(sessionId) => setDeleteTargetId(sessionId)}
        onOpenHistory={() => {
          setHistoryOpen(true);
          setHistoryClosing(false);
        }}
      />
      {deleteTargetId && (
        <div className="modal-overlay" role="dialog" aria-modal="true">
          <div className="modal">
            <h4>Delete conversation?</h4>
            <p>This will permanently remove the chat history.</p>
            <div className="modal__actions">
              <button
                type="button"
                className="button button--ghost"
                onClick={() => setDeleteTargetId(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="button button--primary"
                onClick={confirmDeleteSession}
              >
                Delete
              </button>
            </div>
          </div>
        </div>
      )}
      <HistoryDrawer
        isOpen={isHistoryOpen}
        isClosing={isHistoryClosing}
        sessions={sessions}
        simulations={simulationRuns}
        experiments={experiments}
        activeSessionId={null}
        onClose={handleCloseHistory}
        onSelect={(session) => {
          router.push(`/?session=${session.id}`);
          handleCloseHistory();
        }}
        onSelectSimulation={(run) => {
          router.push(
            buildSimulationHref(run.id, { experimentId: experimentIdParam || null }),
          );
          handleCloseHistory();
        }}
        onSelectExperiment={(experiment) => {
          router.push(buildExperimentHref(experiment.id, { runId: runIdParam || null }));
          handleCloseHistory();
        }}
        onRequestDelete={(sessionId) => setDeleteTargetId(sessionId)}
        onRequestDeleteSimulation={handleDeleteSimulationRun}
        onRequestDeleteExperiment={handleDeleteExperiment}
        onRequestDeleteSessionsBulk={handleBulkDeleteSessions}
        onRequestDeleteSimulationsBulk={handleBulkDeleteSimulations}
        onRequestDeleteExperimentsBulk={handleBulkDeleteExperiments}
      />
      <main className="main main--detail">
        <div className="detail lab-page">
          <DetailHeader
            title="Simulation Sandbox"
            subtitle="Compare how well products fit a buyer’s question. Confirm predictions with real outcomes."
            actions={currentRun && (
              <button type="button" className="button button--ghost"
                onClick={() => handleOpenExperiments(currentRun.run_id, selectedSimulationProductId)}>
                Open experiments
              </button>
            )}
            onMenu={() => setSidebarOpen(true)}
            onBack={() => {
              if (runIdParam) {
                router.push(
                  buildValidationHref({
                    experimentId: experimentIdParam || null,
                    runId: runIdParam,
                  }),
                );
                return;
              }
              router.push("/lab");
            }}
            backLabel={runIdParam ? "Back to validation" : "Back to Lab"}
          />
          {simulationError && <p className="panel__notice panel__notice--error" role="alert">{simulationError}</p>}
          <LabGuide name="Simulation" title={guide.title} label={guide.label}
            helper={guide.helper} sections={sections}
            onReview={() => guide.target === "catalog" ? router.push("/admin") : focusSection(guide.target)}>
            {currentRun && (
              <p>
                {simulationBestScore && <strong>Top match · {simulationBestProductLabel} ({Math.round(simulationBestScore.score * 100)}%)</strong>}
                {simulationSelectedScore && simulationSelectedScore !== simulationBestScore &&
                  <> · {simulationSelectedProductLabel} ({Math.round(simulationSelectedScore.score * 100)}%)</>}
                {optimized && simulationLift !== null && <> · Lift {simulationLift.toFixed(1)} pts</>}
              </p>
            )}
          </LabGuide>
          <div className="simulation-workspace">
            <SimulationPanel
              query={simulationScenario}
              scenarioValue={simulationScenario}
              onScenarioChange={(value) => {
                setSimulationScenario(value);
                setSimulationScenarioDirty(true);
                setSimulationError(null);
              }}
              evidenceSummary={evidenceSummary}
              optimizationMode={optimizationMode}
              onOptimizationModeChange={setOptimizationMode}
              sourceSessionId={simulationSourceSession}
              productCopy={productCopy}
              onProductCopyChange={handleProductCopyChange}
              feedPreview={feedPreview}
              brandToneSummary={brandToneSummary}
              toneSuggestion={simulationToneSuggestion}
              toneValue={simulationTone}
              toneNotice={simulationToneNotice}
              onToneChange={setSimulationTone}
              onToneUseSuggestion={() =>
                setSimulationTone(simulationToneSuggestion ?? "")
              }
              onToneSave={currentRun ? handleSaveTone : undefined}
              onToneClear={currentRun ? handleClearTone : () => setSimulationTone("")}
              onToneFromBrand={handleToneFromBrand}
              run={currentRun}
              optimized={optimized}
              retest={currentRun ? simulationRetest : null}
              products={simulationProducts}
              selectedProductId={selectedSimulationProductId}
              pending={pending}
              canRun={Boolean(simulationScenario.trim() && simulationProducts.length > 0)}
              canOptimize={Boolean(copy && targetGap)}
              canRetest={Boolean(copy && optimized)}
              onRun={handleRunSimulation}
              onOptimize={handleOptimizeSimulation}
              onRetest={handleRetestSimulation}
              onSelectProduct={(productId) => {
                if (productId !== selectedSimulationProductId) {
                  setSimulationOptimized(null);
                  setSimulationRetest(null);
                }
                setSelectedSimulationProductId(productId);
                setSimulationError(null);
              }}
            />
          </div>
          <details className="workspace-disclosure" id="simulation-history" tabIndex={-1}>
            <summary>Past runs and lessons</summary>
            <SimulationLessons lessons={simulationLessons} />
            <SimulationHistory
              runs={simulationRuns}
              activeRunId={simulationRun?.run_id}
              productLabels={simulationProductLabels}
              onSelect={handleSelectSimulationRun}
              onAttach={handleAttachRun}
              attachLabel={productName}
              attachDisabled={!productId}
              onOpenExperiments={handleOpenExperiments}
            />
          </details>
        </div>
      </main>
    </div>
  );
}

export default function SimulationPage() {
  return (
    <Suspense fallback={null}>
      <SimulationPageContent />
    </Suspense>
  );
}
