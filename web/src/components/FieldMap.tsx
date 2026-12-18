"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Map as MapboxMap } from "mapbox-gl";
import "mapbox-gl/dist/mapbox-gl.css";
import { Plus, Minus, LocateFixed, Layers, Compass } from "lucide-react";
import data from "../geo.json";
import { type Item, color, place } from "../model";

type XY = [number, number];
const lookup = data.coords as Record<string, number[]>;
const coord = (p: Item) => lookup[place(p).zip]?.slice(0, 2) as XY | undefined;
const merc = (lat: number) =>
  (Math.log(Math.tan(((90 + lat) * Math.PI) / 360)) * 180) / Math.PI;
const paths = (lines: number[][][]) =>
  lines
    .map(
      (line) =>
        "M" +
        line
          .map(
            ([x, y]) =>
              ((x + 82) * 100).toFixed(1) +
              "," +
              ((merc(41) - merc(y)) * 100).toFixed(1),
          )
          .join("L"),
    )
    .join("");
const land = paths(data.land),
  counties = paths(data.counties);
const labels: [string, number, number][] = [
  ["MICHIGAN", -84.8, 43.65],
  ["INDIANA", -86.45, 40.3],
  ["OHIO", -82.45, 40.62],
  ["PENNSYLVANIA", -77.9, 41.22],
  ["LAKE ERIE", -81.46, 42.04],
  ["KENTUCKY", -84.6, 38.2],
  ["WEST VIRGINIA", -80.5, 38.64],
  ["ONTARIO", -81.1, 43.25],
  ["NEW YORK", -77.5, 42.63],
];
function padding(w: number, h: number) {
  return w >= 900
    ? { left: 446, top: Math.min(180, h * 0.23), bottom: 80, right: 110 }
    : w >= 700
      ? { left: 280, top: 215, bottom: 180, right: 55 }
      : { left: 36, top: h * 0.34, bottom: h * 0.325, right: 55 };
}
export default function FieldMap({
  items,
  selected,
  onSelect,
  token,
}: {
  items: Item[];
  selected?: Item;
  onSelect: (item: Item) => void;
  token: string;
}) {
  const frame = useRef<HTMLDivElement>(null),
    container = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState([1200, 800]),
    [w, h] = size;
  const [camera, setCamera] = useState({ x: 0, y: 0, k: 1 });
  const drag = useRef<number[] | null>(null);
  const [map, setMap] = useState<MapboxMap | null>(null),
    [offline, setOffline] = useState(false),
    [points, setPoints] = useState<Record<string, XY>>({});
  const features = useMemo(
    () =>
      items.flatMap((p) => {
        const xy = coord(p);
        return xy ? [{ p, xy }] : [];
      }),
    [items],
  );
  const bounds = useMemo(() => {
    const xs = features.map((f) => f.xy[0]),
      ys = features.map((f) => f.xy[1]);
    return features.length
      ? [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]
      : [-87, 38.7, -77, 43];
  }, [features]);
  const [left, south, right, north] = bounds;
  const pad = padding(w, h);
  const scale =
    Math.min(
      (w - pad.left - pad.right) / Math.max(right - left, 3),
      (h - pad.top - pad.bottom) / Math.max(merc(north) - merc(south), 3),
    ) * camera.k;
  const chosen = selected && coord(selected);
  const cx = chosen?.[0] ?? (left + right) / 2,
    cy = chosen ? merc(chosen[1]) : (merc(south) + merc(north)) / 2;
  const ox = (w + pad.left - pad.right) / 2 + camera.x - (cx + 82) * scale,
    oy = (h + pad.top - pad.bottom) / 2 + camera.y + (cy - merc(41)) * scale;
  const project = ([x, y]: XY): XY => [
    ox + (x + 82) * scale,
    oy + (merc(41) - merc(y)) * scale,
  ];
  useEffect(() => {
    const observer = new ResizeObserver(([e]) =>
      setSize([e.contentRect.width, e.contentRect.height]),
    );
    observer.observe(frame.current!);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (!token.startsWith("pk.") || offline) return;
    let alive = true,
      m: MapboxMap | undefined;
    import("mapbox-gl")
      .then(({ default: mapboxgl }) => {
        if (!alive || !container.current || !mapboxgl.supported()) return;
        m = new mapboxgl.Map({
          container: container.current,
          accessToken: token,
          style: "mapbox://styles/mapbox/standard",
          projection: "globe",
          center: [-82, 41],
          zoom: 5.7,
          pitch: 20,
          bearing: 0,
          config: {
            basemap: {
              lightPreset: "night",
              theme: "monochrome",
              show3dObjects: false,
              showPointOfInterestLabels: false,
              showTransitLabels: false,
            },
          },
          attributionControl: false,
        });
        m.addControl(
          new mapboxgl.AttributionControl({ compact: true }),
          "bottom-right",
        );
        m.once("load", () => {
          if (alive && m) setMap(m);
        });
      })
      .catch(() => {
        if (alive) setOffline(true);
      });
    return () => {
      alive = false;
      m?.remove();
    };
  }, [token, offline]);
  const ready = map && !offline;
  function reset() {
    setCamera({ x: 0, y: 0, k: selected ? 1.75 : 1 });
    if (!ready) return;
    map.resize();
    const paddingValue = padding(w, h);
    if (chosen)
      map.easeTo({
        center: chosen,
        zoom: 8.2,
        padding: paddingValue,
        retainPadding: false,
        duration: 550,
      });
    else
      map.fitBounds(
        [
          [left, south],
          [right, north],
        ],
        {
          padding: paddingValue,
          retainPadding: false,
          maxZoom: 7.4,
          duration: 450,
          bearing: 0,
          pitch: 0,
        },
      );
  }
  useEffect(() => {
    const id = requestAnimationFrame(reset);
    return () => cancelAnimationFrame(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, features, map, offline, w, h]);
  useEffect(() => {
    if (!map || offline) return;
    const update = () => {
      const next: Record<string, XY> = {};
      features.forEach(({ p, xy }) => {
        const pos = map.project(xy);
        next[p.id] = [pos.x, pos.y];
      });
      setPoints(next);
    };
    map.on("move", update);
    const id = requestAnimationFrame(update);
    return () => {
      map.off("move", update);
      cancelAnimationFrame(id);
    };
  }, [map, offline, features]);
  function zoom(f: number) {
    if (ready) map.zoomTo(map.getZoom() + Math.log2(f));
    else setCamera((c) => ({ ...c, k: Math.min(8, Math.max(0.6, c.k * f)) }));
  }
  const busy: XY[] = [];
  const pins = features
    .map(({ p, xy }) => ({ p, point: ready ? points[p.id] : project(xy) }))
    .filter(({ point }) => !!point);
  return (
    <div ref={frame} className="map-canvas atlas">
      <div
        className="map-canvas"
        ref={container}
        style={{ visibility: ready ? "visible" : "hidden" }}
      />
      {!ready && (
        <svg
          className="geography"
          width={w}
          height={h}
          onPointerDown={(e) => {
            e.currentTarget.setPointerCapture(e.pointerId);
            drag.current = [e.clientX - camera.x, e.clientY - camera.y];
          }}
          onPointerMove={(e) => {
            if (drag.current)
              setCamera({
                ...camera,
                x: e.clientX - drag.current[0],
                y: e.clientY - drag.current[1],
              });
          }}
          onPointerUp={() => (drag.current = null)}
          onPointerCancel={() => (drag.current = null)}
          onWheel={(e) => zoom(e.deltaY > 0 ? 0.9 : 1.1)}
        >
          <g transform={`translate(${ox},${oy}) scale(${scale / 100})`}>
            <path
              d={land}
              fill="#172431"
              stroke="#506174"
              strokeWidth={1.2}
              vectorEffect="non-scaling-stroke"
            />
            <path
              d={counties}
              fill="none"
              stroke="#273948"
              strokeWidth={0.8}
              vectorEffect="non-scaling-stroke"
            />
          </g>
          {labels.map(([label, x, y]) => {
            const [a, b] = project([x, y]);
            return (
              <text key={label} x={a} y={b} textAnchor="middle">
                {label}
              </text>
            );
          })}
        </svg>
      )}
      <div className="shade" />
      {pins.map(({ p, point: [x, y] }) => {
        const loc = place(p),
          active = selected?.id === p.id;
        const label =
          active ||
          (!selected &&
            p.state !== "Matched" &&
            w > 620 &&
            x > 398 &&
            !busy.some(
              ([a, b]) => Math.abs(x - a) < 102 && Math.abs(y - b) < 27,
            ) &&
            !pins.some(
              ({ p: q, point: [a, b] }) =>
                q !== p &&
                Math.abs(y - b) < 15 &&
                a > x &&
                a - x < loc.city.length * 7 + 18,
            ));
        if (label) busy.push([x, y]);
        return (
          <button
            key={p.id}
            className={
              "pin " +
              (active ? "focused " : "") +
              (p.state === "Matched" ? "aligned" : "")
            }
            style={{ left: x, top: y, color: color(p) }}
            title={loc.name + " · " + p.kind}
            aria-label={loc.name + " · " + p.kind}
            onClick={() => onSelect(p)}
          >
            <i />
            {label && <span>{loc.city}</span>}
          </button>
        );
      })}
      <div className="map-controls">
        <button aria-label="Zoom in" onClick={() => zoom(1.5)}>
          <Plus size={17} />
        </button>
        <button aria-label="Zoom out" onClick={() => zoom(1 / 1.5)}>
          <Minus size={17} />
        </button>
        <button aria-label="Recenter map" onClick={reset}>
          <LocateFixed size={18} />
        </button>
        {token && (
          <button
            aria-label="Switch basemap"
            aria-pressed={!!ready}
            onClick={() => {
              setMap(null);
              setOffline(!offline);
            }}
          >
            <Layers size={18} />
          </button>
        )}
        {ready && (
          <button
            aria-label="Reset north"
            onClick={() => map.resetNorthPitch()}
          >
            <Compass size={18} />
          </button>
        )}
      </div>
      <div className="map-caption">
        ZIP CENTERS · APPROXIMATE
        <span>{ready ? "MAPBOX STANDARD" : "U.S. CENSUS · REGIONAL VIEW"}</span>
      </div>
    </div>
  );
}
