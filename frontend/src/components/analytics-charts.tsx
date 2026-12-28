"use client";
import { ResponsiveContainer, BarChart, Bar, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend } from "recharts";

export const colors = { cyan: "#62d9f5", purple: "#a99aef", green: "#75c9a0", amber: "#dfb77a", muted: "#929cab" };
type Series = { key: string; label: string; color: string };
type Datum = Record<string, string | number | null>;
const tooltip = { background: "#191d24", border: "1px solid #343c48", borderRadius: 8, color: "#e8edf5" };
const tick = { fill: "#929cab", fontSize: 11 };
export function AnalyticsChart({ title, description, data, series, kind = "bar", unit = "", stacked = false, category = "Date", allowZero = false }: {
  title: string; description?: string; data: Datum[]; series: Series[]; kind?: "bar" | "line"; unit?: string; stacked?: boolean;
  category?: string; allowZero?: boolean;
}) {
  const hasValues = data.some(d => series.some(s => typeof d[s.key] === "number" && (allowZero || d[s.key] !== 0)));
  const axes = <><CartesianGrid stroke="#303641" strokeDasharray="3 4" vertical={false}/>
    <XAxis dataKey="day" tick={tick} tickFormatter={v => /^\d{4}-\d\d-\d\d$/.test(String(v)) ? String(v).slice(5) : String(v).slice(0, 16)}
      minTickGap={24} stroke="#515a67"/>
    <YAxis tick={tick} width={48} stroke="#515a67" unit={unit}/>
    <Tooltip contentStyle={tooltip} labelStyle={{ color: "#e8edf5" }} itemStyle={{ color: "#e8edf5" }}
      formatter={v => typeof v === "number" ? v.toLocaleString() + (unit ? " " + unit : "") : String(v)}/>
    {series.length > 1 && <Legend wrapperStyle={{ fontSize: 12, color: "#929cab" }}/>}</>;
  return <section className="ui-panel analytics-chart-panel">
    <h2 className="section-title">{title}</h2>{description && <p className="mt-1 text-sm text-muted">{description}</p>}
    {hasValues ? <div className="analytics-chart" role="img" aria-label={title + ". Data table follows."}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        {kind === "line" ? <LineChart data={data} margin={{ top: 12, right: 14, left: 0, bottom: 4 }}>
          {axes}{series.map(s => <Line key={s.key} type="linear" dataKey={s.key} name={s.label} stroke={s.color}
            strokeWidth={2} dot={data.length < 32} connectNulls={false} isAnimationActive={false}/>)}
        </LineChart> : <BarChart data={data} margin={{ top: 12, right: 14, left: 0, bottom: 4 }}>
          {axes}{series.map(s => <Bar key={s.key} dataKey={s.key} name={s.label} fill={s.color}
            stackId={stacked ? "total" : undefined} radius={[3,3,0,0]} maxBarSize={36} isAnimationActive={false}/>)}
        </BarChart>}
      </ResponsiveContainer>
    </div> : <p className="chart-empty">No recorded values for this chart in the selected range.</p>}
    {!!data.length && <details className="chart-data"><summary>View data table</summary><div className="chart-table-wrap">
      <table><thead><tr><th>{category}</th>{series.map(s => <th key={s.key}>{s.label}</th>)}</tr></thead>
        <tbody>{data.map((d,i) => <tr key={i}><th scope="row">{d.day}</th>{series.map(s =>
          <td key={s.key}>{d[s.key] == null ? "—" : String(d[s.key])}</td>)}</tr>)}</tbody></table></div></details>}
  </section>;
}
