import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { templatesAPI } from '../services/api';
import Button from '../components/common/Button';
import Card from '../components/common/Card';
import Modal from '../components/common/Modal';
import EmptyState from '../components/common/EmptyState';
import Tabs from '../components/common/Tabs';
import SearchInput from '../components/common/SearchInput';
import DropdownMenu from '../components/common/DropdownMenu';
import { Plus, FileText, MoreHorizontal, Trash2, Pencil, Eye, Copy } from 'lucide-react';
import { formatDate, truncate } from '../utils/helpers';
import toast from 'react-hot-toast';

const variables = [
  { key: '{{firstName}}', label: 'First Name' },
  { key: '{{lastName}}', label: 'Last Name' },
  { key: '{{company}}', label: 'Company' },
  { key: '{{title}}', label: 'Job Title' },
  { key: '{{email}}', label: 'Email' },
  { key: '{{custom1}}', label: 'Custom 1' },
];

const sampleData = {
  firstName: 'Sarah',
  lastName: 'Johnson',
  company: 'TechCorp',
  title: 'VP of Sales',
  email: 'sarah@techcorp.com',
  custom1: 'Series B',
};

export default function Templates() {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');
  const [editorOpen, setEditorOpen] = useState(false);
  const [editingTemplate, setEditingTemplate] = useState(null);
  const [previewTab, setPreviewTab] = useState('edit');
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');

  const { data, isLoading } = useQuery({
    queryKey: ['templates', { search }],
    queryFn: () => templatesAPI.list({ search }),
  });

  const templates = data?.data || data || [];

  const createMutation = useMutation({
    mutationFn: (d) => (editingTemplate ? templatesAPI.update(editingTemplate.id, d) : templatesAPI.create(d)),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
      closeEditor();
      toast.success(editingTemplate ? 'Template updated' : 'Template created');
    },
    onError: (err) => toast.error(err.response?.data?.message || 'Failed to save template'),
  });

  const deleteMutation = useMutation({
    mutationFn: templatesAPI.delete,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
      toast.success('Template deleted');
    },
  });

  const openEditor = (template) => {
    setEditingTemplate(template || null);
    setSubject(template?.subject || '');
    setBody(template?.body || '');
    setPreviewTab('edit');
    setEditorOpen(true);
  };

  const closeEditor = () => {
    setEditorOpen(false);
    setEditingTemplate(null);
    setSubject('');
    setBody('');
  };

  const handleSave = () => {
    if (!subject.trim()) {
      toast.error('Subject line is required');
      return;
    }
    createMutation.mutate({ subject, body });
  };

  const renderPreview = (text) => {
    let result = text;
    Object.entries(sampleData).forEach(([key, value]) => {
      result = result.replace(new RegExp(`\\{\\{${key}\\}\\}`, 'g'), value);
    });
    const spintaxRegex = /\{([^{}]+)\}/g;
    result = result.replace(spintaxRegex, (match, group) => {
      const options = group.split('|');
      return options[0];
    });
    return result;
  };

  const insertVariable = (variable) => {
    setBody((prev) => prev + variable);
  };

  const insertSpintax = () => {
    setBody((prev) => prev + '{Hi|Hello|Hey}');
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Templates</h1>
          <p className="text-sm text-slate-500 mt-1">Create reusable email templates with variables</p>
        </div>
        <Button onClick={() => openEditor(null)}>
          <Plus className="w-4 h-4" /> New Template
        </Button>
      </div>

      <SearchInput value={search} onChange={setSearch} placeholder="Search templates..." className="w-full sm:w-72" />

      {!isLoading && templates.length === 0 && !search ? (
        <Card>
          <EmptyState
            icon={FileText}
            title="No templates yet"
            description="Create email templates with variables to speed up your campaigns."
            actionLabel="Create Template"
            onAction={() => openEditor(null)}
          />
        </Card>
      ) : isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="card p-6">
              <div className="skeleton h-5 w-40 mb-3" />
              <div className="skeleton h-16 w-full mb-3" />
              <div className="skeleton h-4 w-24" />
            </div>
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {templates.map((template) => (
            <Card key={template.id} className="hover:shadow-md transition-shadow">
              <div className="flex items-start justify-between mb-3">
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-semibold text-slate-900 truncate">{template.subject}</p>
                  <p className="text-xs text-slate-500 mt-1">{formatDate(template.updatedAt || template.createdAt)}</p>
                </div>
                <DropdownMenu
                  trigger={
                    <button className="p-1 rounded hover:bg-slate-100">
                      <MoreHorizontal className="w-4 h-4 text-slate-400" />
                    </button>
                  }
                  items={[
                    { label: 'Edit', icon: Pencil, onClick: () => openEditor(template) },
                    { label: 'Duplicate', icon: Copy, onClick: () => openEditor({ ...template, id: undefined, subject: `Copy of ${template.subject}` }) },
                    { divider: true },
                    { label: 'Delete', icon: Trash2, danger: true, onClick: () => deleteMutation.mutate(template.id) },
                  ]}
                />
              </div>
              <p className="text-sm text-slate-600 line-clamp-3">{truncate(template.body, 120)}</p>
              <button
                onClick={() => openEditor(template)}
                className="mt-3 text-xs text-primary-600 font-medium hover:underline"
              >
                Edit template
              </button>
            </Card>
          ))}
        </div>
      )}

      <Modal open={editorOpen} onClose={closeEditor} title={editingTemplate ? 'Edit Template' : 'New Template'} size="xl">
        <div className="flex flex-col lg:flex-row gap-6">
          <div className="flex-1 space-y-4">
            <Tabs
              tabs={[
                { id: 'edit', label: 'Edit' },
                { id: 'preview', label: 'Preview' },
              ]}
              activeTab={previewTab}
              onChange={setPreviewTab}
            />

            {previewTab === 'edit' ? (
              <>
                <div>
                  <label className="label">Subject Line</label>
                  <input
                    value={subject}
                    onChange={(e) => setSubject(e.target.value)}
                    className="input-field"
                    placeholder="e.g., Quick question about {{company}}"
                  />
                </div>
                <div>
                  <label className="label">Email Body</label>
                  <textarea
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                    className="input-field min-h-[280px] font-mono text-sm"
                    placeholder={`{Hi|Hello|Hey} {{firstName}},\n\nI came across {{company}} and was impressed by...\n\nWould you be open to a quick chat this week?\n\nBest,\n[Your Name]`}
                  />
                </div>
              </>
            ) : (
              <div className="p-4 rounded-lg border border-slate-200 bg-slate-50">
                <p className="text-sm font-medium text-slate-900 mb-3 pb-3 border-b border-slate-200">
                  Subject: {renderPreview(subject) || 'No subject'}
                </p>
                <div className="text-sm text-slate-700 whitespace-pre-wrap">
                  {renderPreview(body) || 'No body content'}
                </div>
              </div>
            )}
          </div>

          <div className="w-full lg:w-56 space-y-4">
            <div>
              <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Variables</p>
              <div className="space-y-1">
                {variables.map((v) => (
                  <button
                    key={v.key}
                    onClick={() => insertVariable(v.key)}
                    className="flex items-center justify-between w-full px-3 py-2 text-xs rounded-lg border border-slate-200 hover:bg-slate-50 transition-colors"
                  >
                    <span className="text-slate-600">{v.label}</span>
                    <code className="text-primary-600">{v.key}</code>
                  </button>
                ))}
              </div>
            </div>

            <div>
              <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Spintax</p>
              <button
                onClick={insertSpintax}
                className="w-full px-3 py-2 text-xs rounded-lg border border-amber-200 bg-amber-50 text-amber-700 hover:bg-amber-100 transition-colors"
              >
                Insert {'{Hi|Hello|Hey}'}
              </button>
              <p className="text-xs text-slate-500 mt-1.5">
                Spintax randomly picks one variant per email send.
              </p>
            </div>
          </div>
        </div>

        <div className="flex justify-end gap-2 pt-4 mt-4 border-t border-slate-200">
          <Button variant="secondary" onClick={closeEditor}>Cancel</Button>
          <Button onClick={handleSave} loading={createMutation.isPending}>
            {editingTemplate ? 'Update Template' : 'Save Template'}
          </Button>
        </div>
      </Modal>
    </div>
  );
}
