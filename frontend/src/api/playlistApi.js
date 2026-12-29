import { apiClient } from './client.js';

export const playlistApi = {
  listPlaylists: (params = {}) => apiClient.get('/playlists', { params }).then((r) => r.data),
  getPlaylist: (resourceId) => apiClient.get(`/playlists/${resourceId}`).then((r) => r.data),
  syncPlaylist: (payload) => apiClient.post('/playlists/sync', payload).then((r) => r.data),
  attachVideo: (playlistResourceId, payload) =>
    apiClient.post(`/playlists/${playlistResourceId}/videos`, payload).then((r) => r.data),

  comparePlaylists: (payload) => apiClient.post('/playlists/compare', payload).then((r) => r.data),
  listSavedComparisons: () => apiClient.get('/comparisons').then((r) => r.data),
  saveComparison: (payload) => apiClient.post('/comparisons', payload).then((r) => r.data),
  deleteSavedComparison: (id) => apiClient.delete(`/comparisons/${id}`),

  evaluateResource: (resourceId) =>
    apiClient.get(`/resources/${resourceId}/evaluation`).then((r) => r.data),
};
