import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { campaignsAPI } from '../services/api';
import Button from '../components/common/Button';
import Badge from '../components/common/Badge';
import SearchInput from '../components/common/SearchInput';
import EmptyState from '../components/common/EmptyState';
import Card from '../components/common/Card';
import DropdownMenu from '../components/common/DropdownMenu';
import {
  Plus, Megaphone, Play, Pause, MoreHorizontal, Trash2, Pencil, BarChart3,
} from 'lucide-react';
import { formatNumber, formatPercentage, formatDate } from '../utils/helpers';
import toast from 'react-hot-toast';

export default function Campaigns() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');

  const { data, isLoading } = useQuery({
    queryKey: ['campaigns', { search }],
    queryFn: () => campaignsAPI.list({ search }),
  });

  const campaigns = data?.data || data || [];

  const startMutation = useMutation({
    mutationFn: campaignsAPI.start,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['campaigns'] });
      toast.success('Campaign started');
    },
  });

  const pauseMutation = useMutation({
    mutationFn: campaignsAPI.pause,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['campaigns'] });
      toast.success('Campaign paused');
    },
  });

  const deleteMutation = useMutation({
    mutationFn: campaignsAPI.delete,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['campaigns'] });
      toast.success('Campaign deleted');
    },
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Campaigns</h1>
          <p className="text-sm text-slate-500 mt-1">Create and manage your email campaigns</p>
        </div>
        <Button onClick={() => navigate('/campaigns/new')}>
          <Plus className="w-4 h-4" /> New Campaign
        </Button>
      </div>

      <SearchInput value={search} onChange={setSearch} placeholder="Search campaigns..." className="w-full sm:w-72" />

      {!isLoading && campaigns.length === 0 && !search ? (
        <Card>
          <EmptyState
            icon={Megaphone}
            title="No campaigns yet"
            description="Create your first email campaign to start reaching out to prospects."
            actionLabel="Create Campaign"
            onAction={() => navigate('/campaigns/new')}
          />
        </Card>
      ) : isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="card p-6">
              <div className="skeleton h-5 w-40 mb-3" />
              <div className="skeleton h-4 w-24 mb-6" />
              <div className="grid grid-cols-3 gap-4">
                <div className="skeleton h-8 w-full" />
                <div className="skeleton h-8 w-full" />
                <div className="skeleton h-8 w-full" />
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {campaigns.map((campaign) => (
            <div
              key={campaign.id}
              className="card hover:shadow-md transition-shadow cursor-pointer"
              onClick={() => navigate(`/campaigns/${campaign.id}`)}
            >
              <div className="p-6">
                <div className="flex items-start justify-between mb-4">
                  <div className="flex-1 min-w-0">
                    <h3 className="text-sm font-semibold text-slate-900 truncate">{campaign.name}</h3>
                    <div className="flex items-center gap-2 mt-1.5">
                      <Badge status={campaign.status} />
                      <span className="text-xs text-slate-500">{formatDate(campaign.createdAt)}</span>
                    </div>
                  </div>
                  <div onClick={(e) => e.stopPropagation()}>
                    <DropdownMenu
                      trigger={
                        <button className="p-1 rounded hover:bg-slate-100">
                          <MoreHorizontal className="w-4 h-4 text-slate-400" />
                        </button>
                      }
                      items={[
                        { label: 'View Details', icon: BarChart3, onClick: () => navigate(`/campaigns/${campaign.id}`) },
                        { label: 'Edit', icon: Pencil, onClick: () => navigate(`/campaigns/${campaign.id}/edit`) },
                        campaign.status === 'active'
                          ? { label: 'Pause', icon: Pause, onClick: () => pauseMutation.mutate(campaign.id) }
                          : { label: 'Start', icon: Play, onClick: () => startMutation.mutate(campaign.id) },
                        { divider: true },
                        { label: 'Delete', icon: Trash2, danger: true, onClick: () => deleteMutation.mutate(campaign.id) },
                      ]}
                    />
                  </div>
                </div>

                <div className="grid grid-cols-4 gap-2 pt-4 border-t border-slate-100">
                  <div className="text-center">
                    <p className="text-lg font-semibold text-slate-900">{formatNumber(campaign.sent || 0)}</p>
                    <p className="text-xs text-slate-500">Sent</p>
                  </div>
                  <div className="text-center">
                    <p className="text-lg font-semibold text-slate-900">{formatPercentage(campaign.openRate || 0)}</p>
                    <p className="text-xs text-slate-500">Opened</p>
                  </div>
                  <div className="text-center">
                    <p className="text-lg font-semibold text-slate-900">{formatPercentage(campaign.clickRate || 0)}</p>
                    <p className="text-xs text-slate-500">Clicked</p>
                  </div>
                  <div className="text-center">
                    <p className="text-lg font-semibold text-slate-900">{formatPercentage(campaign.replyRate || 0)}</p>
                    <p className="text-xs text-slate-500">Replied</p>
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
