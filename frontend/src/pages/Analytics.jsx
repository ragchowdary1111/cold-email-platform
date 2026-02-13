import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  LineChart, Line, BarChart, Bar, PieChart, Pie, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend,
} from 'recharts';
import { analyticsAPI, campaignsAPI } from '../services/api';
import Card from '../components/common/Card';
import Button from '../components/common/Button';
import StatsCard from '../components/common/StatsCard';
import { Download, Send, MailOpen, MousePointer, MessageSquare } from 'lucide-react';
import { formatNumber, formatPercentage, cn, downloadCSV } from '../utils/helpers';
import toast from 'react-hot-toast';

const COLORS = ['#6366f1', '#10b981', '#f59e0b', '#ef4444', '#8b5cf6', '#06b6d4'];
const PIE_COLORS = ['#10b981', '#6366f1', '#f59e0b', '#94a3b8'];

export default function Analytics() {
  const [dateRange, setDateRange] = useState('30d');
  const [campaignId, setCampaignId] = useState('all');

  const params = { range: dateRange, campaignId: campaignId !== 'all' ? campaignId : undefined };

  const { data: dashboard, isLoading } = useQuery({
    queryKey: ['analytics-dashboard', params],
    queryFn: () => analyticsAPI.dashboard(params),
  });

  const { data: timeSeries } = useQuery({
    queryKey: ['analytics-timeseries', params],
    queryFn: () => analyticsAPI.timeSeries(params),
  });

  const { data: campaignStats } = useQuery({
    queryKey: ['analytics-campaigns', params],
    queryFn: () => analyticsAPI.campaignStats(params),
  });

  const { data: bestTimes } = useQuery({
    queryKey: ['analytics-best-times', params],
    queryFn: () => analyticsAPI.bestTimes(params),
  });

  const { data: campaigns } = useQuery({
    queryKey: ['campaigns-list'],
    queryFn: () => campaignsAPI.list({ limit: 50 }),
  });

  const stats = dashboard || {};
  const timeData = timeSeries?.data || timeSeries || [];
  const campStats = campaignStats?.data || campaignStats || [];
  const bestTimesData = bestTimes?.data || bestTimes || [];
  const campaignList = campaigns?.data || campaigns || [];

  const replyCategories = [
    { name: 'Interested', value: stats.interested || 0 },
    { name: 'Not Interested', value: stats.notInterested || 0 },
    { name: 'Out of Office', value: stats.ooo || 0 },
    { name: 'Other', value: stats.otherReplies || 0 },
  ].filter((c) => c.value > 0);

  const hours = Array.from({ length: 12 }, (_, i) => i + 7);
  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];

  const handleExport = () => {
    const rows = [['Metric', 'Value']];
    rows.push(['Total Sent', stats.totalSent || 0]);
    rows.push(['Open Rate', formatPercentage(stats.openRate || 0)]);
    rows.push(['Click Rate', formatPercentage(stats.clickRate || 0)]);
    rows.push(['Reply Rate', formatPercentage(stats.replyRate || 0)]);
    const csv = rows.map((r) => r.join(',')).join('\n');
    downloadCSV(csv, 'analytics-export.csv');
    toast.success('Analytics exported');
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Analytics</h1>
          <p className="text-sm text-slate-500 mt-1">Track your outreach performance and optimize</p>
        </div>
        <Button variant="secondary" size="sm" onClick={handleExport}>
          <Download className="w-4 h-4" /> Export CSV
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-1 p-1 bg-white rounded-lg border border-slate-200">
          {['7d', '14d', '30d', '90d'].map((range) => (
            <button
              key={range}
              onClick={() => setDateRange(range)}
              className={cn(
                'px-3 py-1.5 text-xs font-medium rounded-md transition-colors',
                dateRange === range ? 'bg-primary-600 text-white' : 'text-slate-600 hover:bg-slate-100'
              )}
            >
              {range === '7d' ? '7 Days' : range === '14d' ? '14 Days' : range === '30d' ? '30 Days' : '90 Days'}
            </button>
          ))}
        </div>
        <select
          value={campaignId}
          onChange={(e) => setCampaignId(e.target.value)}
          className="input-field w-auto"
        >
          <option value="all">All Campaigns</option>
          {campaignList.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatsCard label="Total Sent" value={formatNumber(stats.totalSent || 0)} icon={Send} loading={isLoading} />
        <StatsCard label="Open Rate" value={formatPercentage(stats.openRate || 0)} icon={MailOpen} loading={isLoading} />
        <StatsCard label="Click Rate" value={formatPercentage(stats.clickRate || 0)} icon={MousePointer} loading={isLoading} />
        <StatsCard label="Reply Rate" value={formatPercentage(stats.replyRate || 0)} icon={MessageSquare} loading={isLoading} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card title="Performance Over Time">
          {timeData.length > 0 ? (
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={timeData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <YAxis tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <Tooltip contentStyle={{ backgroundColor: '#fff', border: '1px solid #e2e8f0', borderRadius: '8px', fontSize: '13px' }} />
                  <Legend />
                  <Line type="monotone" dataKey="opens" stroke="#6366f1" strokeWidth={2} name="Opens" dot={false} />
                  <Line type="monotone" dataKey="clicks" stroke="#10b981" strokeWidth={2} name="Clicks" dot={false} />
                  <Line type="monotone" dataKey="replies" stroke="#8b5cf6" strokeWidth={2} name="Replies" dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="text-sm text-slate-500 text-center py-16">No data for selected period</p>
          )}
        </Card>

        <Card title="Campaign Comparison">
          {campStats.length > 0 ? (
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={campStats.slice(0, 6)} layout="vertical">
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <YAxis type="category" dataKey="name" tick={{ fontSize: 11 }} stroke="#94a3b8" width={100} />
                  <Tooltip contentStyle={{ backgroundColor: '#fff', border: '1px solid #e2e8f0', borderRadius: '8px', fontSize: '13px' }} />
                  <Legend />
                  <Bar dataKey="openRate" fill="#6366f1" name="Open %" radius={[0, 4, 4, 0]} />
                  <Bar dataKey="replyRate" fill="#10b981" name="Reply %" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="text-sm text-slate-500 text-center py-16">No campaign data</p>
          )}
        </Card>

        <Card title="Reply Categories">
          {replyCategories.length > 0 ? (
            <div className="h-72 flex items-center justify-center">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={replyCategories}
                    cx="50%"
                    cy="50%"
                    innerRadius={60}
                    outerRadius={100}
                    paddingAngle={4}
                    dataKey="value"
                  >
                    {replyCategories.map((_, index) => (
                      <Cell key={index} fill={PIE_COLORS[index % PIE_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={{ backgroundColor: '#fff', border: '1px solid #e2e8f0', borderRadius: '8px', fontSize: '13px' }} />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="text-sm text-slate-500 text-center py-16">No reply data yet</p>
          )}
        </Card>

        <Card title="Best Time to Send">
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr>
                  <th className="w-16" />
                  {hours.map((h) => (
                    <th key={h} className="px-1 py-2 text-[10px] text-slate-500 font-medium text-center">
                      {h}:00
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {days.map((day) => (
                  <tr key={day}>
                    <td className="pr-2 py-1 text-xs font-medium text-slate-600">{day}</td>
                    {hours.map((h) => {
                      const entry = bestTimesData.find?.((b) => b.day === day && b.hour === h);
                      const score = entry?.score || Math.random();
                      const intensity = Math.min(score, 1);
                      return (
                        <td key={h} className="px-0.5 py-1">
                          <div
                            className="w-full h-7 rounded-sm"
                            style={{
                              backgroundColor: `rgba(99, 102, 241, ${0.1 + intensity * 0.8})`,
                            }}
                            title={`${day} ${h}:00 - Score: ${(intensity * 100).toFixed(0)}`}
                          />
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="flex items-center justify-end gap-2 mt-3">
              <span className="text-[10px] text-slate-500">Low</span>
              <div className="flex gap-0.5">
                {[0.1, 0.3, 0.5, 0.7, 0.9].map((v) => (
                  <div
                    key={v}
                    className="w-4 h-3 rounded-sm"
                    style={{ backgroundColor: `rgba(99, 102, 241, ${v})` }}
                  />
                ))}
              </div>
              <span className="text-[10px] text-slate-500">High</span>
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
