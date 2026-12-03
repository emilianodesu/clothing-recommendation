import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import {
  api,
  type ArticleMeta,
  type CustomerHistoryResponse,
  type DemoProfile,
  type RecommendationTrace,
  type RecommendedItem,
  type StreamInfo,
} from '../api';
import { labelEs } from '../i18n';

interface RankComparison {
  newCount: number;
  movedCount: number;
  previousOrder: string[];
}

interface ShopperContextValue {
  ready: boolean;
  error: string | null;
  stream: StreamInfo | null;
  visitorId: string;
  profiles: DemoProfile[];
  activeCustomerId: string;
  setActiveCustomerId: (id: string) => void;
  mode: 'balanced' | 'discovery';
  setMode: (m: 'balanced' | 'discovery') => void;
  filters: Record<string, string>;
  setFilters: (f: Record<string, string>) => void;
  preferences: Record<string, string>;
  setPreferences: (p: Record<string, string>) => void;
  filterOptions: Record<string, string[]>;
  recommendations: RecommendedItem[];
  lastTrace: RecommendationTrace | null;
  articlesById: Record<string, ArticleMeta>;
  customerHistory: CustomerHistoryResponse | null;
  fallbackUsed: boolean;
  loadingRecs: boolean;
  busyAction: boolean;
  comparison: RankComparison | null;
  favorites: Set<string>;
  purchases: Set<string>;
  sessionCount: number;
  drawerArticleId: string | null;
  openDrawer: (articleId: string, recordView?: boolean) => void;
  closeDrawer: () => void;
  triggerAction: (kind: 'view' | 'click' | 'purchase', articleId: string) => Promise<void>;
  toast: string | null;
}

const ShopperContext = createContext<ShopperContextValue | null>(null);

