import { apiClient } from './client.js';

export const adminApi = {
  getStats: () => apiClient.get('/admin/stats').then((r) => r.data),
  listActivityLogs: (params = {}) =>
    apiClient.get('/admin/activity-logs', { params }).then((r) => r.data),

  listUniversities: (params = {}) =>
    apiClient.get('/admin/universities', { params }).then((r) => r.data),
  createUniversity: (payload) => apiClient.post('/admin/universities', payload).then((r) => r.data),
  updateUniversity: (id, payload) =>
    apiClient.patch(`/admin/universities/${id}`, payload).then((r) => r.data),
  archiveUniversity: (id) =>
    apiClient.post(`/admin/universities/${id}/archive`, {}).then((r) => r.data),
  restoreUniversity: (id) =>
    apiClient.post(`/admin/universities/${id}/restore`, {}).then((r) => r.data),

  listProgrammes: (params = {}) =>
    apiClient.get('/admin/programmes', { params }).then((r) => r.data),
  createProgramme: (payload) => apiClient.post('/admin/programmes', payload).then((r) => r.data),
  archiveProgramme: (id) =>
    apiClient.post(`/admin/programmes/${id}/archive`, {}).then((r) => r.data),

  listDepartments: (params = {}) =>
    apiClient.get('/admin/departments', { params }).then((r) => r.data),
  createDepartment: (payload) => apiClient.post('/admin/departments', payload).then((r) => r.data),
  archiveDepartment: (id) =>
    apiClient.post(`/admin/departments/${id}/archive`, {}).then((r) => r.data),

  listRegulations: (params = {}) =>
    apiClient.get('/admin/academic-regulations', { params }).then((r) => r.data),
  createRegulation: (payload) =>
    apiClient.post('/admin/academic-regulations', payload).then((r) => r.data),
  archiveRegulation: (id) =>
    apiClient.post(`/admin/academic-regulations/${id}/archive`, {}).then((r) => r.data),

  listSyllabusVersions: (params = {}) =>
    apiClient.get('/admin/syllabus-versions', { params }).then((r) => r.data),
  createSyllabusVersion: (payload) =>
    apiClient.post('/admin/syllabus-versions', payload).then((r) => r.data),
  approveSyllabusVersion: (id, payload = { supersede_previous: true }) =>
    apiClient.post(`/admin/syllabus-versions/${id}/approve`, payload).then((r) => r.data),
  rejectSyllabusVersion: (id) =>
    apiClient.post(`/admin/syllabus-versions/${id}/reject`, {}).then((r) => r.data),
  cloneSyllabusRevision: (id, payload) =>
    apiClient.post(`/admin/syllabus-versions/${id}/new-revision`, payload).then((r) => r.data),
  archiveSyllabusVersion: (id) =>
    apiClient.post(`/admin/syllabus-versions/${id}/archive`, {}).then((r) => r.data),

  createSemester: (payload) => apiClient.post('/admin/semesters', payload).then((r) => r.data),
  createSubject: (payload) => apiClient.post('/admin/subjects', payload).then((r) => r.data),
  createUnit: (payload) => apiClient.post('/admin/units', payload).then((r) => r.data),
  createTopic: (payload) => apiClient.post('/admin/topics', payload).then((r) => r.data),
  createSubtopic: (payload) => apiClient.post('/admin/subtopics', payload).then((r) => r.data),

  // Phase 9: Community moderation & users
  listReviews: (params = {}) => apiClient.get('/admin/reviews', { params }).then((r) => r.data),
  moderateReview: (id, payload) =>
    apiClient.patch(`/admin/reviews/${id}/moderate`, payload).then((r) => r.data),
  listReports: (params = {}) => apiClient.get('/admin/reports', { params }).then((r) => r.data),
  resolveReport: (id, payload) =>
    apiClient.patch(`/admin/reports/${id}`, payload).then((r) => r.data),
  listSubmissions: (params = {}) =>
    apiClient.get('/admin/submissions', { params }).then((r) => r.data),
  reviewSubmission: (id, payload) =>
    apiClient.patch(`/admin/submissions/${id}/review`, payload).then((r) => r.data),
  listUsers: (params = {}) => apiClient.get('/admin/users', { params }).then((r) => r.data),
  updateUserRole: (id, payload) =>
    apiClient.patch(`/admin/users/${id}/role`, payload).then((r) => r.data),
};
