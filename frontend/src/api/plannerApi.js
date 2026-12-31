import { apiClient } from './client.js';

export const plannerApi = {
  getDashboard: () => apiClient.get('/dashboard').then((r) => r.data),

  listProgress: (params = {}) => apiClient.get('/progress', { params }).then((r) => r.data),
  upsertProgress: (payload) => apiClient.put('/progress', payload).then((r) => r.data),

  listPlans: () => apiClient.get('/study-plans').then((r) => r.data),
  generatePlan: (payload) => apiClient.post('/study-plans/generate', payload).then((r) => r.data),
  getPlan: (planId) => apiClient.get(`/study-plans/${planId}`).then((r) => r.data),
  updatePlan: (planId, payload) =>
    apiClient.patch(`/study-plans/${planId}`, payload).then((r) => r.data),
  deletePlan: (planId) => apiClient.delete(`/study-plans/${planId}`),

  listPlanTasks: (planId, params = {}) =>
    apiClient.get(`/study-plans/${planId}/tasks`, { params }).then((r) => r.data),
  createTask: (planId, payload) =>
    apiClient.post(`/study-plans/${planId}/tasks`, payload).then((r) => r.data),
  updateTask: (planId, taskId, payload) =>
    apiClient.patch(`/study-plans/${planId}/tasks/${taskId}`, payload).then((r) => r.data),
  deleteTask: (planId, taskId) => apiClient.delete(`/study-plans/${planId}/tasks/${taskId}`),
};
