import { apiRequest, downloadAuthenticatedFile } from './apiClient';

export const authApi = {
  login: (email, password) =>
    apiRequest('/auth/login', { method: 'POST', body: { email, password }, auth: false }),
  me: () => apiRequest('/auth/me'),
};

export const healthApi = {
  check: () => apiRequest('/health', { auth: false }),
};

export const dashboardApi = {
  getSummary: (params) => apiRequest('/dashboard/summary', { params }),
};

export const pricesApi = {
  list: (params) => apiRequest('/prices', { params }),
  history: (params) => apiRequest('/prices/history', { params }),
};

export const phonesApi = {
  list: (params) => apiRequest('/phones', { params }),
  create: (body) => apiRequest('/phones', { method: 'POST', body }),
  update: (id, body) => apiRequest(`/phones/${id}`, { method: 'PATCH', body }),
};

export const competitorsApi = {
  list: (params) => apiRequest('/competitors', { params }),
  create: (body) => apiRequest('/competitors', { method: 'POST', body }),
  update: (id, body) => apiRequest(`/competitors/${id}`, { method: 'PATCH', body }),
};

export const crawlerApi = {
  status: (params) => apiRequest('/crawler/status', { params }),
  progress: (params) => apiRequest('/crawler/progress', { params }),
  jobProgress: (jobId) => apiRequest(`/crawler/jobs/${jobId}`),
  logs: (params) => apiRequest('/crawler/logs', { params }),
  run: (body) => apiRequest('/crawler/run', { method: 'POST', body }),
  pause: (body) => apiRequest('/crawler/pause', { method: 'POST', body }),
  resume: (body) => apiRequest('/crawler/resume', { method: 'POST', body }),
  cancel: (body) => apiRequest('/crawler/cancel', { method: 'POST', body }),
};

export const exportApi = {
  downloadExcel: (params) =>
    downloadAuthenticatedFile(
      '/export/excel',
      params,
      `sellit-competitor-prices-${new Date().toISOString().slice(0, 10)}.xlsx`
    ),
  downloadCsv: (params) =>
    downloadAuthenticatedFile(
      '/export/csv',
      params,
      `sellit-competitor-prices-${new Date().toISOString().slice(0, 10)}.csv`
    ),
};
