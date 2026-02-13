import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { emailAccountsAPI } from '../services/api';
import Button from '../components/common/Button';
import Card from '../components/common/Card';
import Modal from '../components/common/Modal';
import EmptyState from '../components/common/EmptyState';
import DropdownMenu from '../components/common/DropdownMenu';
import { Plus, Mail, MoreHorizontal, Trash2, TestTube, RefreshCw, Flame } from 'lucide-react';
import { cn } from '../utils/helpers';
import toast from 'react-hot-toast';

const smtpSchema = z.object({
  provider: z.string(),
  email: z.string().email('Valid email required'),
  displayName: z.string().min(1, 'Display name required'),
  smtpHost: z.string().optional(),
  smtpPort: z.coerce.number().optional(),
  smtpUser: z.string().optional(),
  smtpPass: z.string().optional(),
  apiKey: z.string().optional(),
  domain: z.string().optional(),
  dailyLimit: z.coerce.number().min(1).max(500).default(50),
});

const providers = [
  { id: 'gmail', label: 'Gmail SMTP', icon: '📧' },
  { id: 'outlook', label: 'Outlook / Office 365', icon: '📬' },
  { id: 'zoho', label: 'Zoho Mail', icon: '📨' },
  { id: 'smtp', label: 'Custom SMTP', icon: '⚙️' },
  { id: 'mailgun', label: 'Mailgun API', icon: '🔫' },
];

