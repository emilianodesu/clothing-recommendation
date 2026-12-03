import { Crosshair, Maximize2, Minus, Plus } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api, type ArticleMeta, type GalaxyData, imageUrl } from '../api';
import { useShopper } from '../context/ShopperContext';
import { formatInt, getReasonMeta, labelEs, SECTION_GALAXY_COLORS, sectionEs } from '../i18n';

interface Camera {
  cx: number; // world center x in [-1, 1]
  cy: number; // world center y in [-1, 1]
  scale: number; // zoom factor (1 = full galaxy fits viewport)
}

interface HoverState {
  idx: number;
  articleId: string;
  sx: number;
  sy: number;
  highlightKind?: 'rec' | 'history';
  recRank?: number;
  recReason?: string;
}

export function Mapa() {
  const [searchParams] = useSearchParams();
  const focusParam = searchParams.get('article');

  const {
    profiles,
    visitorId,
    activeCustomerId,
    setActiveCustomerId,
    recommendations,
    customerHistory,
    articlesById,
    openDrawer,
  } = useShopper();

  const [galaxy, setGalaxy] = useState<GalaxyData | null>(null);
  const [mapError, setMapError] = useState<string | null>(null);
  const [hiddenSecs, setHiddenSecs] = useState<Set<number>>(new Set());
  const [showArcs, setShowArcs] = useState(true);
  const [focusedAid, setFocusedAid] = useState<string | null>(focusParam);
  const [hover, setHover] = useState<HoverState | null>(null);
  const [hoverMeta, setHoverMeta] = useState<ArticleMeta | null>(null);
  const [cam, setCam] = useState<Camera>({ cx: 0, cy: 0, scale: 1 });
  const [viewport, setViewport] = useState<{ w: number; h: number }>({ w: 1280, h: 760 });

  const baseCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const overlayCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const dragRef = useRef<{ dragging: boolean; startX: number; startY: number; cx0: number; cy0: number; moved: boolean }>({
    dragging: false,
    startX: 0,
    startY: 0,
    cx0: 0,
    cy0: 0,
    moved: false,
  });

  useEffect(() => {
    api
      .galaxyMap()
      .then((g) => {
        setGalaxy(g);
        if (focusParam && g.aidIndex.has(focusParam)) {
          const i = g.aidIndex.get(focusParam)!;
          setCam({ cx: g.pos[i * 2], cy: g.pos[i * 2 + 1], scale: 4.2 });
          setFocusedAid(focusParam);
        }
      })
      .catch((e: Error) => setMapError(e.message || 'No se pudo cargar el mapa'));
  }, [focusParam]);

  // Fetch metadata when hovering a star
  useEffect(() => {
    if (!hover) {
      setHoverMeta(null);
      return;
    }
    const cached = articlesById[hover.articleId];
    if (cached) {
      setHoverMeta(cached);
      return;
    }
    let alive = true;
    const t = window.setTimeout(() => {
      api
        .lookupArticles([hover.articleId])
        .then((res) => {
          if (alive && res[hover.articleId]) setHoverMeta(res[hover.articleId]);
        })
        .catch(() => {});
    }, 60);
    return () => {
      alive = false;
      window.clearTimeout(t);
    };
  }, [hover, articlesById]);

  const historyIds = useMemo(() => {
    const base = customerHistory?.history.map((h) => h.article_id) || [];
    const live = customerHistory?.live_events.map((e) => e.article_id) || [];
    return Array.from(new Set([...live, ...base])).slice(0, 10);
  }, [customerHistory]);

  // Draw point cloud + arcs whenever galaxy, camera, filters, or active shopper change
  useEffect(() => {
    const baseC = baseCanvasRef.current;
    const overC = overlayCanvasRef.current;
    if (!baseC || !overC || !galaxy) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const rect = baseC.getBoundingClientRect();
    const w = Math.max(1, Math.floor(rect.width));
    const h = Math.max(1, Math.floor(rect.height));
    if (viewport.w !== w || viewport.h !== h) {
      setViewport({ w, h });
    }

    if (baseC.width !== w * dpr || baseC.height !== h * dpr) {
      baseC.width = w * dpr;
      baseC.height = h * dpr;
      overC.width = w * dpr;
      overC.height = h * dpr;
    }

    const ctx = baseC.getContext('2d');
    const octx = overC.getContext('2d');
    if (!ctx || !octx) return;

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    octx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Background canvas clear (warm obsidian editorial canvas with subtle bronze radial glow)
    ctx.fillStyle = '#0F0D0C';
    ctx.fillRect(0, 0, w, h);
    if (typeof ctx.createRadialGradient === 'function') {
      const grad = ctx.createRadialGradient(w * 0.5, h * 0.5, 20, w * 0.5, h * 0.5, Math.max(w, h) * 0.62);
      grad.addColorStop(0, 'rgba(92, 62, 46, 0.28)');
      grad.addColorStop(1, 'rgba(15, 13, 12, 0)');
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, w, h);
    }

    const halfSpan = Math.min(w, h) * 0.44 * cam.scale;
    const toScreenX = (wx: number) => w * 0.5 + (wx - cam.cx) * halfSpan;
    const toScreenY = (wy: number) => h * 0.5 - (wy - cam.cy) * halfSpan;

    const rgbPalette = SECTION_GALAXY_COLORS.map((hex) => [
      parseInt(hex.slice(1, 3), 16),
      parseInt(hex.slice(3, 5), 16),
      parseInt(hex.slice(5, 7), 16),
    ]);

    const dimFactor = showArcs && recommendations.length > 0 ? 0.55 : 0.88;
    const pointRadius = cam.scale > 3.2 ? 2 : 1;

    if (typeof ctx.getImageData === 'function' && typeof ctx.putImageData === 'function') {
      const imgData = ctx.getImageData(0, 0, w * dpr, h * dpr);
      const buf = imgData.data;
      const pw = w * dpr;
      const ph = h * dpr;

      for (let i = 0; i < galaxy.count; i++) {
        const sCode = galaxy.sec[i];
        if (hiddenSecs.has(sCode)) continue;

        const wx = galaxy.pos[i * 2];
        const wy = galaxy.pos[i * 2 + 1];
        const px = Math.round(toScreenX(wx) * dpr);
        const py = Math.round(toScreenY(wy) * dpr);
        if (px < 1 || px >= pw - 1 || py < 1 || py >= ph - 1) continue;

        const [cr, cg, cb] = rgbPalette[sCode] || rgbPalette[5];
        const popBoost = 0.32 + (galaxy.pop[i] / 255) * 0.68;
        const alpha = popBoost * dimFactor;

        for (let dy = -pointRadius + 1; dy <= pointRadius - 1; dy++) {
          for (let dx = -pointRadius + 1; dx <= pointRadius - 1; dx++) {
            const idx = ((py + dy) * pw + (px + dx)) * 4;
            buf[idx] = Math.min(255, buf[idx] + cr * alpha);
            buf[idx + 1] = Math.min(255, buf[idx + 1] + cg * alpha);
            buf[idx + 2] = Math.min(255, buf[idx + 2] + cb * alpha);
            buf[idx + 3] = 255;
          }
        }
        if (cam.scale > 1.7 || galaxy.pop[i] > 190) {
          const glow = alpha * 0.36;
          for (const [ox, oy] of [
            [1, 0],
            [-1, 0],
            [0, 1],
            [0, -1],
          ]) {
            const idx = ((py + oy) * pw + (px + ox)) * 4;
            buf[idx] = Math.min(255, buf[idx] + cr * glow);
            buf[idx + 1] = Math.min(255, buf[idx + 1] + cg * glow);
            buf[idx + 2] = Math.min(255, buf[idx + 2] + cb * glow);
          }
        }
      }
      ctx.putImageData(imgData, 0, 0);
    } else {
      // Fallback batched fillRect rendering for minimal canvas implementations
      for (let sCode = 0; sCode < SECTION_GALAXY_COLORS.length; sCode++) {
        if (hiddenSecs.has(sCode)) continue;
        ctx.fillStyle = SECTION_GALAXY_COLORS[sCode];
        ctx.globalAlpha = 0.65 * dimFactor;
        for (let i = 0; i < galaxy.count; i++) {
          if (galaxy.sec[i] !== sCode) continue;
          const sx = toScreenX(galaxy.pos[i * 2]);
          const sy = toScreenY(galaxy.pos[i * 2 + 1]);
          if (sx < 0 || sx > w || sy < 0 || sy > h) continue;
          ctx.fillRect(sx - 1, sy - 1, 2, 2);
        }
      }
      ctx.globalAlpha = 1;
    }

    // Overlay layer: live recommendation arcs + hover/focus rings (cluster labels rendered via crisp DOM)
    octx.clearRect(0, 0, w, h);

    // Draw live recommendation arcs from customer history centroid/items to Top-12 recommendations!
    if (showArcs) {
      const histPts: Array<{ x: number; y: number; aid: string }> = [];
      for (const hid of historyIds) {
        const idx = galaxy.aidIndex.get(hid);
        if (idx !== undefined) {
          histPts.push({
            x: toScreenX(galaxy.pos[idx * 2]),
            y: toScreenY(galaxy.pos[idx * 2 + 1]),
            aid: hid,
          });
        }
      }

      const recPts: Array<{ x: number; y: number; aid: string; rank: number; color: string }> = [];
      recommendations.forEach((rec, rIdx) => {
        const idx = galaxy.aidIndex.get(rec.article_id);
        if (idx !== undefined) {
          recPts.push({
            x: toScreenX(galaxy.pos[idx * 2]),
            y: toScreenY(galaxy.pos[idx * 2 + 1]),
            aid: rec.article_id,
            rank: rIdx + 1,
            color: getReasonMeta(rec.reason).arcColor,
          });
        }
      });

      // Connect each recommendation to its closest history star (if any)
      if (histPts.length > 0 && recPts.length > 0) {
        for (const rp of recPts) {
          let bestH = histPts[0];
          let bestDist = Infinity;
          for (const hp of histPts) {
            const d = Math.hypot(rp.x - hp.x, rp.y - hp.y);
            if (d < bestDist) {
              bestDist = d;
              bestH = hp;
            }
          }
          const mx = (bestH.x + rp.x) / 2;
          const my = (bestH.y + rp.y) / 2 - Math.min(90, bestDist * 0.24);

          octx.save();
          octx.strokeStyle = rp.color;
          octx.globalAlpha = 0.62;
          octx.lineWidth = 1.6;
          octx.beginPath();
          octx.moveTo(bestH.x, bestH.y);
          octx.quadraticCurveTo(mx, my, rp.x, rp.y);
          octx.stroke();
          octx.restore();
        }
      }

      // Draw history anchor nodes (warm champagne gold)
      for (const hp of histPts) {
        octx.beginPath();
        octx.arc(hp.x, hp.y, 6, 0, Math.PI * 2);
        octx.fillStyle = '#F5C97B';
        octx.fill();
        octx.lineWidth = 2;
        octx.strokeStyle = '#0F0D0C';
        octx.stroke();
      }

      // Draw recommended nodes with rank halo
      for (const rp of recPts) {
        octx.beginPath();
        octx.arc(rp.x, rp.y, 11, 0, Math.PI * 2);
        octx.fillStyle = `${rp.color}30`;
        octx.fill();

        octx.beginPath();
        octx.arc(rp.x, rp.y, 6, 0, Math.PI * 2);
        octx.fillStyle = rp.color;
        octx.fill();
        octx.lineWidth = 1.8;
        octx.strokeStyle = '#0F0D0C';
        octx.stroke();
      }
    }

    // Highlight focused or hovered garment
    for (const targetAid of [focusedAid, hover?.articleId]) {
      if (!targetAid) continue;
      const idx = galaxy.aidIndex.get(targetAid);
      if (idx === undefined) continue;
      const sx = toScreenX(galaxy.pos[idx * 2]);
      const sy = toScreenY(galaxy.pos[idx * 2 + 1]);

      octx.beginPath();
      octx.arc(sx, sy, 13, 0, Math.PI * 2);
      octx.strokeStyle = '#FFFFFF';
      octx.lineWidth = 2;
      octx.stroke();

      octx.beginPath();
      octx.arc(sx, sy, 4.5, 0, Math.PI * 2);
      octx.fillStyle = '#FFFFFF';
      octx.fill();
    }
  }, [galaxy, cam, hiddenSecs, showArcs, historyIds, recommendations, focusedAid, hover]);

  const getaidAtIndex = (g: GalaxyData, idx: number): string =>
    g.aid_packed_u32 ? String(g.aids[idx]).padStart(10, '0') : g.fallback_aids[idx] || '';

  const findNearestStar = (clientX: number, clientY: number): HoverState | null => {
    const overC = overlayCanvasRef.current;
    if (!overC || !galaxy) return null;
    const rect = overC.getBoundingClientRect();
    const mx = clientX - rect.left;
    const my = clientY - rect.top;
    const w = rect.width;
    const h = rect.height;
    const halfSpan = Math.min(w, h) * 0.44 * cam.scale;

    // 1. Priority magnetic hit-testing on highlighted nodes (recommendations & history anchors)
    if (showArcs) {
      let bestPriority: HoverState | null = null;
      let bestPriorityD2 = 22 * 22; // generous 22px snap radius even when zoomed out

      for (let rIdx = 0; rIdx < recommendations.length; rIdx++) {
        const rec = recommendations[rIdx];
        const idx = galaxy.aidIndex.get(rec.article_id);
        if (idx === undefined) continue;
        const sx = w * 0.5 + (galaxy.pos[idx * 2] - cam.cx) * halfSpan;
        const sy = h * 0.5 - (galaxy.pos[idx * 2 + 1] - cam.cy) * halfSpan;
        const d2 = (sx - mx) * (sx - mx) + (sy - my) * (sy - my);
        if (d2 < bestPriorityD2) {
          bestPriorityD2 = d2;
          bestPriority = {
            idx,
            articleId: rec.article_id,
            sx: clientX,
            sy: clientY,
            highlightKind: 'rec',
            recRank: rIdx + 1,
            recReason: rec.reason,
          };
        }
      }

      for (const aid of historyIds) {
        const idx = galaxy.aidIndex.get(aid);
        if (idx === undefined) continue;
        const sx = w * 0.5 + (galaxy.pos[idx * 2] - cam.cx) * halfSpan;
        const sy = h * 0.5 - (galaxy.pos[idx * 2 + 1] - cam.cy) * halfSpan;
        const d2 = (sx - mx) * (sx - mx) + (sy - my) * (sy - my);
        if (d2 < bestPriorityD2) {
          bestPriorityD2 = d2;
          bestPriority = {
            idx,
            articleId: aid,
            sx: clientX,
            sy: clientY,
            highlightKind: 'history',
          };
        }
      }

      if (bestPriority) return bestPriority;
    }

    // 2. Fallback to background catalog cloud
    let bestIdx = -1;
    let bestD2 = 16 * 16; // 16px hit radius

    for (let i = 0; i < galaxy.count; i++) {
      if (hiddenSecs.has(galaxy.sec[i])) continue;
      const sx = w * 0.5 + (galaxy.pos[i * 2] - cam.cx) * halfSpan;
      const sy = h * 0.5 - (galaxy.pos[i * 2 + 1] - cam.cy) * halfSpan;
      const dx = sx - mx;
      const dy = sy - my;
      const d2 = dx * dx + dy * dy;
      if (d2 < bestD2) {
        bestD2 = d2;
        bestIdx = i;
      }
    }
    if (bestIdx < 0) return null;
    return {
      idx: bestIdx,
      articleId: getaidAtIndex(galaxy, bestIdx),
      sx: clientX,
      sy: clientY,
    };
  };

  const focusActiveTrajectory = () => {
    if (!galaxy) return;
    const pts: Array<[number, number]> = [];
    for (const aid of historyIds) {
      const idx = galaxy.aidIndex.get(aid);
      if (idx !== undefined) pts.push([galaxy.pos[idx * 2], galaxy.pos[idx * 2 + 1]]);
    }
    for (const rec of recommendations) {
      const idx = galaxy.aidIndex.get(rec.article_id);
      if (idx !== undefined) pts.push([galaxy.pos[idx * 2], galaxy.pos[idx * 2 + 1]]);
    }
    if (!pts.length) {
      setCam({ cx: 0, cy: 0, scale: 1 });
      return;
    }
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;
    for (const [x, y] of pts) {
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
    }
    const span = Math.max(maxX - minX, maxY - minY, 0.14);
    const targetScale = Math.max(1.4, Math.min(8.5, 1.35 / span));
    setCam({ cx: (minX + maxX) / 2, cy: (minY + maxY) / 2, scale: targetScale });
  };

  const toggleSection = (code: number) => {
    if (!galaxy) return;
    setHiddenSecs((prev) => {
      const allCodes = galaxy.sections.map((s) => s.code);
      if (prev.size === 0) {
        // First click isolates that collection!
        return new Set(allCodes.filter((c) => c !== code));
      }
      const next = new Set(prev);
      if (next.has(code)) next.delete(code);
      else next.add(code);
      if (next.size >= allCodes.length) return new Set();
      return next;
    });
  };

  return (
    <section className="galaxy-stage" aria-label="Mapa SVD interactivo del catálogo H&M">
      <canvas ref={baseCanvasRef} className="galaxy-canvas" aria-hidden="true" />
      <canvas
        ref={overlayCanvasRef}
        className="galaxy-canvas"
        onMouseDown={(e) => {
          dragRef.current = {
            dragging: true,
            startX: e.clientX,
            startY: e.clientY,
            cx0: cam.cx,
            cy0: cam.cy,
            moved: false,
          };
        }}
        onMouseMove={(e) => {
          if (dragRef.current.dragging && overlayCanvasRef.current) {
            const dx = e.clientX - dragRef.current.startX;
            const dy = e.clientY - dragRef.current.startY;
            if (Math.hypot(dx, dy) > 3) dragRef.current.moved = true;
            const rect = overlayCanvasRef.current.getBoundingClientRect();
            const halfSpan = Math.min(rect.width, rect.height) * 0.44 * cam.scale;
            setCam((prev) => ({
              ...prev,
              cx: Math.max(-1.2, Math.min(1.2, dragRef.current.cx0 - dx / halfSpan)),
              cy: Math.max(-1.2, Math.min(1.2, dragRef.current.cy0 + dy / halfSpan)),
            }));
            setHover(null);
            return;
          }
          setHover(findNearestStar(e.clientX, e.clientY));
        }}
        onMouseUp={(e) => {
          const wasMoved = dragRef.current.moved;
          dragRef.current.dragging = false;
          if (!wasMoved) {
            const hit = findNearestStar(e.clientX, e.clientY);
            if (hit) {
              setFocusedAid(hit.articleId);
              openDrawer(hit.articleId, true);
            }
          }
        }}
        onMouseLeave={() => {
          dragRef.current.dragging = false;
          setHover(null);
        }}
        onWheel={(e) => {
          e.preventDefault();
          const factor = e.deltaY < 0 ? 1.22 : 1 / 1.22;
          setCam((prev) => ({
            ...prev,
            scale: Math.max(0.75, Math.min(18, prev.scale * factor)),
          }));
        }}
      />

      {/* Crisp DOM Cluster Region Labels */}
      {galaxy && (
        <div style={{ position: 'absolute', inset: 0, pointerEvents: 'none', zIndex: 4 }} aria-hidden="true">
          {galaxy.regions.map((reg, i) => {
            if (hiddenSecs.has(reg.section_code)) return null;
            const halfSpan = Math.min(viewport.w, viewport.h) * 0.44 * cam.scale;
            const sx = viewport.w * 0.5 + (reg.x - cam.cx) * halfSpan;
            const sy = viewport.h * 0.5 - (reg.y - cam.cy) * halfSpan;
            if (sx < 60 || sx > viewport.w - 60 || sy < 50 || sy > viewport.h - 60) return null;
            return (
              <span
                key={`${reg.section}-${reg.label}-${i}`}
                style={{
                  position: 'absolute',
                  left: sx,
                  top: sy,
                  transform: 'translate(-50%, -50%)',
                  fontFamily: 'var(--f-mono)',
                  fontSize: '0.66rem',
                  fontWeight: 600,
                  letterSpacing: '0.06em',
                  textTransform: 'uppercase',
                  padding: '2px 8px',
                  borderRadius: 999,
                  background: 'rgba(11, 12, 14, 0.76)',
                  border: '1px solid rgba(255, 255, 255, 0.1)',
                  color: SECTION_GALAXY_COLORS[reg.section_code] || '#E5E3DC',
                  whiteSpace: 'nowrap',
                }}
              >
                {reg.label}
              </span>
            );
          })}
        </div>
      )}

      {/* Top-Left Editorial Header HUD */}
      <div className="galaxy-hud-top">
        <p className="eyebrow" style={{ color: '#F5C97B', marginBottom: 6 }}>
          Atlas de Estilo · Proyección SVD 64D
        </p>
        <h1 style={{ fontSize: '1.45rem', fontWeight: 630, letterSpacing: '-0.02em', lineHeight: 1.15 }}>
          Mapa de afinidad del catálogo{' '}
          <span style={{ color: 'rgba(245,244,240,0.6)', fontWeight: 400 }}>
            ({galaxy ? formatInt(galaxy.total_catalog || galaxy.count) : '104,547'} referencias)
          </span>
        </h1>
        <p style={{ marginTop: 8, fontSize: '0.82rem', color: 'rgba(245,244,240,0.74)', lineHeight: 1.5 }}>
          La cercanía nace de compras reales ponderadas con BM25 + SVD: los vecindarios reflejan afinidad de estilo
          sin etiquetas manuales. Pasa el cursor sobre cualquier nodo resaltado o haz clic para inspeccionarlo.
        </p>
        {mapError && <p style={{ marginTop: 8, color: '#FCA5A5', fontSize: '0.82rem' }}>{mapError}</p>}
      </div>

      {/* Top-Right Trajectory Controls HUD */}
      <aside className="galaxy-hud-right">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
          <span style={{ fontFamily: 'var(--f-mono)', fontSize: '0.72rem', color: '#F5C97B' }}>
            RUTA DE RECOMENDACIÓN
          </span>
          <label style={{ fontSize: '0.78rem', display: 'inline-flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={showArcs}
              onChange={(e) => setShowArcs(e.target.checked)}
            />
            Mostrar enlaces
          </label>
        </div>

        <select
          value={activeCustomerId}
          onChange={(e) => setActiveCustomerId(e.target.value)}
          style={{
            width: '100%',
            padding: '8px 12px',
            borderRadius: 8,
            background: 'rgba(255,255,255,0.08)',
            border: '1px solid rgba(255,255,255,0.16)',
            color: '#fff',
            fontSize: '0.82rem',
          }}
          aria-label="Cambiar perfil en el mapa"
        >
          <option value={visitorId} style={{ color: '#000' }}>
            ✦ Nuevo visitante (Cold-Start)
          </option>
          {profiles.map((p, i) => (
            <option key={p.customer_id} value={p.customer_id} style={{ color: '#000' }}>
              Perfil {String(i + 1).padStart(2, '0')} · {p.label}
            </option>
          ))}
        </select>

        <div
          style={{
            marginTop: 14,
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            gap: 8,
            fontSize: '0.74rem',
            color: 'rgba(245,244,240,0.78)',
          }}
        >
          <span>
            <b style={{ color: '#F5C97B' }}>●</b> Anclas historial ({historyIds.length})
          </span>
          <span>
            <b style={{ color: '#5EC2F2' }}>●</b> Canasta conjunta (BM25)
          </span>
          <span>
            <b style={{ color: '#6BE0B0' }}>●</b> Vecindario SVD
          </span>
          <span>
            <b style={{ color: '#FFBE5C' }}>●</b> Tendencia segmento
          </span>
        </div>

        <button
          type="button"
          onClick={focusActiveTrajectory}
          style={{
            marginTop: 12,
            width: '100%',
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 6,
            padding: '7px 10px',
            borderRadius: 8,
            border: '1px solid rgba(245, 201, 123, 0.35)',
            background: 'rgba(245, 201, 123, 0.1)',
            color: '#F5C97B',
            fontSize: '0.76rem',
            fontWeight: 600,
            cursor: 'pointer',
          }}
        >
          <Crosshair size={13} />
          Enfocar ruta del comprador
        </button>
      </aside>

      {/* Bottom Interactive Section Filter Legend */}
      {galaxy && (
        <div className="galaxy-legend" role="group" aria-label="Filtrar colecciones en el mapa">
          {galaxy.sections.map((sec) => {
            const off = hiddenSecs.has(sec.code);
            return (
              <button
                key={sec.key}
                type="button"
                className={`galaxy-legend__pill${off ? ' galaxy-legend__pill--off' : ''}`}
                onClick={() => toggleSection(sec.code)}
              >
                <span
                  style={{
                    width: 9,
                    height: 9,
                    borderRadius: '50%',
                    background: SECTION_GALAXY_COLORS[sec.code] || '#ccc',
                  }}
                />
                <span>{sec.label}</span>
                <span style={{ fontFamily: 'var(--f-mono)', fontSize: '0.7rem', opacity: 0.65 }}>
                  {formatInt(sec.count)}
                </span>
              </button>
            );
          })}
          {hiddenSecs.size > 0 && (
            <button
              type="button"
              className="galaxy-legend__pill"
              style={{ borderColor: 'rgba(255,255,255,0.4)', color: '#fff' }}
              onClick={() => setHiddenSecs(new Set())}
            >
              Ver todas
            </button>
          )}
        </div>
      )}

      {/* Zoom Controls */}
      <div className="galaxy-zoom">
        <button
          type="button"
          aria-label="Acercar mapa"
          onClick={() => setCam((c) => ({ ...c, scale: Math.min(18, c.scale * 1.65) }))}
        >
          <Plus size={16} />
        </button>
        <button
          type="button"
          aria-label="Alejar mapa"
          onClick={() => setCam((c) => ({ ...c, scale: Math.max(0.75, c.scale / 1.65) }))}
        >
          <Minus size={16} />
        </button>
        <button
          type="button"
          aria-label="Centrar galaxia completa"
          onClick={() => {
            setFocusedAid(null);
            setCam({ cx: 0, cy: 0, scale: 1 });
          }}
        >
          <Maximize2 size={15} />
        </button>
      </div>

      {/* Floating Star Tooltip with Real Garment Photo */}
      {hover && (
        <div
          className="galaxy-tooltip"
          style={{
            left: Math.min(window.innerWidth - 266, hover.sx + 16),
            top: Math.max(64, hover.sy - 36),
          }}
        >
          <img src={imageUrl(hover.articleId)} alt={hover.articleId} />
          <div style={{ minWidth: 0 }}>
            <div
              style={{
                fontSize: '0.82rem',
                fontWeight: 600,
                whiteSpace: 'nowrap',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
              }}
            >
              {hoverMeta?.prod_name || labelEs(hoverMeta?.product_type_name, 'Cargando prenda…')}
            </div>
            <div style={{ fontSize: '0.73rem', color: 'rgba(245,244,240,0.7)', marginTop: 2 }}>
              {sectionEs(hoverMeta?.index_group_name, '')} · {labelEs(hoverMeta?.colour_group_name, '')}
            </div>
            <div
              style={{
                fontFamily: 'var(--f-mono)',
                fontSize: '0.67rem',
                color: '#F5C97B',
                marginTop: 4,
              }}
            >
              {hover.highlightKind === 'rec'
                ? `#${hover.recRank} Recomendada · ${getReasonMeta(hover.recReason).short}`
                : hover.highlightKind === 'history'
                  ? '● Ancla de tu historial · Clic para abrir'
                  : `ART. ${hover.articleId} · Clic para abrir`}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
