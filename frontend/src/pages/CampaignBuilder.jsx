import { useState, useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { campaignsAPI, emailAccountsAPI, contactsAPI } from '../services/api';
import Button from '../components/common/Button';
import Card from '../components/common/Card';
import {
  ArrowLeft, ArrowRight, Plus, Trash2, GripVertical, Clock, Check, Mail,
} from 'lucide-react';
import { cn, generateId } from '../utils/helpers';
import toast from 'react-hot-toast';

const STEPS_NAV = [
  { id: 1, label: 'Setup' },
  { id: 2, label: 'Sequence' },
  { id: 3, label: 'Schedule' },
  { id: 4, label: 'Review' },
];

export default function CampaignBuilder() {
  const { id } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const isEditing = !!id;

  const [currentStep, setCurrentStep] = useState(1);
  const [campaign, setCampaign] = useState({
    name: '',
    emailAccountIds: [],
    contactListId: '',
    steps: [{ id: generateId(), subject: '', body: '', delay: 1, delayUnit: 'days', variants: [] }],
    schedule: {
      days: ['mon', 'tue', 'wed', 'thu', 'fri'],
      startHour: 9,
      endHour: 17,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    },
  });

  const { data: existingCampaign } = useQuery({
    queryKey: ['campaign', id],
    queryFn: () => campaignsAPI.get(id),
    enabled: isEditing,
  });

  const { data: accounts } = useQuery({
    queryKey: ['emailAccounts'],
    queryFn: () => emailAccountsAPI.list(),
  });

  const { data: contactLists } = useQuery({
    queryKey: ['contacts'],
    queryFn: () => contactsAPI.list({ limit: 100 }),
  });

  useEffect(() => {
    if (existingCampaign) {
      setCampaign({
        name: existingCampaign.name || '',
        emailAccountIds: existingCampaign.emailAccountIds || [],
        contactListId: existingCampaign.contactListId || '',
        steps: existingCampaign.steps?.length
          ? existingCampaign.steps
          : [{ id: generateId(), subject: '', body: '', delay: 1, delayUnit: 'days', variants: [] }],
        schedule: existingCampaign.schedule || campaign.schedule,
      });
    }
  }, [existingCampaign]);

  const emailAccounts = accounts?.data || accounts || [];
  const contacts = contactLists?.data || contactLists || [];

  const createMutation = useMutation({
    mutationFn: (data) => (isEditing ? campaignsAPI.update(id, data) : campaignsAPI.create(data)),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['campaigns'] });
      toast.success(isEditing ? 'Campaign updated' : 'Campaign created');
      navigate(`/campaigns/${result?.id || id || ''}`);
    },
    onError: (err) => toast.error(err.response?.data?.message || 'Failed to save campaign'),
  });

  const updateField = (field, value) => setCampaign((prev) => ({ ...prev, [field]: value }));

  const addStep = () => {
    setCampaign((prev) => ({
      ...prev,
      steps: [...prev.steps, { id: generateId(), subject: '', body: '', delay: 2, delayUnit: 'days', variants: [] }],
    }));
  };

  const removeStep = (stepId) => {
    if (campaign.steps.length <= 1) return;
    setCampaign((prev) => ({ ...prev, steps: prev.steps.filter((s) => s.id !== stepId) }));
  };

  const updateStep = (stepId, field, value) => {
    setCampaign((prev) => ({
      ...prev,
      steps: prev.steps.map((s) => (s.id === stepId ? { ...s, [field]: value } : s)),
    }));
  };

  const toggleDay = (day) => {
    setCampaign((prev) => ({
      ...prev,
      schedule: {
        ...prev.schedule,
        days: prev.schedule.days.includes(day)
          ? prev.schedule.days.filter((d) => d !== day)
          : [...prev.schedule.days, day],
      },
    }));
  };

  const handleLaunch = () => createMutation.mutate(campaign);

  const allDays = [
    { key: 'mon', label: 'Mon' },
    { key: 'tue', label: 'Tue' },
    { key: 'wed', label: 'Wed' },
    { key: 'thu', label: 'Thu' },
    { key: 'fri', label: 'Fri' },
    { key: 'sat', label: 'Sat' },
    { key: 'sun', label: 'Sun' },
  ];

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="flex items-center gap-4">
        <button onClick={() => navigate('/campaigns')} className="p-2 rounded-lg hover:bg-slate-100">
          <ArrowLeft className="w-5 h-5 text-slate-600" />
        </button>
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            {isEditing ? 'Edit Campaign' : 'Create Campaign'}
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">Step {currentStep} of 4</p>
        </div>
      </div>

      {/* Step Navigation */}
      <div className="flex items-center gap-0 bg-white rounded-xl border border-slate-200 p-1">
        {STEPS_NAV.map((step, i) => (
          <button
            key={step.id}
            onClick={() => setCurrentStep(step.id)}
            className={cn(
              'flex-1 flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg text-sm font-medium transition-colors',
              currentStep === step.id
                ? 'bg-primary-600 text-white shadow-sm'
                : currentStep > step.id
                ? 'text-primary-600'
                : 'text-slate-500'
            )}
          >
            <span
              className={cn(
                'flex items-center justify-center w-6 h-6 rounded-full text-xs font-semibold',
                currentStep === step.id
                  ? 'bg-white/20 text-white'
                  : currentStep > step.id
                  ? 'bg-primary-100 text-primary-600'
                  : 'bg-slate-200 text-slate-500'
              )}
            >
              {currentStep > step.id ? <Check className="w-3.5 h-3.5" /> : step.id}
            </span>
            <span className="hidden sm:inline">{step.label}</span>
          </button>
        ))}
      </div>

      {/* Step 1: Setup */}
      {currentStep === 1 && (
        <Card title="Campaign Setup">
          <div className="space-y-5">
            <div>
              <label className="label">Campaign Name</label>
              <input
                value={campaign.name}
                onChange={(e) => updateField('name', e.target.value)}
                className="input-field"
                placeholder="e.g., Q1 Outreach - SaaS Founders"
              />
            </div>

            <div>
              <label className="label">Email Accounts</label>
              <p className="text-xs text-slate-500 mb-2">Select accounts to rotate between when sending</p>
              <div className="space-y-2">
                {emailAccounts.length === 0 ? (
                  <p className="text-sm text-slate-500">No email accounts available. Add one first.</p>
                ) : (
                  emailAccounts.map((account) => (
                    <label
                      key={account.id}
                      className={cn(
                        'flex items-center gap-3 p-3 rounded-lg border cursor-pointer transition-colors',
                        campaign.emailAccountIds.includes(account.id)
                          ? 'border-primary-300 bg-primary-50'
                          : 'border-slate-200 hover:border-slate-300'
                      )}
                    >
                      <input
                        type="checkbox"
                        checked={campaign.emailAccountIds.includes(account.id)}
                        onChange={(e) => {
                          if (e.target.checked) {
                            updateField('emailAccountIds', [...campaign.emailAccountIds, account.id]);
                          } else {
                            updateField('emailAccountIds', campaign.emailAccountIds.filter((i) => i !== account.id));
                          }
                        }}
                        className="w-4 h-4 rounded border-slate-300 text-primary-600 focus:ring-primary-500"
                      />
                      <Mail className="w-4 h-4 text-slate-400" />
                      <span className="text-sm text-slate-700">{account.email}</span>
                      <span className="text-xs text-slate-500 ml-auto">
                        {account.sentToday || 0}/{account.dailyLimit || 50} today
                      </span>
                    </label>
                  ))
                )}
              </div>
            </div>

            <div>
              <label className="label">Contact List / Source</label>
              <select
                value={campaign.contactListId}
                onChange={(e) => updateField('contactListId', e.target.value)}
                className="input-field"
              >
                <option value="">Select contacts...</option>
                <option value="all">All Contacts ({contacts.length || 0})</option>
              </select>
            </div>
          </div>
        </Card>
      )}

      {/* Step 2: Email Sequence */}
      {currentStep === 2 && (
        <div className="space-y-4">
          <Card title="Email Sequence">
            <p className="text-sm text-slate-500 mb-4">
              Build your email sequence. Add follow-ups with delays between each step.
            </p>
          </Card>

          {campaign.steps.map((step, index) => (
            <div key={step.id} className="relative">
              {index > 0 && (
                <div className="flex items-center gap-2 pl-8 py-2">
                  <div className="w-0.5 h-4 bg-slate-300" />
                  <Clock className="w-4 h-4 text-slate-400" />
                  <span className="text-xs text-slate-500">
                    Wait {step.delay} {step.delayUnit} after previous step
                  </span>
                </div>
              )}
              <Card>
                <div className="space-y-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <GripVertical className="w-4 h-4 text-slate-300" />
                      <span className="text-sm font-semibold text-slate-700">Step {index + 1}</span>
                      {index === 0 && (
                        <span className="px-2 py-0.5 text-xs rounded-full bg-primary-100 text-primary-700">
                          Initial Email
                        </span>
                      )}
                    </div>
                    {campaign.steps.length > 1 && (
                      <button
                        onClick={() => removeStep(step.id)}
                        className="p-1.5 rounded-lg text-slate-400 hover:bg-red-50 hover:text-red-500"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>

                  {index > 0 && (
                    <div className="flex items-center gap-3">
                      <label className="text-sm text-slate-600">Delay:</label>
                      <input
                        type="number"
                        min="1"
                        value={step.delay}
                        onChange={(e) => updateStep(step.id, 'delay', parseInt(e.target.value) || 1)}
                        className="input-field w-20"
                      />
                      <select
                        value={step.delayUnit}
                        onChange={(e) => updateStep(step.id, 'delayUnit', e.target.value)}
                        className="input-field w-28"
                      >
                        <option value="hours">Hours</option>
                        <option value="days">Days</option>
                      </select>
                    </div>
                  )}

                  <div>
                    <label className="label">Subject Line</label>
                    <input
                      value={step.subject}
                      onChange={(e) => updateStep(step.id, 'subject', e.target.value)}
                      className="input-field"
                      placeholder="e.g., Quick question about {{company}}"
                    />
                  </div>

                  <div>
                    <label className="label">Email Body</label>
                    <div className="mb-2 flex flex-wrap gap-1">
                      {['{{firstName}}', '{{lastName}}', '{{company}}', '{{title}}'].map((v) => (
                        <button
                          key={v}
                          type="button"
                          onClick={() => updateStep(step.id, 'body', step.body + v)}
                          className="px-2 py-1 text-xs rounded border border-slate-200 text-slate-600 hover:bg-slate-50"
                        >
                          {v}
                        </button>
                      ))}
                      <button
                        type="button"
                        onClick={() => updateStep(step.id, 'body', step.body + '{Hi|Hello|Hey}')}
                        className="px-2 py-1 text-xs rounded border border-amber-200 text-amber-700 bg-amber-50 hover:bg-amber-100"
                      >
                        Spintax
                      </button>
                    </div>
                    <textarea
                      value={step.body}
                      onChange={(e) => updateStep(step.id, 'body', e.target.value)}
                      className="input-field min-h-[160px] font-mono text-sm"
                      placeholder={`{Hi|Hello|Hey} {{firstName}},\n\nI noticed that {{company}} is...\n\nBest,\n[Your name]`}
                    />
                  </div>
                </div>
              </Card>
            </div>
          ))}

          <button
            onClick={addStep}
            className="w-full flex items-center justify-center gap-2 p-4 rounded-xl border-2 border-dashed border-slate-300 text-sm font-medium text-slate-500 hover:border-primary-400 hover:text-primary-600 transition-colors"
          >
            <Plus className="w-4 h-4" /> Add Follow-up Step
          </button>
        </div>
      )}

      {/* Step 3: Schedule */}
      {currentStep === 3 && (
        <Card title="Sending Schedule">
          <div className="space-y-6">
            <div>
              <label className="label">Send on these days</label>
              <div className="flex flex-wrap gap-2 mt-2">
                {allDays.map((day) => (
                  <button
                    key={day.key}
                    onClick={() => toggleDay(day.key)}
                    className={cn(
                      'px-4 py-2 rounded-lg text-sm font-medium border transition-colors',
                      campaign.schedule.days.includes(day.key)
                        ? 'border-primary-300 bg-primary-50 text-primary-700'
                        : 'border-slate-200 text-slate-600 hover:border-slate-300'
                    )}
                  >
                    {day.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="label">Start Hour</label>
                <select
                  value={campaign.schedule.startHour}
                  onChange={(e) =>
                    setCampaign((prev) => ({
                      ...prev,
                      schedule: { ...prev.schedule, startHour: parseInt(e.target.value) },
                    }))
                  }
                  className="input-field"
                >
                  {Array.from({ length: 24 }, (_, i) => (
                    <option key={i} value={i}>
                      {i.toString().padStart(2, '0')}:00
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="label">End Hour</label>
                <select
                  value={campaign.schedule.endHour}
                  onChange={(e) =>
                    setCampaign((prev) => ({
                      ...prev,
                      schedule: { ...prev.schedule, endHour: parseInt(e.target.value) },
                    }))
                  }
                  className="input-field"
                >
                  {Array.from({ length: 24 }, (_, i) => (
                    <option key={i} value={i}>
                      {i.toString().padStart(2, '0')}:00
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <label className="label">Timezone</label>
              <input
                value={campaign.schedule.timezone}
                onChange={(e) =>
                  setCampaign((prev) => ({
                    ...prev,
                    schedule: { ...prev.schedule, timezone: e.target.value },
                  }))
                }
                className="input-field"
              />
            </div>
          </div>
        </Card>
      )}

      {/* Step 4: Review */}
      {currentStep === 4 && (
        <div className="space-y-4">
          <Card title="Review Campaign">
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <p className="text-xs text-slate-500">Campaign Name</p>
                  <p className="text-sm font-medium text-slate-900">{campaign.name || 'Untitled'}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Email Accounts</p>
                  <p className="text-sm font-medium text-slate-900">{campaign.emailAccountIds.length} selected</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Sequence Steps</p>
                  <p className="text-sm font-medium text-slate-900">{campaign.steps.length} email(s)</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Sending Days</p>
                  <p className="text-sm font-medium text-slate-900 capitalize">
                    {campaign.schedule.days.join(', ')}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Sending Hours</p>
                  <p className="text-sm font-medium text-slate-900">
                    {campaign.schedule.startHour}:00 - {campaign.schedule.endHour}:00
                  </p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Timezone</p>
                  <p className="text-sm font-medium text-slate-900">{campaign.schedule.timezone}</p>
                </div>
              </div>
            </div>
          </Card>

          <Card title="Sequence Preview">
            <div className="space-y-3">
              {campaign.steps.map((step, index) => (
                <div key={step.id} className="p-3 rounded-lg border border-slate-200">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-xs font-semibold text-slate-500">STEP {index + 1}</span>
                    {index > 0 && (
                      <span className="text-xs text-slate-400">
                        (after {step.delay} {step.delayUnit})
                      </span>
                    )}
                  </div>
                  <p className="text-sm font-medium text-slate-900">{step.subject || 'No subject'}</p>
                  <p className="text-xs text-slate-500 mt-1 line-clamp-2">
                    {step.body || 'No body content'}
                  </p>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}

      {/* Navigation Buttons */}
      <div className="flex items-center justify-between pt-4 border-t border-slate-200">
        <Button
          variant="secondary"
          onClick={() => (currentStep > 1 ? setCurrentStep(currentStep - 1) : navigate('/campaigns'))}
        >
          <ArrowLeft className="w-4 h-4" /> {currentStep > 1 ? 'Previous' : 'Cancel'}
        </Button>
        {currentStep < 4 ? (
          <Button onClick={() => setCurrentStep(currentStep + 1)}>
            Next <ArrowRight className="w-4 h-4" />
          </Button>
        ) : (
          <Button onClick={handleLaunch} loading={createMutation.isPending}>
            {isEditing ? 'Save Changes' : 'Launch Campaign'}
          </Button>
        )}
      </div>
    </div>
  );
}
