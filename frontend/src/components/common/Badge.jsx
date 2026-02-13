import { cn, getStatusColor } from '../../utils/helpers';

export default function Badge({ children, status, variant, className }) {
  const colorClass = status ? getStatusColor(status) : variant || 'bg-slate-100 text-slate-600';
  return (
    <span
      className={cn(
        'inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium capitalize',
        colorClass,
        className
      )}
    >
      {children || status}
    </span>
  );
}
