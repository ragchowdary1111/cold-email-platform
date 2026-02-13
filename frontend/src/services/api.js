import axios from 'axios';

const api = axios.create({
  baseURL: '/api',
  headers: { 'Content-Type': 'application/json' },
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true;
      try {
        const refreshToken = localStorage.getItem('refresh_token');
        if (!refreshToken) throw new Error('No refresh token');
        const { data } = await axios.post('/api/auth/refresh', { refresh_token: refreshToken });
        localStorage.setItem('access_token', data.access_token);
        if (data.refresh_token) localStorage.setItem('refresh_token', data.refresh_token);
        originalRequest.headers.Authorization = `Bearer ${data.access_token}`;
        return api(originalRequest);
      } catch {
        localStorage.removeItem('access_token');
        localStorage.removeItem('refresh_token');
        window.location.href = '/login';
        return Promise.reject(error);
      }
    }
    return Promise.reject(error);
  }
);

// Auth
export const authAPI = {
  login: (credentials) => api.post('/auth/login', credentials).then((r) => r.data),
  register: (data) => api.post('/auth/register', data).then((r) => r.data),
  me: () => api.get('/auth/me').then((r) => r.data),
  refreshToken: (token) => api.post('/auth/refresh', { refresh_token: token }).then((r) => r.data),
};

// Contacts
export const contactsAPI = {
  list: (params) => api.get('/contacts', { params }).then((r) => r.data),
  create: (data) => api.post('/contacts', data).then((r) => r.data),
  importCSV: (formData) =>
    api.post('/contacts/import', formData, { headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => r.data),
  get: (id) => api.get(`/contacts/${id}`).then((r) => r.data),
  update: (id, data) => api.put(`/contacts/${id}`, data).then((r) => r.data),
  delete: (id) => api.delete(`/contacts/${id}`).then((r) => r.data),
  bulkDelete: (ids) => api.post('/contacts/bulk-delete', { ids }).then((r) => r.data),
  export: (params) => api.get('/contacts/export', { params, responseType: 'blob' }).then((r) => r.data),
};

// Campaigns
export const campaignsAPI = {
  list: (params) => api.get('/campaigns', { params }).then((r) => r.data),
  create: (data) => api.post('/campaigns', data).then((r) => r.data),
  get: (id) => api.get(`/campaigns/${id}`).then((r) => r.data),
  update: (id, data) => api.put(`/campaigns/${id}`, data).then((r) => r.data),
  delete: (id) => api.delete(`/campaigns/${id}`).then((r) => r.data),
  start: (id) => api.post(`/campaigns/${id}/start`).then((r) => r.data),
  pause: (id) => api.post(`/campaigns/${id}/pause`).then((r) => r.data),
  resume: (id) => api.post(`/campaigns/${id}/resume`).then((r) => r.data),
  getSteps: (id) => api.get(`/campaigns/${id}/steps`).then((r) => r.data),
  addStep: (id, data) => api.post(`/campaigns/${id}/steps`, data).then((r) => r.data),
  updateStep: (id, stepId, data) => api.put(`/campaigns/${id}/steps/${stepId}`, data).then((r) => r.data),
  deleteStep: (id, stepId) => api.delete(`/campaigns/${id}/steps/${stepId}`).then((r) => r.data),
  getContacts: (id, params) => api.get(`/campaigns/${id}/contacts`, { params }).then((r) => r.data),
  getAnalytics: (id) => api.get(`/campaigns/${id}/analytics`).then((r) => r.data),
};

// Email Accounts
export const emailAccountsAPI = {
  list: () => api.get('/email-accounts').then((r) => r.data),
  add: (data) => api.post('/email-accounts', data).then((r) => r.data),
  test: (id) => api.post(`/email-accounts/${id}/test`).then((r) => r.data),
  update: (id, data) => api.put(`/email-accounts/${id}`, data).then((r) => r.data),
  delete: (id) => api.delete(`/email-accounts/${id}`).then((r) => r.data),
  getHealth: (id) => api.get(`/email-accounts/${id}/health`).then((r) => r.data),
};

// Templates
export const templatesAPI = {
  list: (params) => api.get('/templates', { params }).then((r) => r.data),
  create: (data) => api.post('/templates', data).then((r) => r.data),
  get: (id) => api.get(`/templates/${id}`).then((r) => r.data),
  update: (id, data) => api.put(`/templates/${id}`, data).then((r) => r.data),
  delete: (id) => api.delete(`/templates/${id}`).then((r) => r.data),
  preview: (id, data) => api.post(`/templates/${id}/preview`, data).then((r) => r.data),
};

// Warmup
export const warmupAPI = {
  getStatus: (accountId) => api.get(`/warmup/${accountId}/status`).then((r) => r.data),
  start: (accountId, config) => api.post(`/warmup/${accountId}/start`, config).then((r) => r.data),
  stop: (accountId) => api.post(`/warmup/${accountId}/stop`).then((r) => r.data),
  getHistory: (accountId, params) => api.get(`/warmup/${accountId}/history`, { params }).then((r) => r.data),
};

// Analytics
export const analyticsAPI = {
  dashboard: (params) => api.get('/analytics/dashboard', { params }).then((r) => r.data),
  campaignStats: (params) => api.get('/analytics/campaigns', { params }).then((r) => r.data),
  timeSeries: (params) => api.get('/analytics/time-series', { params }).then((r) => r.data),
  bestTimes: (params) => api.get('/analytics/best-times', { params }).then((r) => r.data),
};

// Webhooks
export const webhooksAPI = {
  list: () => api.get('/webhooks').then((r) => r.data),
  create: (data) => api.post('/webhooks', data).then((r) => r.data),
  update: (id, data) => api.put(`/webhooks/${id}`, data).then((r) => r.data),
  delete: (id) => api.delete(`/webhooks/${id}`).then((r) => r.data),
  getLogs: (id, params) => api.get(`/webhooks/${id}/logs`, { params }).then((r) => r.data),
};

// Unsubscribe
export const unsubscribeAPI = {
  list: (params) => api.get('/unsubscribe', { params }).then((r) => r.data),
  add: (data) => api.post('/unsubscribe', data).then((r) => r.data),
  remove: (id) => api.delete(`/unsubscribe/${id}`).then((r) => r.data),
  import: (formData) =>
    api.post('/unsubscribe/import', formData, { headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => r.data),
};

// Team
export const teamAPI = {
  members: () => api.get('/team/members').then((r) => r.data),
  invite: (data) => api.post('/team/invite', data).then((r) => r.data),
  updateRole: (id, data) => api.put(`/team/members/${id}/role`, data).then((r) => r.data),
  remove: (id) => api.delete(`/team/members/${id}`).then((r) => r.data),
  activityLog: (params) => api.get('/team/activity', { params }).then((r) => r.data),
};

// Inbox
export const inboxAPI = {
  list: (params) => api.get('/inbox', { params }).then((r) => r.data),
  getThread: (id) => api.get(`/inbox/${id}`).then((r) => r.data),
  reply: (id, data) => api.post(`/inbox/${id}/reply`, data).then((r) => r.data),
  categorize: (id, category) => api.post(`/inbox/${id}/categorize`, { category }).then((r) => r.data),
};

export default api;
