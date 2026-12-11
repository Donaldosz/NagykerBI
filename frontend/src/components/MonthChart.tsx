// A chart of calendar months: bars side by side in each month on the left axis (e.g. this year and a
// year earlier), and optionally a share as a line with dots on its own right axis from 0 (margin %).
// Pointing at a month (mouse over, a tap, keyboard focus) highlights its column and shows its
// figures in a small table beside it; nothing is shown while no month is pointed at. A tap on the
// same month again or anywhere outside the chart hides it; on a phone there is no hover.
//
// Drawn as SVG by React elements, never from a string: no dangerouslySetInnerHTML, no <script>,
// <foreignObject>, <style>, <use>, <image>, links or event attributes in the SVG, and every number
// checked to be finite before it becomes a coordinate. Text from the data goes in as text nodes,
// which React escapes. Colours come from classes in styles.css: the Content Security Policy forbids
// <style> and style attributes in markup (positions set from script, as React's style prop does, are
// allowed). The table and the month buttons are plain HTML over the drawing.
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type RefObject } from "react";

import { monthLetter, monthName, monthShort, yearOf } from "../format";
import { T } from "../strings";

// ── Config ──────────────────────────────────────────────────────────────
const PAD_TOP = 12;            // px above the highest tick
const PAD_BOTTOM = 40;         // px for the month names and the year under them
const AXIS_LEFT = 64;          // px for the left axis' labels
const AXIS_RIGHT = 48;         // px for the right axis' labels (only with a line)
const BAR_MAX = 22;            // px, the widest bar
const BAR_GAP = 2;             // px between the bars of a month
const TICKS = 4;               // gridlines above the baseline (about)
const SHORT_NAMES_FROM = 40;   // px per month from which the names are short words, not letters
const TIP_GAP = 8;             // px between the column and its table
// ────────────────────────────────────────────────────────────────────────

export interface BarSeries {
  label: string;
  values: (number | null)[];             // one per month; null: no bar
  variant: "main" | "compare";
}

export interface LineSeries {
  label: string;
  values: (number | null)[];             // shares (0.25 = 25 %); null: no point, the line breaks
}

export interface Detail {
  label: string;
  value: string;
  mark?: "main" | "compare" | "line";    // the key drawn before the label
  tone?: "up" | "down";                  // a change: up green, down red
}

interface Props {
  caption: string;
  months: string[];                      // first days of the months, oldest first
  partial?: boolean[];                   // a month not over yet: drawn lighter
  bars: BarSeries[];
  barTick: (value: number) => string;    // a label of the left axis
  line?: LineSeries;
  lineTick?: (value: number) => string;  // a label of the right axis
  details: (index: number) => Detail[];  // a month's rows in its table (and its words for screen readers)
}

type Num = number | null;

function finite(value: Num | undefined): Num {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** A round step for about `count` ticks up to `max` (1, 2, 2.5 or 5 × a power of ten). */
function niceStep(max: number, count: number): number {
  if (max <= 0) return 1;
  const raw = max / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].find((f) => f * power >= raw) ?? 10;
  return step * power;
}

/** The axis from min (≤ 0) to max (≥ 0) in round steps: its ends and its ticks. */
function axis(values: Num[], count: number): { low: number; high: number; ticks: number[] } {
  const present = values.filter((v): v is number => v !== null);
  const max = Math.max(0, ...present);
  const min = Math.min(0, ...present);
  const step = niceStep(Math.max(max, -min), count);
  const high = Math.ceil(max / step) * step || step;
  const low = Math.floor(min / step) * step;
  const ticks: number[] = [];
  for (let v = low; v <= high + step / 2; v += step) ticks.push(Math.round(v / step) * step);
  return { low, high, ticks };
}

function useSize(): [RefObject<HTMLDivElement | null>, { width: number; height: number }] {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      setSize({ width: Math.round(entry.contentRect.width), height: Math.round(entry.contentRect.height) });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [box, size];
}

