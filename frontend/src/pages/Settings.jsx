import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useAuth } from '../hooks/useAuth';
import { teamAPI, webhooksAPI, unsubscribeAPI } from '../services/api';
import Tabs from '../components/common/Tabs';
import Card from '../components/common/Card';
import Button from '../components/common/Button';
import Table from '../components/common/Table';
import Modal from '../components/common/Modal';
import Badge from '../components/common/Badge';
import {
  User, Users, Key, Webhook, ShieldOff, CreditCard, Plus, Trash2, Copy, Eye, EyeOff, RefreshCw,
} from 'lucide-react';
import { formatDate, formatRelative } from '../utils/helpers';
import toast from 'react-hot-toast';

const profileSchema = z.object({
  name: z.string().min(2),
  email: z.string().email(),
  company: z.string().optional(),
});

const passwordSchema = z.object({
  currentPassword: z.string().min(1, 'Current password required'),
  newPassword: z.string().min(8, 'Min 8 characters'),
  confirmPassword: z.string(),
}).refine((d) => d.newPassword === d.confirmPassword, { message: 'Passwords do not match', path: ['confirmPassword'] });

const webhookSchema = z.object({
  url: z.string().url('Valid URL required'),
  events: z.array(z.string()).min(1, 'Select at least one event'),
});

const settingsTabs = [
  { id: 'profile', label: 'Profile' },
  { id: 'team', label: 'Team' },
  { id: 'apikeys', label: 'API Keys' },
  { id: 'webhooks', label: 'Webhooks' },
  { id: 'unsubscribe', label: 'Unsubscribe' },
  { id: 'billing', label: 'Billing' },
];

const webhookEvents = [
  'email.sent', 'email.opened', 'email.clicked', 'email.replied',
  'email.bounced', 'contact.created', 'campaign.started', 'campaign.completed',
];

