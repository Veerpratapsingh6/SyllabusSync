import { apiClient } from './client.js';

export const coverageApi = {
  getSubjectCoverage: (subjectId) =>
    apiClient.get(`/subjects/${subjectId}/coverage`).then((r) => r.data),
  getTopicCoverage: (topicId, includeHistory = false) =>
    apiClient
      .get(`/topics/${topicId}/coverage`, { params: { include_history: includeHistory } })
      .then((r) => r.data),
  getEmbeddingProfiles: () => apiClient.get('/coverage/profiles').then((r) => r.data),

  enqueueAnalysis: (payload) =>
    apiClient.post('/coverage/analyze', payload).then((r) => r.data),
  runSubjectAnalysisNow: (subjectId, force = false) =>
    apiClient
      .post(`/subjects/${subjectId}/coverage/analyze`, {}, { params: { force } })
      .then((r) => r.data),
  enqueueSubjectEmbeddings: (subjectId) =>
    apiClient.post(`/embeddings/subjects/${subjectId}`, {}).then((r) => r.data),
  semanticSearch: (payload) => apiClient.post('/embeddings/search', payload).then((r) => r.data),

  verifyCoverage: (evidenceId, payload) =>
    apiClient.patch(`/coverage/${evidenceId}/verify`, payload).then((r) => r.data),
  getEvidenceHistory: (evidenceId) =>
    apiClient.get(`/coverage/${evidenceId}/history`).then((r) => r.data),

  listTranscripts: (resourceId) =>
    apiClient.get(`/resources/${resourceId}/transcripts`).then((r) => r.data),
  submitTranscript: (resourceId, payload) =>
    apiClient.post(`/resources/${resourceId}/transcripts`, payload).then((r) => r.data),
  extractDescriptionChapters: (resourceId) =>
    apiClient.post(`/resources/${resourceId}/transcripts/from-description`, {}).then((r) => r.data),
  verifyTranscript: (transcriptId, payload) =>
    apiClient.post(`/transcripts/${transcriptId}/verify`, payload).then((r) => r.data),
  enqueueTranscriptEmbed: (transcriptId) =>
    apiClient.post(`/transcripts/${transcriptId}/embed`, {}).then((r) => r.data),
};
