import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { analyticsAPI, campaignsAPI, emailAccountsAPI } from '../services/api';
import StatsCard from '../components/common/StatsCard';
import Card from '../components/common/Card';
import Badge from '../components/common/Badge';
import Button from '../components/common/Button';
import { Users, Megaphone, MailOpen, MessageSquare, Plus, Upload, Mail, ArrowRight } from 'lucide-react';
import { formatNumber, formatPercentage, formatRelative } from '../utils/helpers';

export default function Dashboard() {
  const navigate = useNavigate();

  const { data: dashboard, isLoading } = useQuery({
    queryKey: ['dashboard'],
    queryFn: () => analyticsAPI.dashboard(),
  });

  const { data: campaigns } = useQuery({
    queryKey: ['campaigns', { limit: 5 }],
    queryFn: () => campaignsAPI.list({ limit: 5 }),
  });

  const { data: accounts } = useQuery({
    queryKey: ['emailAccounts'],
    queryFn: () => emailAccountsAPI.list(),
  });

  const stats = dashboard || {};
  const recentCampaigns = campaigns?.data || campaigns || [];
  const emailAccounts = accounts?.data || accounts || [];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Dashboard</h1>
          <p className="text-sm text-slate-500 mt-1">Overview of your outreach performance</p>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatsCard
          label="Total Contacts"
          value={formatNumber(stats.totalContacts || 0)}
          icon={Users}
          trend={stats.contactsTrend > 0 ? 'up' : 'down'}
          trendValue={stats.contactsTrend}
          loading={isLoading}
        />
        <StatsCard
          label="Active Campaigns"
          value={formatNumber(stats.activeCampaigns || 0)}
          icon={Megaphone}
          trend={stats.campaignsTrend > 0 ? 'up' : 'down'}
          trendValue={stats.campaignsTrend}
          loading={isLoading}
        />
        <StatsCard
          label="Avg Open Rate"
          value={formatPercentage(stats.avgOpenRate || 0)}
          icon={MailOpen}
          trend={stats.openRateTrend > 0 ? 'up' : 'down'}
          trendValue={stats.openRateTrend}
          loading={isLoading}
        />
        <StatsCard
          label="Avg Reply Rate"
          value={formatPercentage(stats.avgReplyRate || 0)}
          icon={MessageSquare}
          trend={stats.replyRateTrend > 0 ? 'up' : 'down'}
          trendValue={stats.replyRateTrend}
          loading={isLoading}
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2">
          <Card
            title="Recent Campaigns"
            actions={
              <Button variant="ghost" size="sm" onClick={() => navigate('/campaigns')}>
                View all <ArrowRight className="w-4 h-4" />
              </Button>
            }
            noPadding
          >
            <div className="divide-y divide-slate-100">
              {recentCampaigns.length === 0 ? (
                <div className="py-12 text-center text-sm text-slate-500">
                  No campaigns yet. Create your first campaign to get started.
                </div>
              ) : (
                recentCampaigns.map((campaign) => (
                  <div
                    key={campaign.id}
                    className="flex items-center justify-between px-6 py-4 hover:bg-slate-50 cursor-pointer transition-colors"
                    onClick={() => navigate(`/campaigns/${campaign.id}`)}
                  >
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium text-slate-900 truncate">{campaign.name}</p>
                      <div className="flex items-center gap-3 mt-1">
                        <Badge status={campaign.status} />
                        <span className="text-xs text-slate-500">
                          {campaign.sent || 0} sent
                        </span>
                      </div>
                    </div>
                    <div className="flex items-center gap-6 text-right ml-4">
                      <div>
                        <p className="text-sm font-semibold text-slate-900">
                          {formatPercentage(campaign.openRate || 0)}
                        </p>
                        <p className="text-xs text-slate-500">Open</p>
                      </div>
                      <div>
                        <p className="text-sm font-semibold text-slate-900">
                          {formatPercentage(campaign.replyRate || 0)}
                        </p>
                        <p className="text-xs text-slate-500">Reply</p>
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Quick Actions">
            <div className="space-y-2">
              <button
                onClick={() => navigate('/campaigns/new')}
                className="flex items-center gap-3 w-full p-3 rounded-lg text-left hover:bg-slate-50 transition-colors"
              >
                <div className="flex items-center justify-center w-9 h-9 rounded-lg bg-primary-50">
                  <Plus className="w-5 h-5 text-primary-600" />
                </div>
                <div>
                  <p className="text-sm font-medium text-slate-900">New Campaign</p>
                  <p className="text-xs text-slate-500">Create an email sequence</p>
                </div>
              </button>
              <button
                onClick={() => navigate('/contacts')}
                className="flex items-center gap-3 w-full p-3 rounded-lg text-left hover:bg-slate-50 transition-colors"
              >
                <div className="flex items-center justify-center w-9 h-9 rounded-lg bg-emerald-50">
                  <Upload className="w-5 h-5 text-emerald-600" />
                </div>
                <div>
                  <p className="text-sm font-medium text-slate-900">Import Contacts</p>
                  <p className="text-xs text-slate-500">Upload a CSV file</p>
                </div>
              </button>
              <button
                onClick={() => navigate('/email-accounts')}
                className="flex items-center gap-3 w-full p-3 rounded-lg text-left hover:bg-slate-50 transition-colors"
              >
                <div className="flex items-center justify-center w-9 h-9 rounded-lg bg-blue-50">
                  <Mail className="w-5 h-5 text-blue-600" />
                </div>
                <div>
                  <p className="text-sm font-medium text-slate-900">Add Email Account</p>
                  <p className="text-xs text-slate-500">Connect SMTP or Mailgun</p>
                </div>
              </button>
            </div>
          </Card>

          <Card title="Account Health">
            <div className="space-y-3">
              {emailAccounts.length === 0 ? (
                <p className="text-sm text-slate-500 text-center py-4">No email accounts connected</p>
              ) : (
                emailAccounts.slice(0, 4).map((account) => (
                  <div key={account.id} className="flex items-center gap-3">
                    <div
                      className={`w-2.5 h-2.5 rounded-full flex-shrink-0 ${
                        account.health === 'good'
                          ? 'bg-emerald-500'
                          : account.health === 'warning'
                          ? 'bg-amber-500'
                          : 'bg-red-500'
                      }`}
                    />
                    <div className="flex-1 min-w-0">
                      <p className="text-sm text-slate-700 truncate">{account.email}</p>
                    </div>
                    <span className="text-xs text-slate-500">
                      {account.sentToday || 0}/{account.dailyLimit || 50}
                    </span>
                  </div>
                ))
              )}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