export function ShopperProvider({ children }: { children: ReactNode }) {
  const [visitorId] = useState(() => `demo-${crypto.randomUUID().slice(0, 12)}`);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stream, setStream] = useState<StreamInfo | null>(null);
  const [profiles, setProfiles] = useState<DemoProfile[]>([]);
  const [filterOptions, setFilterOptions] = useState<Record<string, string[]>>({});

  const [activeCustomerId, setActiveCustomerIdState] = useState<string>(visitorId);
  const [mode, setMode] = useState<'balanced' | 'discovery'>('balanced');
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [preferences, setPreferences] = useState<Record<string, string>>({});

  const [recommendations, setRecommendations] = useState<RecommendedItem[]>([]);
  const [lastTrace, setLastTrace] = useState<RecommendationTrace | null>(null);
  const [articlesById, setArticlesById] = useState<Record<string, ArticleMeta>>({});
  const [customerHistory, setCustomerHistory] = useState<CustomerHistoryResponse | null>(null);
  const [fallbackUsed, setFallbackUsed] = useState(false);
  const [loadingRecs, setLoadingRecs] = useState(false);
  const [busyAction, setBusyAction] = useState(false);
  const [comparison, setComparison] = useState<RankComparison | null>(null);

  const [favoritesByUser, setFavoritesByUser] = useState<Record<string, string[]>>({});
  const [purchasesByUser, setPurchasesByUser] = useState<Record<string, string[]>>({});
  const [viewsByUser, setViewsByUser] = useState<Record<string, string[]>>({});

  const [drawerArticleId, setDrawerArticleId] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const toastTimer = useRef<number | null>(null);
  const lastContextKey = useRef<string>('');
  const lastRankedIds = useRef<string[]>([]);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 3400);
  }, []);

  useEffect(() => {
    let alive = true;
    api
      .bootstrap()
      .then(async ({ stream: st, profiles: profs, filterOptions: fOpts }) => {
        if (!alive) return;
        setStream(st);
        setProfiles(profs);
        setFilterOptions(fOpts);
        // Pre-warm article metadata for profile thumbnails
        const exIds = profs.flatMap((p) => [
          ...(p.history_ids || []),
          ...p.examples.map((e) => e.article_id),
        ]);
        if (exIds.length > 0) {
          const meta = await api.lookupArticles(exIds);
          if (alive) setArticlesById((prev) => ({ ...prev, ...meta }));
        }
        // Default to a visually varied real profile when available so initial Home & Para Ti shine!
        if (profs.length > 0) {
          const preferred =
            profs.find((p) => p.key === 'varied') ||
            profs.find((p) => p.key === 'ladies-light') ||
            profs[0];
          setActiveCustomerIdState(preferred.customer_id);
        }
        setReady(true);
      })
      .catch((e: Error) => {
        if (alive) setError(e.message || 'No se pudo inicializar el recomendador');
      });
    return () => {
      alive = false;
    };
  }, []);

  const refreshAll = useCallback(
    async (computeDelta: boolean) => {
      if (!stream) return;
      const isVisitor = activeCustomerId === visitorId;
      const effPrefs = isVisitor ? preferences : {};
      const ctxKey = JSON.stringify([activeCustomerId, mode, filters, effPrefs]);
      const prevIds = lastContextKey.current === ctxKey ? [...lastRankedIds.current] : null;

      setLoadingRecs(true);
      try {
        const [recRes, histRes] = await Promise.all([
          api.recommend({
            streamId: stream.stream_id,
            customerId: activeCustomerId,
            mode,
            filters,
            preferences: effPrefs,
            k: 12,
          }),
          api.customerHistory(stream.stream_id, activeCustomerId),
        ]);

        const recIds = recRes.items.map((x) => x.article_id);
        const histIds = histRes.history.map((x) => x.article_id);
        const evIds = histRes.live_events.map((x) => x.article_id);
        const lookedUp = await api.lookupArticles([...recIds, ...histIds, ...evIds]);

        setArticlesById((prev) => ({ ...prev, ...lookedUp }));
        setRecommendations(recRes.items);
        setLastTrace(recRes.trace ?? null);
        setFallbackUsed(recRes.fallback);
        setCustomerHistory(histRes);

        if (computeDelta && prevIds && prevIds.length > 0) {
          const newCount = recIds.filter((id) => !prevIds.includes(id)).length;
          const movedCount = recIds.filter(
            (id, idx) => prevIds.includes(id) && prevIds.indexOf(id) !== idx,
          ).length;
          setComparison({ newCount, movedCount, previousOrder: prevIds });
        } else if (lastContextKey.current !== ctxKey) {
          setComparison(null);
        }

        lastContextKey.current = ctxKey;
        lastRankedIds.current = recIds;
      } catch (e) {
        showToast((e as Error).message || 'Error al actualizar recomendaciones');
      } finally {
        setLoadingRecs(false);
      }
    },
    [stream, activeCustomerId, visitorId, preferences, mode, filters, showToast],
  );

  useEffect(() => {
    if (ready && stream) {
      void refreshAll(false);
    }
  }, [ready, stream, activeCustomerId, mode, filters, preferences, refreshAll]);

  const setActiveCustomerId = useCallback((id: string) => {
    setComparison(null);
    setActiveCustomerIdState(id);
  }, []);

  const triggerAction = useCallback(
    async (kind: 'view' | 'click' | 'purchase', articleId: string) => {
      if (!stream || busyAction) return;
      setBusyAction(true);
      try {
        await api.recordAction({
          stream,
          customerId: activeCustomerId,
          articleId,
          kind,
        });

        const looked = await api.lookupArticles([articleId]);
        setArticlesById((prev) => ({ ...prev, ...looked }));
        const meta = looked[articleId] || articlesById[articleId];
        const itemTitle = meta?.prod_name || labelEs(meta?.product_type_name);

        if (kind === 'click') {
          setFavoritesByUser((prev) => ({
            ...prev,
            [activeCustomerId]: Array.from(new Set([...(prev[activeCustomerId] || []), articleId])),
          }));
          showToast(`Guardado en favoritos: ${itemTitle} · Re-rankeando selección`);
        } else if (kind === 'purchase') {
          setPurchasesByUser((prev) => ({
            ...prev,
            [activeCustomerId]: Array.from(new Set([...(prev[activeCustomerId] || []), articleId])),
          }));
          showToast(`Compra simulada: ${itemTitle} · Vector de sesión actualizado`);
        } else {
          setViewsByUser((prev) => ({
            ...prev,
            [activeCustomerId]: Array.from(new Set([...(prev[activeCustomerId] || []), articleId])),
          }));
        }

        await refreshAll(true);
      } catch {
        showToast('No se pudo registrar la interacción en este momento');
      } finally {
        setBusyAction(false);
      }
    },
    [stream, busyAction, activeCustomerId, articlesById, refreshAll, showToast],
  );

  const openDrawer = useCallback(
    (articleId: string, recordView = true) => {
      setDrawerArticleId(articleId);
      void api.lookupArticles([articleId]).then((m) => setArticlesById((prev) => ({ ...prev, ...m })));
      if (recordView) {
        void triggerAction('view', articleId);
      }
    },
    [triggerAction],
  );

  const closeDrawer = useCallback(() => setDrawerArticleId(null), []);

  const favorites = useMemo(
    () => new Set(favoritesByUser[activeCustomerId] || []),
    [favoritesByUser, activeCustomerId],
  );
  const purchases = useMemo(
    () => new Set(purchasesByUser[activeCustomerId] || []),
    [purchasesByUser, activeCustomerId],
  );
  const sessionCount =
    (favoritesByUser[activeCustomerId]?.length || 0) +
    (purchasesByUser[activeCustomerId]?.length || 0) +
    (viewsByUser[activeCustomerId]?.length || 0);

  const value = useMemo<ShopperContextValue>(
    () => ({
      ready,
      error,
      stream,
      visitorId,
      profiles,
      activeCustomerId,
      setActiveCustomerId,
      mode,
      setMode,
      filters,
      setFilters,
      preferences,
      setPreferences,
      filterOptions,
      recommendations,
      lastTrace,
      articlesById,
      customerHistory,
      fallbackUsed,
      loadingRecs,
      busyAction,
      comparison,
      favorites,
      purchases,
      sessionCount,
      drawerArticleId,
      openDrawer,
      closeDrawer,
      triggerAction,
      toast,
    }),
    [
      ready,
      error,
      stream,
      visitorId,
      profiles,
      activeCustomerId,
      setActiveCustomerId,
      mode,
      filters,
      preferences,
      filterOptions,
      recommendations,
      lastTrace,
      articlesById,
      customerHistory,
      fallbackUsed,
      loadingRecs,
      busyAction,
      comparison,
      favorites,
      purchases,
      sessionCount,
      drawerArticleId,
      openDrawer,
      closeDrawer,
      triggerAction,
      toast,
    ],
  );

  return <ShopperContext.Provider value={value}>{children}</ShopperContext.Provider>;
}

export function useShopper(): ShopperContextValue {
  const ctx = useContext(ShopperContext);
  if (!ctx) throw new Error('useShopper must be used within ShopperProvider');
  return ctx;
}