export function MonthChart({ caption, months, partial, bars, barTick, line, lineTick, details }: Props) {
  const [box, { width, height }] = useSize();
  const [active, setActive] = useState<number | null>(null);
  const [tipWidth, setTipWidth] = useState(0);
  const tip = useRef<HTMLDivElement>(null);
  const touch = useRef(false);            // the last pointer was a finger: a tap toggles, there is no hover

  // a tap anywhere outside the chart hides the table
  useEffect(() => {
    if (active === null) return;
    const outside = (e: globalThis.PointerEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setActive(null);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [active, box]);

  useLayoutEffect(() => {
    if (active !== null && tip.current) setTipWidth(tip.current.offsetWidth);
  }, [active]);

  const n = months.length;
  const barValues = bars.map((s) => months.map((_, i) => finite(s.values[i])));
  const lineValues = line ? months.map((_, i) => finite(line.values[i])) : [];
  const left = axis(barValues.flat(), TICKS);
  const right = line ? axis(lineValues, TICKS) : null;

  const plotLeft = AXIS_LEFT;
  const plotRight = Math.max(plotLeft + n, width - (line ? AXIS_RIGHT : 8));
  const plotTop = PAD_TOP;
  const plotBottom = Math.max(plotTop + 1, height - PAD_BOTTOM);
  const column = (plotRight - plotLeft) / Math.max(n, 1);
  const barWidth = Math.max(2, Math.min(BAR_MAX, (column * 0.7 - BAR_GAP * (bars.length - 1)) / Math.max(bars.length, 1)));
  const yLeft = (v: number) => plotBottom - ((v - left.low) / (left.high - left.low)) * (plotBottom - plotTop);
  const yRight = (v: number) => (right ? plotBottom - ((v - right.low) / (right.high - right.low)) * (plotBottom - plotTop) : 0);
  const center = (i: number) => plotLeft + column * i + column / 2;
  const shortNames = column >= SHORT_NAMES_FROM;

  const segments: string[] = [];          // the line, broken where a month has no value
  let current = "";
  lineValues.forEach((v, i) => {
    if (v === null) {
      if (current) segments.push(current);
      current = "";
    } else {
      current += `${current ? "L" : "M"}${center(i).toFixed(1)} ${yRight(v).toFixed(1)}`;
    }
  });
  if (current) segments.push(current);

  const title = (i: number) => (partial?.[i] ? `${monthName(months[i] ?? "")} (${T.partialMonth})` : monthName(months[i] ?? ""));
  const words = (i: number) => [title(i), ...details(i).map((d) => `${d.label}: ${d.value}`)].join(", ");

  const point = (i: number) => (e: PointerEvent) => {
    touch.current = e.pointerType === "touch";
    if (!touch.current) setActive(i);
  };
  const tap = (i: number) => () => setActive((a) => (touch.current && a === i ? null : i));
  const leave = (e: PointerEvent) => { if (e.pointerType !== "touch") setActive(null); };
  // keyboard focus shows the month (a tap or a click focuses the button too, but :focus-visible
  // only matches the keyboard's); the arrow keys move to the month before or after
  const focus = (i: number) => (e: { currentTarget: HTMLElement }) => {
    if (e.currentTarget.matches(":focus-visible")) setActive(i);
  };
  const arrows = (e: KeyboardEvent<HTMLButtonElement>) => {
    const next = e.key === "ArrowRight" ? e.currentTarget.nextElementSibling
      : e.key === "ArrowLeft" ? e.currentTarget.previousElementSibling : null;
    if (next instanceof HTMLElement) {
      e.preventDefault();
      next.focus();
    }
  };

  const tipLeft = active === null ? 0
    : active < n / 2 ? Math.min(plotLeft + column * (active + 1) + TIP_GAP, width - tipWidth)
    : Math.max(0, plotLeft + column * active - TIP_GAP - tipWidth);

  return (
    <figure className="chart">
      <figcaption className="visually-hidden">{caption}</figcaption>
      <ul className="chart-legend">
        {bars.map((s) => (
          <li key={s.label}><span className={`chart-key chart-key-${s.variant}`} aria-hidden="true" />{s.label}</li>
        ))}
        {line && <li><span className="chart-key chart-key-line" aria-hidden="true" />{line.label}</li>}
      </ul>
      <div className="chart-box" ref={box}>
        {width > 0 && height > 0 && (
          <svg className="chart-svg" width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
            {active !== null && (
              <rect className="chart-band" x={plotLeft + column * active} y={0} width={column} height={height} rx={3} />
            )}
            {left.ticks.map((t) => (
              <g key={`l${t}`}>
                <line className={t === 0 ? "chart-baseline" : "chart-grid"} x1={plotLeft} x2={plotRight} y1={yLeft(t)} y2={yLeft(t)} />
                <text className="chart-tick" x={plotLeft - 8} y={yLeft(t) + 4} textAnchor="end">{barTick(t)}</text>
              </g>
            ))}
            {right && lineTick && right.ticks.map((t) => (
              <text key={`r${t}`} className="chart-tick chart-tick-line" x={plotRight + 8} y={yRight(t) + 4}>{lineTick(t)}</text>
            ))}
            {months.map((month, i) => {
              const first = center(i) - (barWidth * bars.length + BAR_GAP * (bars.length - 1)) / 2;
              // the year under January, and under the first month where the names are words (letters
              // leave no room for two years side by side)
              const showYear = month.slice(5, 7) === "01" || (i === 0 && shortNames);
              return (
                <g key={month} className={partial?.[i] ? "chart-partial" : undefined}>
                  {bars.map((s, b) => {
                    const v = barValues[b]?.[i] ?? null;
                    if (v === null || v === 0) return null;
                    const top = yLeft(Math.max(v, 0));
                    const h = Math.max(1, Math.abs(yLeft(v) - yLeft(0)));
                    return (
                      <rect key={s.label} className={`chart-bar chart-bar-${v < 0 ? "negative" : s.variant}`}
                            x={first + b * (barWidth + BAR_GAP)} y={top} width={barWidth} height={h} rx={2} />
                    );
                  })}
                  <text className="chart-month" x={center(i)} y={plotBottom + 16} textAnchor="middle">
                    {shortNames ? monthShort(month) : monthLetter(month)}
                  </text>
                  {showYear && (
                    <text className="chart-year" x={center(i)} y={plotBottom + 31} textAnchor="middle">{yearOf(month)}</text>
                  )}
                </g>
              );
            })}
            {segments.map((d) => <path key={d} className="chart-line" d={d} />)}
            {lineValues.map((v, i) => (v === null ? null : (
              <circle key={months[i]} className="chart-dot" cx={center(i)} cy={yRight(v)} r={4} />
            )))}
          </svg>
        )}
        <div className="chart-columns" style={{ left: plotLeft, width: plotRight - plotLeft }} onPointerLeave={leave}>
          {months.map((month, i) => (
            <button key={month} type="button" className="chart-column" aria-label={words(i)}
                    aria-pressed={active === i}
                    onPointerEnter={point(i)} onPointerDown={point(i)} onClick={tap(i)}
                    onFocus={focus(i)} onBlur={() => setActive(null)} onKeyDown={arrows} />
          ))}
        </div>
        {active !== null && (
          <div className="chart-tip" ref={tip} style={{ left: tipLeft }} aria-hidden="true">
            <p className="chart-tip-title">{title(active)}</p>
            <table>
              <tbody>
                {details(active).map((d) => (
                  <tr key={d.label}>
                    <td className="chart-tip-key">{d.mark && <span className={`chart-key chart-key-${d.mark}`} />}</td>
                    <th scope="row">{d.label}</th>
                    <td className={d.tone ? `chart-tip-value chart-tip-${d.tone}` : "chart-tip-value"}>{d.value}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </figure>
  );
}
