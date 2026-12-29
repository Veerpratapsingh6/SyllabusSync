import { apiClient } from './client.js';

export const communityApi = {
  // Reviews
  listReviews: (resourceId) =>
    apiClient.get(`/resources/${resourceId}/reviews`).then((r) => r.data),
  createReview: (resourceId, payload) =>
    apiClient.post(`/resources/${resourceId}/reviews`, payload).then((r) => r.data),
  updateReview: (reviewId, payload) =>
    apiClient.patch(`/reviews/${reviewId}`, payload).then((r) => r.data),
  deleteReview: (reviewId) => apiClient.delete(`/reviews/${reviewId}`),

  // Reports
  createReport: (resourceId, payload) =>
    apiClient.post(`/resources/${resourceId}/reports`, payload).then((r) => r.data),

  // Contributor submissions
  listMySubmissions: (status) =>
    apiClient
      .get('/submissions/me', { params: status ? { status } : {} })
      .then((r) => r.data),
  listPeerReviewQueue: (status = 'pending') =>
    apiClient.get('/submissions/queue', { params: { status } }).then((r) => r.data),
  createSubmission: (payload) => apiClient.post('/submissions', payload).then((r) => r.data),
  updateMySubmission: (id, payload) =>
    apiClient.patch(`/submissions/${id}`, payload).then((r) => r.data),
  reviewSubmission: (id, payload) =>
    apiClient.post(`/submissions/${id}/review`, payload).then((r) => r.data),

  // Notifications
  listNotifications: (params = {}) =>
    apiClient.get('/notifications', { params }).then((r) => r.data),
  markRead: (id) => apiClient.patch(`/notifications/${id}/read`, {}).then((r) => r.data),
  markAllRead: () => apiClient.post('/notifications/read-all', {}).then((r) => r.data),
};
