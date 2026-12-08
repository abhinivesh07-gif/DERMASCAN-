import React from 'react';
import { useTranslation } from 'react-i18next';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  BarChart,
  Bar,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from './ui/primitives';
import { getLocalizedCategory } from '../i18n';

interface TrendPoint {
  date: string;
  analyses: number;
  avg_confidence: number;
}

interface CategoryItem {
  code: string;
  name: string;
  short_name: string;
  count: number;
}

interface QualityBreakdown {
  good: number;
  warning: number;
  unsuitable: number;
}

interface DashboardChartsProps {
  trends: TrendPoint[];
  categories: CategoryItem[];
  quality: QualityBreakdown;
}

const QUALITY_COLORS = ['#10b981', '#f59e0b', '#ef4444'];

export default function DashboardCharts({ trends, categories, quality }: DashboardChartsProps) {
  const { t, i18n } = useTranslation();
  const qualityData = [
    { name: t('quality.good'), value: quality?.good || 0 },
    { name: t('quality.warning'), value: quality?.warning || 0 },
    { name: t('quality.unsuitable'), value: quality?.unsuitable || 0 },
  ].filter((d) => d.value > 0);

  const shortTick = (code: string) => {
    const up = code.toUpperCase();
    if (up === 'INCONCLUSIVE') return 'INCONC';
    if (up === 'NORMAL_SKIN') return 'NORMAL';
    return up.length > 7 ? `${up.slice(0, 6)}…` : up;
  };

  const categoryChartData = (categories || []).map((c) => {
    const loc =
      i18n.language && i18n.language !== 'en' && c.short_name
        ? { name: c.short_name }
        : getLocalizedCategory(c.code, { name: c.short_name });
    return {
      code: shortTick(c.code),
      fullCode: c.code.toUpperCase(),
      name: loc.name,
      count: c.count,
    };
  });

  return (
    <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-12">
      {/* Analysis Trends Over Time */}
      <Card className="min-w-0 overflow-hidden md:col-span-2 lg:col-span-5">
        <CardHeader>
          <CardTitle>{t('dashboard.charts.trendsTitle')}</CardTitle>
          <CardDescription>{t('dashboard.charts.trendsDesc')}</CardDescription>
        </CardHeader>
        <CardContent className="px-3 sm:px-6">
          {trends && trends.length > 0 ? (
            <div className="h-60 w-full min-h-[240px]" dir="ltr">
              <ResponsiveContainer width="100%" height={240}>
                <AreaChart data={trends} margin={{ top: 8, right: 24, left: -14, bottom: 4 }}>
                  <defs>
                    <linearGradient id="dermaAreaGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#0e96e3" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#0e96e3" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis
                    dataKey="date"
                    interval="preserveStartEnd"
                    padding={{ left: 6, right: 12 }}
                    tickFormatter={(v) =>
                      typeof v === 'string' && v.length === 10 ? v.slice(5) : v
                    }
                    tick={{ fontSize: 10.5, fill: '#475569' }}
                  />
                  <YAxis allowDecimals={false} width={36} tick={{ fontSize: 10.5, fill: '#475569' }} />
                  <Tooltip
                    contentStyle={{
                      borderRadius: '12px',
                      border: '1px solid #cbd5e1',
                      fontSize: '12px',
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="analyses"
                    name={t('dashboard.charts.scansCompleted')}
                    stroke="#0b2545"
                    strokeWidth={2.5}
                    fill="url(#dermaAreaGrad)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="flex h-60 items-center justify-center rounded-xl bg-slate-50 text-xs text-slate-500">
              {t('dashboard.charts.trendsEmpty')}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Predicted Category Distribution BarChart */}
      <Card className="min-w-0 overflow-hidden lg:col-span-4">
        <CardHeader>
          <CardTitle>{t('dashboard.charts.categoryTitle')}</CardTitle>
          <CardDescription>{t('dashboard.charts.categoryDesc')}</CardDescription>
        </CardHeader>
        <CardContent className="px-3 sm:px-6">
          <div className="h-60 w-full min-h-[240px]" dir="ltr">
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={categoryChartData} margin={{ top: 8, right: 20, left: -16, bottom: 18 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis
                  dataKey="code"
                  interval={0}
                  angle={-30}
                  textAnchor="end"
                  height={48}
                  padding={{ left: 6, right: 12 }}
                  tick={{ fontSize: 9.5, fill: '#334155', fontWeight: 600 }}
                />
                <YAxis allowDecimals={false} width={34} tick={{ fontSize: 10.5, fill: '#475569' }} />
                <Tooltip
                  formatter={(value: any, _name: any, props: any) => [value, props.payload.name]}
                  contentStyle={{
                    borderRadius: '12px',
                    border: '1px solid #cbd5e1',
                    fontSize: '12px',
                  }}
                />
                <Bar dataKey="count" name={t('dashboard.totalAnalyses')} fill="#0278c1" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </CardContent>
      </Card>

      {/* Image Quality Donut Chart */}
      <Card className="lg:col-span-3">
        <CardHeader>
          <CardTitle>{t('dashboard.charts.qualityTitle')}</CardTitle>
          <CardDescription>{t('dashboard.charts.qualityDesc')}</CardDescription>
        </CardHeader>
        <CardContent>
          {qualityData.length > 0 ? (
            <div className="h-60 w-full min-h-[240px]" dir="ltr">
              <ResponsiveContainer width="100%" height={240}>
                <PieChart>
                  <Pie
                    data={qualityData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="44%"
                    innerRadius={36}
                    outerRadius={58}
                    paddingAngle={3}
                  >
                    {qualityData.map((entry, index) => {
                      const colorIdx =
                        entry.name === t('quality.good')
                          ? 0
                          : entry.name === t('quality.warning')
                            ? 1
                            : 2;
                      return <Cell key={index} fill={QUALITY_COLORS[colorIdx]} />;
                    })}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      borderRadius: '10px',
                      border: '1px solid #cbd5e1',
                      fontSize: '11px',
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: '11px' }} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="flex h-60 items-center justify-center rounded-xl bg-slate-50 text-center text-xs text-slate-500 px-2">
              {t('dashboard.charts.qualityEmpty')}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
