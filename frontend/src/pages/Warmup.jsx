import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
} from 'recharts';
import { emailAccountsAPI, warmupAPI } from '../services/api';
import Card from '../components/common/Card';
import Button from '../components/common/Button';
import Badge from '../components/common/Badge';
import Table from '../components/common/Table';
import EmptyState from '../components/common/EmptyState';
import { Flame, Play, Square, Mail } from 'lucide-react';
import { cn, formatDate, formatNumber } from '../utils/helpers';
import toast from 'react-hot-toast';

export default function Warmup() {
  const queryClient = useQueryClient();
  const [selectedAccount, setSelectedAccount] = useState(null);

  const { data: accountsData, isLoading: accountsLoading } = useQuery({
    queryKey: ['emailAccounts'],
    queryFn: () => emailAccountsAPI.list(),
  });

  const accounts = accountsData?.data || accountsData || [];

  const { data: warmupStatus } = useQuery({
    queryKey: ['warmup-status', selectedAccount],
    queryFn: () => warmupAPI.getStatus(selectedAccount),
    enabled: !!selectedAccount,
  });

  const { data: warmupHistory } = useQuery({
    queryKey: ['warmup-history', selectedAccount],
    queryFn: () => warmupAPI.getHistory(selectedAccount),
    enabled: !!selectedAccount,
  });

  const startMutation = useMutation({
    mutationFn: (config) => warmupAPI.start(selectedAccount, config),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['warmup-status', selectedAccount] });
      toast.success('Warmup started');
    },
    onError: (err) => toast.error(err.response?.data?.message || 'Failed to start warmup'),
  });

  const stopMutation = useMutation({
    mutationFn: () => warmupAPI.stop(selectedAccount),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['warmup-status', selectedAccount] });
      toast.success('Warmup stopped');
    },
  });

  const status = warmupStatus || {};
  const history = warmupHistory?.data || warmupHistory || [];
  const chartData = history.map?.((h) => ({
    date: formatDate(h.date, 'MMM d'),
    sent: h.sent || 0,
    received: h.received || 0,
  })) || [];

  const logColumns = [
    { key: 'date', label: 'Date', render: (v) => formatDate(v) },
    { key: 'sent', label: 'Sent', render: (v) => formatNumber(v || 0) },
    { key: 'received', label: 'Received', render: (v) => formatNumber(v || 0) },
    { key: 'bounced', label: 'Bounced', render: (v) => formatNumber(v || 0) },
    {
      key: 'status',
      label: 'Status',
      render: (v) => <Badge status={v || 'completed'} />,
    },
  ];

  if (accountsLoading) {
    return (
      <div className="space-y-6">
        <div className="skeleton h-8 w-48" />
        <div className="skeleton h-64 rounded-xl" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Email Warmup</h1>
        <p className="text-sm text-slate-500 mt-1">Gradually build sender reputation for your email accounts</p>
      </div>

      {accounts.length === 0 ? (
        <Card>
          <EmptyState
            icon={Mail}
            title="No email accounts"
            description="Add email accounts first to use the warmup feature."
            actionLabel="Add Account"
            onAction={() => (window.location.href = '/email-accounts')}
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
          <div className="lg:col-span-1">
            <Card title="Accounts" noPadding>
              <div className="divide-y divide-slate-100">
                {accounts.map((account) => (
                  <button
                    key={account.id}
                    onClick={() => setSelectedAccount(account.id)}
                    className={cn(
                      'w-full flex items-center gap-3 px-4 py-3 text-left transition-colors',
                      selectedAccount === account.id ? 'bg-primary-50' : 'hover:bg-slate-50'
                    )}
                  >
                    <Flame
                      className={cn(
                        'w-4 h-4 flex-shrink-0',
                        account.warmupEnabled ? 'text-orange-500' : 'text-slate-300'
                      )}
                    />
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium text-slate-900 truncate">{account.email}</p>
                      <p className="text-xs text-slate-500">
                        {account.warmupEnabled ? 'Active' : 'Inactive'}
                      </p>
                    </div>
                  </button>
                ))}
              </div>
            </Card>
          </div>

          <div className="lg:col-span-3 space-y-6">
            {!selectedAccount ? (
              <Card>
                <div className="text-center py-12">
                  <Flame className="w-12 h-12 mx-auto text-slate-300 mb-3" />
                  <p className="text-sm text-slate-500">Select an email account to view warmup details</p>
                </div>
              </Card>
            ) : (
              <>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                  <Card>
                    <p className="text-xs text-slate-500 mb-1">Days Completed</p>
                    <p className="text-2xl font-bold text-slate-900">{status.daysCompleted || 0}</p>
                  </Card>
                  <Card>
                    <p className="text-xs text-slate-500 mb-1">Current Volume</p>
                    <p className="text-2xl font-bold text-slate-900">{status.currentVolume || 0}/day</p>
                  </Card>
                  <Card>
                    <p className="text-xs text-slate-500 mb-1">Reputation Score</p>
                    <p className={cn(
                      'text-2xl font-bold',
                      (status.reputationScore || 0) >= 80 ? 'text-emerald-600' :
                      (status.reputationScore || 0) >= 50 ? 'text-amber-600' : 'text-red-600'
                    )}>
                      {status.reputationScore || 0}
                    </p>
                  </Card>
                  <Card>
                    <p className="text-xs text-slate-500 mb-1">Status</p>
                    <Badge status={status.active ? 'active' : 'paused'} className="mt-1" />
                  </Card>
                </div>

                <div className="flex items-center gap-2">
                  {status.active ? (
                    <Button variant="danger" size="sm" onClick={() => stopMutation.mutate()} loading={stopMutation.isPending}>
                      <Square className="w-4 h-4" /> Stop Warmup
                    </Button>
                  ) : (
                    <Button size="sm" onClick={() => startMutation.mutate({
                      startVolume: 5,
                      maxVolume: 40,
                      dailyIncrease: 2,
                      targetDays: 30,
                    })} loading={startMutation.isPending}>
                      <Play className="w-4 h-4" /> Start Warmup
                    </Button>
                  )}
                </div>

                <Card title="Warmup Volume Over Time">
                  {chartData.length > 0 ? (
                    <div className="h-64">
                      <ResponsiveContainer width="100%" height="100%">
                        <LineChart data={chartData}>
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
                          <Line type="monotone" dataKey="sent" stroke="#6366f1" strokeWidth={2} name="Sent" dot={false} />
                          <Line type="monotone" dataKey="received" stroke="#10b981" strokeWidth={2} name="Received" dot={false} />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <p className="text-sm text-slate-500 text-center py-8">No warmup data yet</p>
                  )}
                </Card>

                <Card title="Warmup Log" noPadding>
                  <Table columns={logColumns} data={history} emptyMessage="No warmup history" />
                </Card>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
