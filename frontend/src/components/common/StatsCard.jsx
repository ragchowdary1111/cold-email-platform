import { cn } from '../../utils/helpers';
import { TrendingUp, TrendingDown } from 'lucide-react';

export default function StatsCard({ label, value, trend, trendValue, icon: Icon, loading = false }) {
  if (loading) {
    return (
      <div className="card p-6">
        <div className="skeleton h-4 w-24 mb-3" />
        <div className="skeleton h-8 w-16 mb-2" />
        <div className="skeleton h-3 w-20" />
      </div>
    );
  }

  return (
    <div className="card p-6">
      <div className="flex items-center justify-between mb-3">
        <p className="text-sm font-medium text-slate-500">{label}</p>
        {Icon && (
          <div className="flex items-center justify-center w-10 h-10 rounded-lg bg-primary-50">
            <Icon className="w-5 h-5 text-primary-600" />
          </div>
        )}
      </div>
      <p className="text-2xl font-bold text-slate-900">{value}</p>
      {trendValue !== undefined && (
        <div className="flex items-center gap-1 mt-2">
          {trend === 'up' ? (
            <TrendingUp className="w-4 h-4 text-emerald-500" />
          ) : (
            <TrendingDown className="w-4 h-4 text-red-500" />
          )}
          <span
            className={cn('text-sm font-medium', trend === 'up' ? 'text-emerald-600' : 'text-red-600')}
          >
            {trendValue}%
          </span>
          <span className="text-sm text-slate-500">vs last period</span>
        </div>
      )}
    </div>
  );
}
