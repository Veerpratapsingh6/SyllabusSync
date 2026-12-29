import { apiClient } from './client.js';

export const authApi = {
  register: (payload) => apiClient.post('/auth/register', payload).then((r) => r.data),
  login: (payload) => apiClient.post('/auth/login', payload).then((r) => r.data),
  logout: () => apiClient.post('/auth/logout', {}, { requiresCsrf: true }).then((r) => r.data),
  logoutAll: () => apiClient.post('/auth/logout-all', {}).then((r) => r.data),
  changePassword: (payload) => apiClient.post('/auth/password/change', payload).then((r) => r.data),
  forgotPassword: (payload) => apiClient.post('/auth/password/forgot', payload).then((r) => r.data),
  resetPassword: (payload) => apiClient.post('/auth/password/reset', payload).then((r) => r.data),
  verifyEmail: (payload) => apiClient.post('/auth/email/verify', payload).then((r) => r.data),
  resendVerification: () =>
    apiClient.post('/auth/email/resend-verification', {}).then((r) => r.data),
  getMe: () => apiClient.get('/users/me').then((r) => r.data),
  updateMe: (payload) => apiClient.patch('/users/me', payload).then((r) => r.data),
  exportMe: () => apiClient.get('/users/me/export').then((r) => r.data),
  deleteMe: (payload) => apiClient.delete('/users/me', { data: payload }).then((r) => r.data),
};
