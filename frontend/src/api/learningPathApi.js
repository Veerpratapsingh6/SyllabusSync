import { apiClient } from './client.js';

export const learningPathApi = {
  generate: (payload) =>
    apiClient.post('/learning-paths/generate', payload).then((r) => r.data),
  listRuns: () => apiClient.get('/learning-paths/runs').then((r) => r.data),
  getRun: (runId) => apiClient.get(`/learning-paths/runs/${runId}`).then((r) => r.data),
  retrySubject: (runId, subjectId) =>
    apiClient
      .post(`/learning-paths/runs/${runId}/subjects/${subjectId}/retry`, {})
      .then((r) => r.data),
  getSubjectLearningPath: (subjectId, preferredLanguage = null) =>
    apiClient
      .get(`/learning-paths/subjects/${subjectId}`, {
        params: preferredLanguage ? { preferred_language: preferredLanguage } : {},
      })
      .then((r) => r.data),
  selectPrimaryPlaylist: (subjectId, payload) =>
    apiClient
      .post(`/learning-paths/subjects/${subjectId}/primary-playlist`, payload)
      .then((r) => r.data),
};
