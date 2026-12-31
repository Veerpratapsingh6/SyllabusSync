import { apiClient } from './client.js';

export const adminApi = {
  listUsers: (params = {}) => apiClient.get('/admin/users', { params }).then((r) => r.data),
  updateUserRole: (id, payload) =>
    apiClient.patch(`/admin/users/${id}/role`, payload).then((r) => r.data),
};