export default function EmailAccounts() {
  const queryClient = useQueryClient();
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [selectedProvider, setSelectedProvider] = useState('');

  const { data, isLoading } = useQuery({
    queryKey: ['emailAccounts'],
    queryFn: () => emailAccountsAPI.list(),
  });

  const accounts = data?.data || data || [];

  const addMutation = useMutation({
    mutationFn: emailAccountsAPI.add,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['emailAccounts'] });
      setAddModalOpen(false);
      setSelectedProvider('');
      reset();
      toast.success('Email account added');
    },
    onError: (err) => toast.error(err.response?.data?.message || 'Failed to add account'),
  });

  const deleteMutation = useMutation({
    mutationFn: emailAccountsAPI.delete,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['emailAccounts'] });
      toast.success('Account removed');
    },
  });

  const testMutation = useMutation({
    mutationFn: emailAccountsAPI.test,
    onSuccess: () => toast.success('Connection successful!'),
    onError: () => toast.error('Connection failed. Check your settings.'),
  });

  const { register, handleSubmit, reset, formState: { errors } } = useForm({
    resolver: zodResolver(smtpSchema),
    defaultValues: { provider: '', dailyLimit: 50 },
  });

  const onSubmit = (formData) => {
    addMutation.mutate({ ...formData, provider: selectedProvider });
  };

  const healthColor = (health) => {
    if (health === 'good') return 'bg-emerald-500';
    if (health === 'warning') return 'bg-amber-500';
    return 'bg-red-500';
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Email Accounts</h1>
          <p className="text-sm text-slate-500 mt-1">Manage your sending accounts and SMTP connections</p>
        </div>
        <Button onClick={() => { reset(); setSelectedProvider(''); setAddModalOpen(true); }}>
          <Plus className="w-4 h-4" /> Add Account
        </Button>
      </div>

      {!isLoading && accounts.length === 0 ? (
        <Card>
          <EmptyState
            icon={Mail}
            title="No email accounts"
            description="Connect your email accounts to start sending campaigns."
            actionLabel="Add Email Account"
            onAction={() => setAddModalOpen(true)}
          />
        </Card>
      ) : isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {[1, 2].map((i) => (
            <div key={i} className="card p-6">
              <div className="skeleton h-5 w-48 mb-3" />
              <div className="skeleton h-4 w-32 mb-6" />
              <div className="skeleton h-2 w-full rounded-full" />
            </div>
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {accounts.map((account) => (
            <Card key={account.id}>
              <div className="flex items-start justify-between mb-4">
                <div className="flex items-center gap-3">
                  <div className={cn('w-3 h-3 rounded-full', healthColor(account.health))} />
                  <div>
                    <p className="text-sm font-semibold text-slate-900">{account.email}</p>
                    <p className="text-xs text-slate-500">{account.displayName || account.provider}</p>
                  </div>
                </div>
                <DropdownMenu
                  trigger={
                    <button className="p-1 rounded hover:bg-slate-100">
                      <MoreHorizontal className="w-4 h-4 text-slate-400" />
                    </button>
                  }
                  items={[
                    { label: 'Test Connection', icon: TestTube, onClick: () => testMutation.mutate(account.id) },
                    { label: 'Refresh Health', icon: RefreshCw, onClick: () => queryClient.invalidateQueries({ queryKey: ['emailAccounts'] }) },
                    { divider: true },
                    { label: 'Remove', icon: Trash2, danger: true, onClick: () => deleteMutation.mutate(account.id) },
                  ]}
                />
              </div>

              <div className="space-y-3">
                <div>
                  <div className="flex items-center justify-between text-xs mb-1">
                    <span className="text-slate-500">Daily usage</span>
                    <span className="font-medium text-slate-700">
                      {account.sentToday || 0} / {account.dailyLimit || 50}
                    </span>
                  </div>
                  <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className={cn(
                        'h-full rounded-full transition-all',
                        ((account.sentToday || 0) / (account.dailyLimit || 50)) > 0.8
                          ? 'bg-amber-500'
                          : 'bg-primary-500'
                      )}
                      style={{ width: `${Math.min(((account.sentToday || 0) / (account.dailyLimit || 50)) * 100, 100)}%` }}
                    />
                  </div>
                </div>

                <div className="flex items-center justify-between pt-2 border-t border-slate-100">
                  <div className="flex items-center gap-1.5">
                    <Flame className={cn('w-4 h-4', account.warmupEnabled ? 'text-orange-500' : 'text-slate-300')} />
                    <span className="text-xs text-slate-600">
                      {account.warmupEnabled ? 'Warmup active' : 'Warmup off'}
                    </span>
                  </div>
                  <span className="text-xs text-slate-500 capitalize">{account.provider}</span>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal
        open={addModalOpen}
        onClose={() => { setAddModalOpen(false); setSelectedProvider(''); }}
        title="Add Email Account"
        size="lg"
      >
        {!selectedProvider ? (
          <div>
            <p className="text-sm text-slate-600 mb-4">Select your email provider</p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {providers.map((p) => (
                <button
                  key={p.id}
                  onClick={() => setSelectedProvider(p.id)}
                  className="flex items-center gap-3 p-4 rounded-xl border border-slate-200 hover:border-primary-300 hover:bg-primary-50 transition-colors text-left"
                >
                  <span className="text-2xl">{p.icon}</span>
                  <span className="text-sm font-medium text-slate-700">{p.label}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            <div className="flex items-center gap-2 p-3 bg-slate-50 rounded-lg mb-4">
              <span className="text-lg">{providers.find((p) => p.id === selectedProvider)?.icon}</span>
              <span className="text-sm font-medium text-slate-700">
                {providers.find((p) => p.id === selectedProvider)?.label}
              </span>
              <button
                type="button"
                onClick={() => setSelectedProvider('')}
                className="ml-auto text-xs text-primary-600 hover:underline"
              >
                Change
              </button>
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div className="col-span-2 sm:col-span-1">
                <label className="label">Email Address</label>
                <input {...register('email')} className={`input-field ${errors.email ? 'input-error' : ''}`} placeholder="you@domain.com" />
                {errors.email && <p className="text-xs text-red-500 mt-1">{errors.email.message}</p>}
              </div>
              <div className="col-span-2 sm:col-span-1">
                <label className="label">Display Name</label>
                <input {...register('displayName')} className={`input-field ${errors.displayName ? 'input-error' : ''}`} placeholder="John from Acme" />
                {errors.displayName && <p className="text-xs text-red-500 mt-1">{errors.displayName.message}</p>}
              </div>
            </div>

            {selectedProvider === 'mailgun' ? (
              <div className="space-y-4">
                <div>
                  <label className="label">Mailgun API Key</label>
                  <input {...register('apiKey')} className="input-field" placeholder="key-xxxxxxxx" />
                </div>
                <div>
                  <label className="label">Mailgun Domain</label>
                  <input {...register('domain')} className="input-field" placeholder="mg.yourdomain.com" />
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                <div className="grid grid-cols-3 gap-4">
                  <div className="col-span-2">
                    <label className="label">SMTP Host</label>
                    <input
                      {...register('smtpHost')}
                      className="input-field"
                      placeholder={
                        selectedProvider === 'gmail'
                          ? 'smtp.gmail.com'
                          : selectedProvider === 'outlook'
                          ? 'smtp.office365.com'
                          : selectedProvider === 'zoho'
                          ? 'smtp.zoho.com'
                          : 'smtp.example.com'
                      }
                    />
                  </div>
                  <div>
                    <label className="label">Port</label>
                    <input {...register('smtpPort')} type="number" className="input-field" placeholder="587" />
                  </div>
                </div>
                <div>
                  <label className="label">SMTP Username</label>
                  <input {...register('smtpUser')} className="input-field" placeholder="you@domain.com" />
                </div>
                <div>
                  <label className="label">SMTP Password / App Password</label>
                  <input {...register('smtpPass')} type="password" className="input-field" placeholder="App-specific password" />
                </div>
              </div>
            )}

            <div>
              <label className="label">Daily Sending Limit</label>
              <input {...register('dailyLimit')} type="number" className="input-field w-32" min="1" max="500" />
              <p className="text-xs text-slate-500 mt-1">Recommended: start with 20-30 for new accounts</p>
            </div>

            <div className="flex justify-end gap-2 pt-4 border-t border-slate-200">
              <Button variant="secondary" type="button" onClick={() => { setAddModalOpen(false); setSelectedProvider(''); }}>
                Cancel
              </Button>
              <Button type="submit" loading={addMutation.isPending}>
                Add Account
              </Button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}
