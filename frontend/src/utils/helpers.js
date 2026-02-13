import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';
import { format, formatDistanceToNow, isValid, parseISO } from 'date-fns';

export function cn(...inputs) {
  return twMerge(clsx(inputs));
}

export function formatDate(date, pattern = 'MMM d, yyyy') {
  if (!date) return '';
  const parsed = typeof date === 'string' ? parseISO(date) : date;
  if (!isValid(parsed)) return '';
  return format(parsed, pattern);
}

export function formatDateTime(date) {
  return formatDate(date, 'MMM d, yyyy h:mm a');
}

export function formatRelative(date) {
  if (!date) return '';
  const parsed = typeof date === 'string' ? parseISO(date) : date;
  if (!isValid(parsed)) return '';
  return formatDistanceToNow(parsed, { addSuffix: true });
}

export function formatNumber(num) {
  if (num === null || num === undefined) return '0';
  if (num >= 1000000) return (num / 1000000).toFixed(1).replace(/\.0$/, '') + 'M';
  if (num >= 1000) return (num / 1000).toFixed(1).replace(/\.0$/, '') + 'K';
  return num.toLocaleString();
}

export function formatPercentage(num, decimals = 1) {
  if (num === null || num === undefined) return '0%';
  return `${Number(num).toFixed(decimals)}%`;
}

export function truncate(str, length = 50) {
  if (!str) return '';
  if (str.length <= length) return str;
  return str.slice(0, length) + '...';
}

export function getInitials(name) {
  if (!name) return '';
  return name
    .split(' ')
    .map((word) => word[0])
    .join('')
    .toUpperCase()
    .slice(0, 2);
}

export function getStatusColor(status) {
  const colors = {
    active: 'bg-emerald-100 text-emerald-700',
    running: 'bg-emerald-100 text-emerald-700',
    completed: 'bg-blue-100 text-blue-700',
    paused: 'bg-amber-100 text-amber-700',
    draft: 'bg-slate-100 text-slate-600',
    error: 'bg-red-100 text-red-700',
    failed: 'bg-red-100 text-red-700',
    bounced: 'bg-red-100 text-red-700',
    sent: 'bg-blue-100 text-blue-700',
    opened: 'bg-emerald-100 text-emerald-700',
    replied: 'bg-purple-100 text-purple-700',
    interested: 'bg-emerald-100 text-emerald-700',
    not_interested: 'bg-slate-100 text-slate-600',
    ooo: 'bg-amber-100 text-amber-700',
    unsubscribed: 'bg-red-100 text-red-700',
  };
  return colors[status?.toLowerCase()] || 'bg-slate-100 text-slate-600';
}

export function generateId() {
  return Math.random().toString(36).substring(2, 9);
}

export function debounce(fn, delay = 300) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delay);
  };
}

export function downloadCSV(data, filename = 'export.csv') {
  const blob = new Blob([data], { type: 'text/csv;charset=utf-8;' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
}
