import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
export default function UsageChart({
  chart,
}: {
  chart: { date: string; tokens: number }[];
}) {
  return (
    <ResponsiveContainer width="100%" height={260}>
      <AreaChart data={chart}>
        <CartesianGrid stroke="#283234" vertical={false} />
        <XAxis dataKey="date" hide />
        <YAxis stroke="#93a5a6" />
        <Tooltip
          contentStyle={{ background: "#13191b", borderColor: "#354041" }}
        />
        <Area
          type="linear"
          dataKey="tokens"
          stroke="#66efb9"
          fill="#153f34"
          dot
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}