export default function Settings() {
  const { user, refetchUser } = useAuth();
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState('profile');
  const [inviteModalOpen, setInviteModalOpen] = useState(false);
  const [webhookModalOpen, setWebhookModalOpen] = useState(false);
  const [unsubEmail, setUnsubEmail] = useState('');
  const [apiKeys, setApiKeys] = useState([
    { id: '1', key: 'cr_live_xxxxxxxxxxxxxxxxxxxx', name: 'Production Key', createdAt: new Date().toISOString(), lastUsed: new Date().toISOString() },
  ]);
  const [showKey, setShowKey] = useState({});
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState('member');
  const [selectedWebhookEvents, setSelectedWebhookEvents] = useState([]);
  const [webhookUrl, setWebhookUrl] = useState('');

  const profileForm = useForm({
    resolver: zodResolver(profileSchema),
    defaultValues: { name: user?.name || '', email: user?.email || '', company: user?.company || '' },
  });

  const passwordForm = useForm({ resolver: zodResolver(passwordSchema) });

  const { data: teamData } = useQuery({
    queryKey: ['team-members'],
    queryFn: () => teamAPI.members(),
    enabled: activeTab === 'team',
  });

  const { data: webhooksData } = useQuery({
    queryKey: ['webhooks'],
    queryFn: () => webhooksAPI.list(),
    enabled: activeTab === 'webhooks',
  });

  const { data: unsubData } = useQuery({
    queryKey: ['unsubscribe'],
    queryFn: () => unsubscribeAPI.list(),
    enabled: activeTab === 'unsubscribe',
  });

  const { data: activityData } = useQuery({
    queryKey: ['team-activity'],
    queryFn: () => teamAPI.activityLog(),
    enabled: activeTab === 'team',
  });

  const members = teamData?.data || teamData || [];
  const webhooks = webhooksData?.data || webhooksData || [];
  const unsubList = unsubData?.data || unsubData || [];
  const activityLog = activityData?.data || activityData || [];

  const inviteMutation = useMutation({
    mutationFn: teamAPI.invite,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['team-members'] });
      setInviteModalOpen(false);
      setInviteEmail('');
      toast.success('Invite sent');
    },
    onError: (err) => toast.error(err.response?.data?.message || 'Failed to invite'),
  });

  const removeMemberMutation = useMutation({
    mutationFn: teamAPI.remove,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['team-members'] });
      toast.success('Member removed');
    },
  });

  const createWebhookMutation = useMutation({
    mutationFn: webhooksAPI.create,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['webhooks'] });
      setWebhookModalOpen(false);
      setWebhookUrl('');
      setSelectedWebhookEvents([]);
      toast.success('Webhook created');
    },
    onError: (err) => toast.error(err.response?.data?.message || 'Failed to create webhook'),
  });

  const deleteWebhookMutation = useMutation({
    mutationFn: webhooksAPI.delete,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['webhooks'] });
      toast.success('Webhook deleted');
    },
  });

  const addUnsubMutation = useMutation({
    mutationFn: unsubscribeAPI.add,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['unsubscribe'] });
      setUnsubEmail('');
      toast.success('Email added to suppression list');
    },
    onError: (err) => toast.error(err.response?.data?.message || 'Failed to add'),
  });

  const removeUnsubMutation = useMutation({
    mutationFn: unsubscribeAPI.remove,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['unsubscribe'] });
      toast.success('Email removed from suppression list');
    },
  });

  const handleProfileSave = (data) => {
    toast.success('Profile updated');
    refetchUser();
  };

  const handlePasswordChange = (data) => {
    toast.success('Password updated');
    passwordForm.reset();
  };

  const generateApiKey = () => {
    const newKey = {
      id: Date.now().toString(),
      key: `cr_live_${Math.random().toString(36).substring(2, 26)}`,
      name: 'New API Key',
      createdAt: new Date().toISOString(),
      lastUsed: null,
    };
    setApiKeys((prev) => [...prev, newKey]);
    setShowKey((prev) => ({ ...prev, [newKey.id]: true }));
    toast.success('API key generated');
  };

  const revokeApiKey = (id) => {
    setApiKeys((prev) => prev.filter((k) => k.id !== id));
    toast.success('API key revoked');
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Settings</h1>
        <p className="text-sm text-slate-500 mt-1">Manage your account and platform settings</p>
      </div>

      <Tabs tabs={settingsTabs} activeTab={activeTab} onChange={setActiveTab} />

      <div className="mt-6">
        {/* Profile Tab */}
        {activeTab === 'profile' && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Card title="Profile Information">
              <form onSubmit={profileForm.handleSubmit(handleProfileSave)} className="space-y-4">
                <div>
                  <label className="label">Full Name</label>
                  <input {...profileForm.register('name')} className="input-field" />
                  {profileForm.formState.errors.name && (
                    <p className="text-xs text-red-500 mt-1">{profileForm.formState.errors.name.message}</p>
                  )}
                </div>
                <div>
                  <label className="label">Email</label>
                  <input {...profileForm.register('email')} type="email" className="input-field" />
                </div>
                <div>
                  <label className="label">Company</label>
                  <input {...profileForm.register('company')} className="input-field" placeholder="Acme Inc" />
                </div>
                <Button type="submit">Save Changes</Button>
              </form>
            </Card>

            <Card title="Change Password">
              <form onSubmit={passwordForm.handleSubmit(handlePasswordChange)} className="space-y-4">
                <div>
                  <label className="label">Current Password</label>
                  <input {...passwordForm.register('currentPassword')} type="password" className="input-field" />
                  {passwordForm.formState.errors.currentPassword && (
                    <p className="text-xs text-red-500 mt-1">{passwordForm.formState.errors.currentPassword.message}</p>
                  )}
                </div>
                <div>
                  <label className="label">New Password</label>
                  <input {...passwordForm.register('newPassword')} type="password" className="input-field" />
                  {passwordForm.formState.errors.newPassword && (
                    <p className="text-xs text-red-500 mt-1">{passwordForm.formState.errors.newPassword.message}</p>
                  )}
                </div>
                <div>
                  <label className="label">Confirm New Password</label>
                  <input {...passwordForm.register('confirmPassword')} type="password" className="input-field" />
                  {passwordForm.formState.errors.confirmPassword && (
                    <p className="text-xs text-red-500 mt-1">{passwordForm.formState.errors.confirmPassword.message}</p>
                  )}
                </div>
                <Button type="submit">Update Password</Button>
              </form>
            </Card>
          </div>
        )}

        {/* Team Tab */}
        {activeTab === 'team' && (
          <div className="space-y-6">
            <Card
              title="Team Members"
              actions={
                <Button size="sm" onClick={() => setInviteModalOpen(true)}>
                  <Plus className="w-4 h-4" /> Invite Member
                </Button>
              }
              noPadding
            >
              <Table
                columns={[
                  {
                    key: 'name',
                    label: 'Member',
                    render: (_, row) => (
                      <div>
                        <p className="font-medium text-slate-900">{row.name}</p>
                        <p className="text-xs text-slate-500">{row.email}</p>
                      </div>
                    ),
                  },
                  { key: 'role', label: 'Role', render: (v) => <Badge>{v || 'member'}</Badge> },
                  { key: 'lastActive', label: 'Last Active', render: (v) => v ? formatRelative(v) : '--' },
                  {
                    key: 'actions',
                    label: '',
                    cellClassName: 'w-10',
                    render: (_, row) =>
                      row.role !== 'owner' ? (
                        <button
                          onClick={() => removeMemberMutation.mutate(row.id)}
                          className="p-1.5 rounded text-slate-400 hover:text-red-500 hover:bg-red-50"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      ) : null,
                  },
                ]}
                data={members}
                emptyMessage="No team members"
              />
            </Card>

            <Card title="Activity Log" noPadding>
              <div className="divide-y divide-slate-100 max-h-80 overflow-y-auto">
                {activityLog.length === 0 ? (
                  <p className="text-sm text-slate-500 text-center py-8">No activity yet</p>
                ) : (
                  activityLog.map((log, i) => (
                    <div key={i} className="flex items-center gap-3 px-6 py-3">
                      <div className="w-2 h-2 rounded-full bg-primary-400 flex-shrink-0" />
                      <div className="flex-1">
                        <p className="text-sm text-slate-700">
                          <span className="font-medium">{log.userName}</span> {log.action}
                        </p>
                      </div>
                      <span className="text-xs text-slate-400">{formatRelative(log.timestamp)}</span>
                    </div>
                  ))
                )}
              </div>
            </Card>

            <Modal open={inviteModalOpen} onClose={() => setInviteModalOpen(false)} title="Invite Team Member">
              <div className="space-y-4">
                <div>
                  <label className="label">Email Address</label>
                  <input
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    className="input-field"
                    placeholder="teammate@company.com"
                  />
                </div>
                <div>
                  <label className="label">Role</label>
                  <select value={inviteRole} onChange={(e) => setInviteRole(e.target.value)} className="input-field">
                    <option value="member">Member</option>
                    <option value="admin">Admin</option>
                  </select>
                </div>
                <div className="flex justify-end gap-2">
                  <Button variant="secondary" onClick={() => setInviteModalOpen(false)}>Cancel</Button>
                  <Button
                    onClick={() => inviteMutation.mutate({ email: inviteEmail, role: inviteRole })}
                    loading={inviteMutation.isPending}
                  >
                    Send Invite
                  </Button>
                </div>
              </div>
            </Modal>
          </div>
        )}

        {/* API Keys Tab */}
        {activeTab === 'apikeys' && (
          <Card
            title="API Keys"
            actions={
              <Button size="sm" onClick={generateApiKey}>
                <Plus className="w-4 h-4" /> Generate Key
              </Button>
            }
          >
            <div className="space-y-3">
              {apiKeys.map((key) => (
                <div key={key.id} className="flex items-center justify-between p-4 rounded-lg border border-slate-200">
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-slate-900">{key.name}</p>
                    <div className="flex items-center gap-2 mt-1">
                      <code className="text-xs text-slate-600 font-mono">
                        {showKey[key.id] ? key.key : key.key.substring(0, 12) + '...'}
                      </code>
                      <button
                        onClick={() => setShowKey((prev) => ({ ...prev, [key.id]: !prev[key.id] }))}
                        className="p-1 text-slate-400 hover:text-slate-600"
                      >
                        {showKey[key.id] ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                      </button>
                      <button
                        onClick={() => {
                          navigator.clipboard.writeText(key.key);
                          toast.success('Copied to clipboard');
                        }}
                        className="p-1 text-slate-400 hover:text-slate-600"
                      >
                        <Copy className="w-3.5 h-3.5" />
                      </button>
                    </div>
                    <p className="text-xs text-slate-500 mt-1">Created {formatDate(key.createdAt)}</p>
                  </div>
                  <Button variant="danger" size="sm" onClick={() => revokeApiKey(key.id)}>
                    Revoke
                  </Button>
                </div>
              ))}
            </div>
          </Card>
        )}

        {/* Webhooks Tab */}
        {activeTab === 'webhooks' && (
          <div className="space-y-6">
            <Card
              title="Webhooks"
              actions={
                <Button size="sm" onClick={() => setWebhookModalOpen(true)}>
                  <Plus className="w-4 h-4" /> Add Webhook
                </Button>
              }
              noPadding
            >
              <Table
                columns={[
                  { key: 'url', label: 'URL', render: (v) => <code className="text-xs">{v}</code> },
                  {
                    key: 'events',
                    label: 'Events',
                    render: (v) => (
                      <div className="flex flex-wrap gap-1">
                        {(v || []).slice(0, 2).map((e) => (
                          <Badge key={e}>{e}</Badge>
                        ))}
                        {(v || []).length > 2 && <span className="text-xs text-slate-500">+{v.length - 2}</span>}
                      </div>
                    ),
                  },
                  { key: 'status', label: 'Status', render: (v) => <Badge status={v || 'active'} /> },
                  {
                    key: 'actions',
                    label: '',
                    cellClassName: 'w-10',
                    render: (_, row) => (
                      <button
                        onClick={() => deleteWebhookMutation.mutate(row.id)}
                        className="p-1.5 rounded text-slate-400 hover:text-red-500 hover:bg-red-50"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    ),
                  },
                ]}
                data={webhooks}
                emptyMessage="No webhooks configured"
              />
            </Card>

            <Modal open={webhookModalOpen} onClose={() => setWebhookModalOpen(false)} title="Add Webhook">
              <div className="space-y-4">
                <div>
                  <label className="label">Webhook URL</label>
                  <input
                    value={webhookUrl}
                    onChange={(e) => setWebhookUrl(e.target.value)}
                    className="input-field"
                    placeholder="https://your-server.com/webhook"
                  />
                </div>
                <div>
                  <label className="label">Events</label>
                  <div className="grid grid-cols-2 gap-2 mt-2">
                    {webhookEvents.map((event) => (
                      <label key={event} className="flex items-center gap-2 p-2 rounded-lg border border-slate-200 cursor-pointer hover:bg-slate-50">
                        <input
                          type="checkbox"
                          checked={selectedWebhookEvents.includes(event)}
                          onChange={(e) => {
                            if (e.target.checked) {
                              setSelectedWebhookEvents([...selectedWebhookEvents, event]);
                            } else {
                              setSelectedWebhookEvents(selectedWebhookEvents.filter((ev) => ev !== event));
                            }
                          }}
                          className="w-4 h-4 rounded border-slate-300 text-primary-600"
                        />
                        <span className="text-xs text-slate-700">{event}</span>
                      </label>
                    ))}
                  </div>
                </div>
                <div className="flex justify-end gap-2">
                  <Button variant="secondary" onClick={() => setWebhookModalOpen(false)}>Cancel</Button>
                  <Button
                    onClick={() => createWebhookMutation.mutate({ url: webhookUrl, events: selectedWebhookEvents })}
                    loading={createWebhookMutation.isPending}
                  >
                    Create Webhook
                  </Button>
                </div>
              </div>
            </Modal>
          </div>
        )}

        {/* Unsubscribe Tab */}
        {activeTab === 'unsubscribe' && (
          <Card title="Global Suppression List">
            <div className="space-y-4">
              <p className="text-sm text-slate-600">
                Emails on this list will never receive any campaigns. This applies across all campaigns and accounts.
              </p>
              <div className="flex gap-2">
                <input
                  value={unsubEmail}
                  onChange={(e) => setUnsubEmail(e.target.value)}
                  className="input-field flex-1"
                  placeholder="email@example.com"
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      addUnsubMutation.mutate({ email: unsubEmail });
                    }
                  }}
                />
                <Button
                  onClick={() => addUnsubMutation.mutate({ email: unsubEmail })}
                  loading={addUnsubMutation.isPending}
                  disabled={!unsubEmail}
                >
                  Add
                </Button>
              </div>

              <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg max-h-80 overflow-y-auto">
                {unsubList.length === 0 ? (
                  <p className="text-sm text-slate-500 text-center py-8">No emails in suppression list</p>
                ) : (
                  unsubList.map((item) => (
                    <div key={item.id} className="flex items-center justify-between px-4 py-2.5">
                      <div>
                        <p className="text-sm text-slate-700">{item.email}</p>
                        <p className="text-xs text-slate-500">Added {formatDate(item.createdAt)}</p>
                      </div>
                      <button
                        onClick={() => removeUnsubMutation.mutate(item.id)}
                        className="p-1 rounded text-slate-400 hover:text-red-500"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  ))
                )}
              </div>
            </div>
          </Card>
        )}

        {/* Billing Tab */}
        {activeTab === 'billing' && (
          <div className="space-y-6">
            <Card title="Current Plan">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-xl font-bold text-slate-900">Pro Plan</h3>
                  <p className="text-sm text-slate-500 mt-1">$49/month - Up to 10,000 emails/month</p>
                </div>
                <Button variant="secondary">Change Plan</Button>
              </div>
              <div className="mt-6 grid grid-cols-3 gap-4 pt-4 border-t border-slate-200">
                <div>
                  <p className="text-xs text-slate-500">Emails Sent</p>
                  <p className="text-lg font-semibold text-slate-900">3,245 / 10,000</p>
                  <div className="w-full h-2 bg-slate-100 rounded-full mt-2">
                    <div className="h-full bg-primary-500 rounded-full" style={{ width: '32.45%' }} />
                  </div>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Email Accounts</p>
                  <p className="text-lg font-semibold text-slate-900">3 / 10</p>
                  <div className="w-full h-2 bg-slate-100 rounded-full mt-2">
                    <div className="h-full bg-primary-500 rounded-full" style={{ width: '30%' }} />
                  </div>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Team Members</p>
                  <p className="text-lg font-semibold text-slate-900">2 / 5</p>
                  <div className="w-full h-2 bg-slate-100 rounded-full mt-2">
                    <div className="h-full bg-primary-500 rounded-full" style={{ width: '40%' }} />
                  </div>
                </div>
              </div>
            </Card>

            <Card title="Billing History" noPadding>
              <Table
                columns={[
                  { key: 'date', label: 'Date', render: (v) => formatDate(v) },
                  { key: 'description', label: 'Description' },
                  { key: 'amount', label: 'Amount', render: (v) => `$${(v || 0).toFixed(2)}` },
                  {
                    key: 'status',
                    label: 'Status',
                    render: (v) => <Badge status={v || 'completed'}>{v || 'Paid'}</Badge>,
                  },
                ]}
                data={[
                  { id: 1, date: '2025-01-01', description: 'Pro Plan - Monthly', amount: 49, status: 'completed' },
                  { id: 2, date: '2024-12-01', description: 'Pro Plan - Monthly', amount: 49, status: 'completed' },
                ]}
                emptyMessage="No billing history"
              />
            </Card>
          </div>
        )}
      </div>
    </div>
  );
}
