import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { inboxAPI } from '../services/api';
import Card from '../components/common/Card';
import Badge from '../components/common/Badge';
import Button from '../components/common/Button';
import EmptyState from '../components/common/EmptyState';
import { Inbox as InboxIcon, Send, ThumbsUp, ThumbsDown, Clock, Search } from 'lucide-react';
import { cn, formatRelative, truncate, getInitials } from '../utils/helpers';
import toast from 'react-hot-toast';

const categoryFilters = [
  { id: 'all', label: 'All' },
  { id: 'interested', label: 'Interested' },
  { id: 'not_interested', label: 'Not Interested' },
  { id: 'ooo', label: 'Out of Office' },
];

export default function Inbox() {
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState('all');
  const [selectedId, setSelectedId] = useState(null);
  const [replyText, setReplyText] = useState('');
  const [searchQuery, setSearchQuery] = useState('');

  const { data, isLoading } = useQuery({
    queryKey: ['inbox', { category: filter !== 'all' ? filter : undefined, search: searchQuery || undefined }],
    queryFn: () => inboxAPI.list({ category: filter !== 'all' ? filter : undefined, search: searchQuery || undefined }),
  });

  const messages = data?.data || data || [];

  const { data: thread } = useQuery({
    queryKey: ['inbox-thread', selectedId],
    queryFn: () => inboxAPI.getThread(selectedId),
    enabled: !!selectedId,
  });

  const replyMutation = useMutation({
    mutationFn: ({ id, body }) => inboxAPI.reply(id, { body }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['inbox-thread', selectedId] });
      setReplyText('');
      toast.success('Reply sent');
    },
    onError: () => toast.error('Failed to send reply'),
  });

  const categorizeMutation = useMutation({
    mutationFn: ({ id, category }) => inboxAPI.categorize(id, category),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['inbox'] });
      queryClient.invalidateQueries({ queryKey: ['inbox-thread', selectedId] });
      toast.success('Category updated');
    },
  });

  const threadData = thread || {};
  const threadMessages = threadData.messages || [];

  const handleReply = () => {
    if (!replyText.trim() || !selectedId) return;
    replyMutation.mutate({ id: selectedId, body: replyText });
  };

  const selectedMessage = messages.find((m) => m.id === selectedId);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Inbox</h1>
        <p className="text-sm text-slate-500 mt-1">Manage replies from your campaigns</p>
      </div>

      <div className="flex h-[calc(100vh-220px)] gap-0 rounded-xl border border-slate-200 bg-white overflow-hidden">
        {/* Left panel - message list */}
        <div className="w-full sm:w-96 flex-shrink-0 flex flex-col border-r border-slate-200">
          <div className="p-3 border-b border-slate-200 space-y-3">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
              <input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search replies..."
                className="input-field pl-9 text-sm"
              />
            </div>
            <div className="flex gap-1">
              {categoryFilters.map((f) => (
                <button
                  key={f.id}
                  onClick={() => setFilter(f.id)}
                  className={cn(
                    'px-2.5 py-1 text-xs font-medium rounded-full transition-colors',
                    filter === f.id
                      ? 'bg-primary-100 text-primary-700'
                      : 'text-slate-500 hover:bg-slate-100'
                  )}
                >
                  {f.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex-1 overflow-y-auto">
            {isLoading ? (
              <div className="p-4 space-y-3">
                {[1, 2, 3, 4].map((i) => (
                  <div key={i} className="skeleton h-16 w-full rounded-lg" />
                ))}
              </div>
            ) : messages.length === 0 ? (
              <div className="flex items-center justify-center h-full">
                <div className="text-center p-6">
                  <InboxIcon className="w-10 h-10 mx-auto text-slate-300 mb-2" />
                  <p className="text-sm text-slate-500">No replies yet</p>
                </div>
              </div>
            ) : (
              messages.map((msg) => (
                <button
                  key={msg.id}
                  onClick={() => setSelectedId(msg.id)}
                  className={cn(
                    'w-full flex items-start gap-3 p-4 text-left border-b border-slate-100 transition-colors',
                    selectedId === msg.id ? 'bg-primary-50' : 'hover:bg-slate-50'
                  )}
                >
                  <div className="flex items-center justify-center w-9 h-9 rounded-full bg-slate-200 text-slate-600 text-xs font-semibold flex-shrink-0">
                    {getInitials(msg.contactName || msg.from)}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-medium text-slate-900 truncate">
                        {msg.contactName || msg.from}
                      </p>
                      <span className="text-[10px] text-slate-400 flex-shrink-0">
                        {formatRelative(msg.receivedAt)}
                      </span>
                    </div>
                    <p className="text-xs font-medium text-slate-700 truncate mt-0.5">{msg.subject}</p>
                    <div className="flex items-center gap-2 mt-1">
                      <p className="text-xs text-slate-500 truncate flex-1">{truncate(msg.preview, 60)}</p>
                      {msg.category && <Badge status={msg.category} className="text-[10px]" />}
                    </div>
                  </div>
                </button>
              ))
            )}
          </div>
        </div>

        {/* Right panel - thread view */}
        <div className="hidden sm:flex flex-1 flex-col">
          {!selectedId ? (
            <div className="flex-1 flex items-center justify-center">
              <div className="text-center">
                <InboxIcon className="w-16 h-16 mx-auto text-slate-200 mb-3" />
                <p className="text-sm text-slate-500">Select a message to view the conversation</p>
              </div>
            </div>
          ) : (
            <>
              <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200">
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">
                    {selectedMessage?.subject || 'Thread'}
                  </h3>
                  <p className="text-xs text-slate-500">{selectedMessage?.contactName || selectedMessage?.from}</p>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    onClick={() => categorizeMutation.mutate({ id: selectedId, category: 'interested' })}
                    className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-emerald-200 text-emerald-700 hover:bg-emerald-50 transition-colors"
                  >
                    <ThumbsUp className="w-3.5 h-3.5" /> Interested
                  </button>
                  <button
                    onClick={() => categorizeMutation.mutate({ id: selectedId, category: 'not_interested' })}
                    className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50 transition-colors"
                  >
                    <ThumbsDown className="w-3.5 h-3.5" /> Not Interested
                  </button>
                  <button
                    onClick={() => categorizeMutation.mutate({ id: selectedId, category: 'ooo' })}
                    className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-amber-200 text-amber-700 hover:bg-amber-50 transition-colors"
                  >
                    <Clock className="w-3.5 h-3.5" /> OOO
                  </button>
                </div>
              </div>

              <div className="flex-1 overflow-y-auto p-6 space-y-4">
                {threadMessages.map((msg, i) => (
                  <div
                    key={i}
                    className={cn(
                      'max-w-[80%] p-4 rounded-xl',
                      msg.direction === 'outbound'
                        ? 'ml-auto bg-primary-50 border border-primary-100'
                        : 'bg-slate-50 border border-slate-200'
                    )}
                  >
                    <div className="flex items-center justify-between mb-2">
                      <span className="text-xs font-medium text-slate-700">{msg.from}</span>
                      <span className="text-[10px] text-slate-400">{formatRelative(msg.date)}</span>
                    </div>
                    <div className="text-sm text-slate-700 whitespace-pre-wrap">{msg.body}</div>
                  </div>
                ))}
                {threadMessages.length === 0 && (
                  <p className="text-sm text-slate-500 text-center py-8">Loading thread...</p>
                )}
              </div>

              <div className="p-4 border-t border-slate-200">
                <div className="flex gap-2">
                  <textarea
                    value={replyText}
                    onChange={(e) => setReplyText(e.target.value)}
                    placeholder="Type your reply..."
                    className="input-field flex-1 min-h-[80px] resize-none"
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) handleReply();
                    }}
                  />
                </div>
                <div className="flex items-center justify-between mt-2">
                  <span className="text-xs text-slate-400">Cmd+Enter to send</span>
                  <Button size="sm" onClick={handleReply} loading={replyMutation.isPending} disabled={!replyText.trim()}>
                    <Send className="w-4 h-4" /> Send Reply
                  </Button>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
