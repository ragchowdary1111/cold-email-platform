import { useState, useCallback } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useDropzone } from 'react-dropzone';
import Papa from 'papaparse';
import { contactsAPI } from '../services/api';
import Table from '../components/common/Table';
import Button from '../components/common/Button';
import Modal from '../components/common/Modal';
import Badge from '../components/common/Badge';
import SearchInput from '../components/common/SearchInput';
import EmptyState from '../components/common/EmptyState';
import Card from '../components/common/Card';
import DropdownMenu from '../components/common/DropdownMenu';
import {
  Plus, Upload, Download, Trash2, Tag, Users, MoreHorizontal, X, FileSpreadsheet,
} from 'lucide-react';
import { formatDate, truncate } from '../utils/helpers';
import toast from 'react-hot-toast';

const contactSchema = z.object({
  email: z.string().email('Valid email required'),
  firstName: z.string().optional(),
  lastName: z.string().optional(),
  company: z.string().optional(),
  title: z.string().optional(),
  phone: z.string().optional(),
  tags: z.string().optional(),
});

export default function Contacts() {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [selectedRows, setSelectedRows] = useState([]);
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [importModalOpen, setImportModalOpen] = useState(false);
  const [detailContact, setDetailContact] = useState(null);
  const [csvData, setCsvData] = useState(null);
  const [fieldMapping, setFieldMapping] = useState({});

  const { data, isLoading } = useQuery({
    queryKey: ['contacts', { search, page }],
    queryFn: () => contactsAPI.list({ search, page, limit: 20 }),
  });

  const contacts = data?.data || data || [];
  const pagination = data?.pagination || { page, total: contacts.length, perPage: 20, totalPages: 1 };

  const createMutation = useMutation({
    mutationFn: contactsAPI.create,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['contacts'] });
      setAddModalOpen(false);
      toast.success('Contact added');
    },
    onError: (err) => toast.error(err.response?.data?.message || 'Failed to add contact'),
  });

  const deleteMutation = useMutation({
    mutationFn: contactsAPI.delete,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['contacts'] });
      toast.success('Contact deleted');
    },
  });

  const bulkDeleteMutation = useMutation({
    mutationFn: contactsAPI.bulkDelete,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['contacts'] });
      setSelectedRows([]);
      toast.success('Contacts deleted');
    },
  });

  const importMutation = useMutation({
    mutationFn: (formData) => contactsAPI.importCSV(formData),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['contacts'] });
      setImportModalOpen(false);
      setCsvData(null);
      toast.success(`Imported ${result?.imported || 0} contacts`);
    },
    onError: (err) => toast.error(err.response?.data?.message || 'Import failed'),
  });

  const { register, handleSubmit, reset, formState: { errors } } = useForm({
    resolver: zodResolver(contactSchema),
  });

  const onDrop = useCallback((files) => {
    const file = files[0];
    if (!file) return;
    Papa.parse(file, {
      header: true,
      skipEmptyLines: true,
      complete: (results) => {
        setCsvData({ file, headers: results.meta.fields || [], preview: results.data.slice(0, 5), total: results.data.length });
        const autoMap = {};
        const headers = results.meta.fields || [];
        const fieldNames = ['email', 'firstName', 'lastName', 'company', 'title', 'phone'];
        fieldNames.forEach((f) => {
          const match = headers.find((h) => h.toLowerCase().replace(/[_\s]/g, '') === f.toLowerCase());
          if (match) autoMap[f] = match;
        });
        setFieldMapping(autoMap);
      },
    });
  }, []);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: { 'text/csv': ['.csv'] },
    maxFiles: 1,
  });

  const handleImport = () => {
    if (!csvData?.file) return;
    const formData = new FormData();
    formData.append('file', csvData.file);
    formData.append('mapping', JSON.stringify(fieldMapping));
    importMutation.mutate(formData);
  };

  const handleExport = async () => {
    try {
      const blob = await contactsAPI.export({ search });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'contacts.csv';
      a.click();
      URL.revokeObjectURL(url);
      toast.success('Export started');
    } catch {
      toast.error('Export failed');
    }
  };

  const onAddSubmit = (formData) => {
    createMutation.mutate({
      ...formData,
      tags: formData.tags ? formData.tags.split(',').map((t) => t.trim()) : [],
    });
    reset();
  };

  const columns = [
    {
      key: 'name',
      label: 'Name',
      sortable: true,
      render: (_, row) => (
        <div>
          <p className="font-medium text-slate-900">
            {row.firstName || row.lastName ? `${row.firstName || ''} ${row.lastName || ''}`.trim() : '--'}
          </p>
          <p className="text-xs text-slate-500">{row.email}</p>
        </div>
      ),
    },
    { key: 'company', label: 'Company', sortable: true, render: (v) => v || '--' },
    {
      key: 'status',
      label: 'Status',
      render: (v) => <Badge status={v || 'active'} />,
    },
    {
      key: 'tags',
      label: 'Tags',
      render: (v) =>
        v && v.length > 0 ? (
          <div className="flex flex-wrap gap-1">
            {v.slice(0, 2).map((tag) => (
              <span key={tag} className="px-2 py-0.5 text-xs rounded-full bg-slate-100 text-slate-600">
                {tag}
              </span>
            ))}
            {v.length > 2 && <span className="text-xs text-slate-500">+{v.length - 2}</span>}
          </div>
        ) : (
          '--'
        ),
    },
    {
      key: 'lastContacted',
      label: 'Last Contacted',
      sortable: true,
      render: (v) => (v ? formatDate(v) : 'Never'),
    },
    {
      key: 'actions',
      label: '',
      cellClassName: 'w-10',
      render: (_, row) => (
        <DropdownMenu
          trigger={
            <button className="p-1 rounded hover:bg-slate-100">
              <MoreHorizontal className="w-4 h-4 text-slate-400" />
            </button>
          }
          items={[
            { label: 'View Details', onClick: () => setDetailContact(row) },
            { label: 'Edit', onClick: () => setDetailContact(row) },
            { divider: true },
            { label: 'Delete', danger: true, icon: Trash2, onClick: () => deleteMutation.mutate(row.id) },
          ]}
        />
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Contacts</h1>
          <p className="text-sm text-slate-500 mt-1">Manage your contact lists</p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="secondary" size="sm" onClick={() => setImportModalOpen(true)}>
            <Upload className="w-4 h-4" /> Import
          </Button>
          <Button variant="secondary" size="sm" onClick={handleExport}>
            <Download className="w-4 h-4" /> Export
          </Button>
          <Button size="sm" onClick={() => { reset(); setAddModalOpen(true); }}>
            <Plus className="w-4 h-4" /> Add Contact
          </Button>
        </div>
      </div>

      <Card noPadding>
        <div className="p-4 border-b border-slate-200 flex flex-col sm:flex-row items-start sm:items-center gap-3">
          <SearchInput value={search} onChange={setSearch} placeholder="Search contacts..." className="w-full sm:w-72" />
          {selectedRows.length > 0 && (
            <div className="flex items-center gap-2">
              <span className="text-sm text-slate-500">{selectedRows.length} selected</span>
              <Button
                variant="danger"
                size="sm"
                onClick={() => {
                  const ids = selectedRows.map((i) => contacts[i]?.id).filter(Boolean);
                  bulkDeleteMutation.mutate(ids);
                }}
              >
                <Trash2 className="w-3.5 h-3.5" /> Delete
              </Button>
            </div>
          )}
        </div>
        {!isLoading && contacts.length === 0 && !search ? (
          <EmptyState
            icon={Users}
            title="No contacts yet"
            description="Import a CSV or add contacts manually to get started."
            actionLabel="Import Contacts"
            onAction={() => setImportModalOpen(true)}
          />
        ) : (
          <Table
            columns={columns}
            data={contacts}
            loading={isLoading}
            selectable
            selectedRows={selectedRows}
            onSelectionChange={setSelectedRows}
            pagination={pagination}
            onPageChange={setPage}
            onRowClick={(row) => setDetailContact(row)}
          />
        )}
      </Card>

      {/* Add Contact Modal */}
      <Modal open={addModalOpen} onClose={() => setAddModalOpen(false)} title="Add Contact">
        <form onSubmit={handleSubmit(onAddSubmit)} className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="label">First Name</label>
              <input {...register('firstName')} className="input-field" placeholder="John" />
            </div>
            <div>
              <label className="label">Last Name</label>
              <input {...register('lastName')} className="input-field" placeholder="Doe" />
            </div>
          </div>
          <div>
            <label className="label">Email *</label>
            <input {...register('email')} className={`input-field ${errors.email ? 'input-error' : ''}`} placeholder="john@company.com" />
            {errors.email && <p className="text-xs text-red-500 mt-1">{errors.email.message}</p>}
          </div>
          <div>
            <label className="label">Company</label>
            <input {...register('company')} className="input-field" placeholder="Acme Inc" />
          </div>
          <div>
            <label className="label">Job Title</label>
            <input {...register('title')} className="input-field" placeholder="CEO" />
          </div>
          <div>
            <label className="label">Tags</label>
            <input {...register('tags')} className="input-field" placeholder="lead, enterprise (comma separated)" />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" type="button" onClick={() => setAddModalOpen(false)}>Cancel</Button>
            <Button type="submit" loading={createMutation.isPending}>Add Contact</Button>
          </div>
        </form>
      </Modal>

      {/* Import CSV Modal */}
      <Modal open={importModalOpen} onClose={() => { setImportModalOpen(false); setCsvData(null); }} title="Import Contacts" size="lg">
        {!csvData ? (
          <div
            {...getRootProps()}
            className={`border-2 border-dashed rounded-xl p-12 text-center cursor-pointer transition-colors ${
              isDragActive ? 'border-primary-400 bg-primary-50' : 'border-slate-300 hover:border-slate-400'
            }`}
          >
            <input {...getInputProps()} />
            <FileSpreadsheet className="w-12 h-12 mx-auto text-slate-400 mb-4" />
            <p className="text-sm font-medium text-slate-700">Drop your CSV file here, or click to browse</p>
            <p className="text-xs text-slate-500 mt-1">Supports .csv files</p>
          </div>
        ) : (
          <div className="space-y-6">
            <div className="flex items-center justify-between p-3 bg-slate-50 rounded-lg">
              <div className="flex items-center gap-2">
                <FileSpreadsheet className="w-5 h-5 text-slate-500" />
                <span className="text-sm font-medium text-slate-700">{csvData.file.name}</span>
                <span className="text-xs text-slate-500">({csvData.total} rows)</span>
              </div>
              <button onClick={() => setCsvData(null)} className="p-1 rounded hover:bg-slate-200">
                <X className="w-4 h-4 text-slate-400" />
              </button>
            </div>

            <div>
              <h4 className="text-sm font-semibold text-slate-900 mb-3">Field Mapping</h4>
              <div className="grid grid-cols-2 gap-3">
                {['email', 'firstName', 'lastName', 'company', 'title', 'phone'].map((field) => (
                  <div key={field} className="flex items-center gap-2">
                    <span className="text-sm text-slate-600 w-24 capitalize">{field.replace(/([A-Z])/g, ' $1')}</span>
                    <select
                      value={fieldMapping[field] || ''}
                      onChange={(e) => setFieldMapping({ ...fieldMapping, [field]: e.target.value })}
                      className="input-field flex-1"
                    >
                      <option value="">-- Skip --</option>
                      {csvData.headers.map((h) => (
                        <option key={h} value={h}>{h}</option>
                      ))}
                    </select>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <h4 className="text-sm font-semibold text-slate-900 mb-3">Preview</h4>
              <div className="overflow-x-auto rounded-lg border border-slate-200">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="bg-slate-50">
                      {csvData.headers.slice(0, 6).map((h) => (
                        <th key={h} className="px-3 py-2 text-left text-xs font-medium text-slate-500">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {csvData.preview.map((row, i) => (
                      <tr key={i}>
                        {csvData.headers.slice(0, 6).map((h) => (
                          <td key={h} className="px-3 py-2 text-slate-700">{truncate(row[h], 30)}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => { setImportModalOpen(false); setCsvData(null); }}>Cancel</Button>
              <Button onClick={handleImport} loading={importMutation.isPending}>
                Import {csvData.total} Contacts
              </Button>
            </div>
          </div>
        )}
      </Modal>

      {/* Contact Detail Slide-over */}
      {detailContact && (
        <div className="fixed inset-0 z-50 flex justify-end">
          <div className="fixed inset-0 bg-black/30" onClick={() => setDetailContact(null)} />
          <div className="relative w-full max-w-md bg-white shadow-xl overflow-y-auto">
            <div className="flex items-center justify-between p-6 border-b border-slate-200">
              <h3 className="text-lg font-semibold text-slate-900">Contact Details</h3>
              <button onClick={() => setDetailContact(null)} className="p-1.5 rounded-lg hover:bg-slate-100">
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <div className="p-6 space-y-6">
              <div className="flex items-center gap-4">
                <div className="flex items-center justify-center w-14 h-14 rounded-full bg-primary-100 text-primary-700 text-lg font-semibold">
                  {(detailContact.firstName?.[0] || detailContact.email[0]).toUpperCase()}
                </div>
                <div>
                  <p className="text-lg font-semibold text-slate-900">
                    {detailContact.firstName || detailContact.lastName
                      ? `${detailContact.firstName || ''} ${detailContact.lastName || ''}`.trim()
                      : detailContact.email}
                  </p>
                  <p className="text-sm text-slate-500">{detailContact.email}</p>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div>
                  <p className="text-xs text-slate-500 mb-1">Company</p>
                  <p className="text-sm font-medium text-slate-900">{detailContact.company || '--'}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500 mb-1">Title</p>
                  <p className="text-sm font-medium text-slate-900">{detailContact.title || '--'}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500 mb-1">Status</p>
                  <Badge status={detailContact.status || 'active'} />
                </div>
                <div>
                  <p className="text-xs text-slate-500 mb-1">Last Contacted</p>
                  <p className="text-sm font-medium text-slate-900">{detailContact.lastContacted ? formatDate(detailContact.lastContacted) : 'Never'}</p>
                </div>
              </div>

              {detailContact.tags && detailContact.tags.length > 0 && (
                <div>
                  <p className="text-xs text-slate-500 mb-2">Tags</p>
                  <div className="flex flex-wrap gap-1.5">
                    {detailContact.tags.map((tag) => (
                      <span key={tag} className="px-2.5 py-1 text-xs rounded-full bg-slate-100 text-slate-600">{tag}</span>
                    ))}
                  </div>
                </div>
              )}

              <div className="flex gap-2 pt-4 border-t border-slate-200">
                <Button variant="secondary" size="sm" className="flex-1" onClick={() => setDetailContact(null)}>Close</Button>
                <Button variant="danger" size="sm" onClick={() => { deleteMutation.mutate(detailContact.id); setDetailContact(null); }}>
                  <Trash2 className="w-3.5 h-3.5" /> Delete
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
