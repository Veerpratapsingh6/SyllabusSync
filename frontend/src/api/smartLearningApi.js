import { apiClient } from './client.js';

export const smartLearningApi = {
  // G1: Unified Topic Workspace (read-only, zero external API quota)
  getTopicWorkspace: (topicId) =>
    apiClient.get(`/topics/${topicId}/workspace`).then((r) => r.data),

  // G2: AI Learning Assistant
  listStudyAids: (topicId) =>
    apiClient.get(`/topics/${topicId}/study-aids`).then((r) => r.data),
  generateStudyAid: (topicId, payload) =>
    apiClient
      .post(`/topics/${topicId}/study-aids/generate`, payload, { timeout: 60000 })
      .then((r) => r.data),

  // G3: Practice & Assessment
  listPracticeQuestions: (topicId) =>
    apiClient.get(`/topics/${topicId}/practice/questions`).then((r) => r.data),
  generatePracticeQuestions: (topicId, payload) =>
    apiClient
      .post(`/topics/${topicId}/practice/generate`, payload, { timeout: 60000 })
      .then((r) => r.data),
  submitPracticeAttempt: (topicId, payload) =>
    apiClient.post(`/topics/${topicId}/practice/attempts`, payload).then((r) => r.data),
  listPracticeAttempts: (topicId) =>
    apiClient.get(`/topics/${topicId}/practice/attempts`).then((r) => r.data),

  // G6: Next Best Action Recommendations
  getNextRecommendations: (limit = 8) =>
    apiClient.get('/learning/next-recommendations', { params: { limit } }).then((r) => r.data),
};
