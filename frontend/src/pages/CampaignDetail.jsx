import { useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend,
} from 'recharts';
import { campaignsAPI } from '../services/api';
import StatsCard from '../components/common/StatsCard';
import Card from '../components/common/Card';
import Badge from '../components/common/Badge';
import Button from '../components/common/Button';
import Table from '../components/common/Table';
import Tabs from '../components/common/Tabs';
import { ArrowLeft, Play, Pause, Pencil, Send, MailOpen, MousePointer, MessageSquare, AlertTriangle } from 'lucide-react';
import { formatNumber, formatPercentage, formatDate } from '../utils/helpers';
import toast from 'react-hot-toast';

export default function CampaignDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState('sequence');
  const [contactPage, setContactPage] = useState(1);

  const { data: campaign, isLoading } = useQuery({
    queryKey: ['campaign', id],
    queryFn: () => campaignsAPI.get(id),
  });

  const { data: analytics } = useQuery({
    queryKey: ['campaign-analytics', id],
    queryFn: () => campaignsAPI.getAnalytics(id),
  });

  const { data: campaignContacts } = useQuery({
    queryKey: ['campaign-contacts', id, contactPage],
    queryFn: () => campaignsAPI.getContacts(id, { page: contactPage, limit: 20 }),
    enabled: activeTab === 'contacts',
  });

  const startMutation = useMutation({
    mutationFn: () => campaignsAPI.start(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['campaign', id] });
      toast.success('Campaign started');
    },
  });

  const pauseMutation = useMutation({
    mutationFn: () => campaignsAPI.pause(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['campaign', id] });
      toast.success('Campaign paused');
    },
  });

  const data_ = campaign || {};
  const stats = analytics || {};
  const timeSeriesData = stats.timeSeries || [];
  const contacts = campaignContacts?.data || campaignContacts || [];
  const contactPagination = campaignContacts?.pagination || { page: contactPage, total: contacts.length, perPage: 20, totalPages: 1 };

  const tabs = [
    { id: 'sequence', label: 'Sequence' },
    { id: 'contacts', label: 'Contacts', count: data_.totalContacts },
    { id: 'analytics', label: 'Analytics' },
    { id: 'settings', label: 'Settings' },
  ];

  if (isLoading) {
    return (
      <div className="space-y-6">
        <div className="skeleton h-8 w-64" />
        <div className="grid grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => <div key={i} className="skeleton h-24 rounded-xl" />)}
        </div>
        <div className="skeleton h-96 rounded-xl" />
      </div>
    );
  }

  const contactColumns = [
    {
      key: 'name',
      label: 'Contact',
      render: (_, row) => (
        <div>
          <p className="font-medium text-slate-900">{row.firstName} {row.lastName}</p>
          <p className="text-xs text-slate-500">{row.email}</p>
        </div>
      ),
    },
    { key: 'currentStep', label: 'Step', render: (v) => `Step ${v || 1}` },
    { key: 'status', label: 'Status', render: (v) => <Badge status={v || 'pending'} /> },
    { key: 'lastAction', label: 'Last Action', render: (v) => v ? formatDate(v) : '--' },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <button onClick={() => navigate('/campaigns')} className="p-2 rounded-lg hover:bg-slate-100">
            <ArrowLeft className="w-5 h-5 text-slate-600" />
          </button>
          <div>
            <div className="flex items-center gap-3">
              <h1 className="text-2xl font-bold text-slate-900">{data_.name || 'Campaign'}</h1>
              <Badge status={data_.status || 'draft'} />
            </div>
            <p className="text-sm text-slate-500 mt-0.5">Created {formatDate(data_.createdAt)}</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="secondary" size="sm" onClick={() => navigate(`/campaigns/${id}/edit`)}>
            <Pencil className="w-4 h-4" /> Edit
          </Button>
          {data_.status === 'active' ? (
            <Button variant="secondary" size="sm" onClick={() => pauseMutation.mutate()} loading={pauseMutation.isPending}>
              <Pause className="w-4 h-4" /> Pause
            </Button>
          ) : (
            <Button size="sm" onClick={() => startMutation.mutate()} loading={startMutation.isPending}>
              <Play className="w-4 h-4" /> Start
            </Button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-6 gap-4">
        <StatsCard label="Sent" value={formatNumber(stats.sent || 0)} icon={Send} />
        <StatsCard label="Delivered" value={formatNumber(stats.delivered || 0)} icon={Send} />
        <StatsCard label="Opened" value={formatPercentage(stats.openRate || 0)} icon={MailOpen} />
        <StatsCard label="Clicked" value={formatPercentage(stats.clickRate || 0)} icon={MousePointer} />
        <StatsCard label="Replied" value={formatPercentage(stats.replyRate || 0)} icon={MessageSquare} />
        <StatsCard label="Bounced" value={formatNumber(stats.bounced || 0)} icon={AlertTriangle} />
      </div>

      <Card noPadding>
        <Tabs tabs={tabs} activeTab={activeTab} onChange={setActiveTab} />

        <div className="p-6">
          {activeTab === 'sequence' && (
            <div className="space-y-4">
              {(data_.steps || []).length === 0 ? (
                <p className="text-sm text-slate-500 text-center py-8">No sequence steps configured</p>
              ) : (
                (data_.steps || []).map((step, index) => (
                  <div key={step.id || index} className="p-4 rounded-lg border border-slate-200">
                    <div className="flex items-center gap-2 mb-2">
                      <span className="px-2 py-0.5 text-xs font-semibold rounded bg-primary-100 text-primary-700">
                        Step {index + 1}
                      </span>
                      {index > 0 && (
                        <span className="text-xs text-slate-500">
                          {step.delay} {step.delayUnit} after previous
                        </span>
                      )}
                    </div>
                    <p className="text-sm font-medium text-slate-900 mb-1">{step.subject}</p>
                    <p className="text-sm text-slate-600 whitespace-pre-wrap">{step.body}</p>
                  </div>
                ))
              )}
            </div>
          )}

          {activeTab === 'contacts' && (
            <Table
              columns={contactColumns}
              data={contacts}
              pagination={contactPagination}
              onPageChange={setContactPage}
              emptyMessage="No contacts in this campaign"
            />
          )}

          {activeTab === 'analytics' && (
            <div className="space-y-6">
              {timeSeriesData.length > 0 ? (
                <div className="h-80">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={timeSeriesData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="date" tick={{ fontSize: 12 }} stroke="#94a3b8" />
                      <YAxis tick={{ fontSize: 12 }} stroke="#94a3b8" />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#fff',
                          border: '1px solid #e2e8f0',
                          borderRadius: '8px',
                          fontSize: '13px',
                        }}
                      />
                      <Legend />
                      <Line type="monotone" dataKey="opens" stroke="#6366f1" strokeWidth={2} dot={false} />
                      <Line type="monotone" dataKey="clicks" stroke="#10b981" strokeWidth={2} dot={false} />
                      <Line type="monotone" dataKey="replies" stroke="#8b5cf6" strokeWidth={2} dot={false} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <p className="text-sm text-slate-500 text-center py-12">No analytics data yet. Start the campaign to see performance.</p>
              )}
            </div>
          )}

          {activeTab === 'settings' && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <p className="text-xs text-slate-500">Sending Days</p>
                  <p className="text-sm font-medium text-slate-900 capitalize">
                    {data_.schedule?.days?.join(', ') || 'Not set'}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Sending Hours</p>
                  <p className="text-sm font-medium text-slate-900">
                    {data_.schedule?.startHour || 9}:00 - {data_.schedule?.endHour || 17}:00
                  </p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Timezone</p>
                  <p className="text-sm font-medium text-slate-900">{data_.schedule?.timezone || 'UTC'}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Email Accounts</p>
                  <p className="text-sm font-medium text-slate-900">{data_.emailAccountIds?.length || 0} accounts</p>
                </div>
              </div>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}
