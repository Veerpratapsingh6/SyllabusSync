import { apiClient } from './client.js';

export const resourceApi = {
  listResources: (params = {}) => apiClient.get('/resources', { params }).then((r) => r.data),
  getResource: (id) => apiClient.get(`/resources/${id}`).then((r) => r.data),
  discover: (payload) => apiClient.post('/resources/discover', payload).then((r) => r.data),
  listTopicResources: (topicId) =>
    apiClient.get(`/topics/${topicId}/resources`).then((r) => r.data),
  listBookmarks: () => apiClient.get('/bookmarks').then((r) => r.data),
  addBookmark: (payload) => apiClient.post('/bookmarks', payload).then((r) => r.data),
  removeBookmark: (bookmarkId) => apiClient.delete(`/bookmarks/${bookmarkId}`),

  getSubjectBooks: (subjectId) =>
    apiClient.get(`/subjects/${subjectId}/books`).then((r) => r.data),
  refreshSubjectBooks: (subjectId, maxResults = 6) =>
    apiClient
      .post(`/subjects/${subjectId}/books/refresh`, {}, { params: { max_results: maxResults } })
      .then((r) => r.data),
  searchBooks: (q, maxResults = 10) =>
    apiClient.get('/books/search', { params: { q, max_results: maxResults } }).then((r) => r.data),
  enrichBook: (resourceId) => apiClient.post(`/books/${resourceId}/enrich`, {}).then((r) => r.data),

  importNptelCsv: (file) => {
    const form = new FormData();
    form.append('file', file);
    return apiClient
      .post('/admin/catalog/import-nptel', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      .then((r) => r.data);
  },
};
