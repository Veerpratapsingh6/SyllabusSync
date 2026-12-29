import { apiClient } from './client.js';

export const academicApi = {
  listUniversities: (params = {}) =>
    apiClient.get('/universities', { params }).then((r) => r.data),
  getUniversity: (id) => apiClient.get(`/universities/${id}`).then((r) => r.data),
  listProgrammes: (universityId) =>
    apiClient.get(`/universities/${universityId}/programmes`).then((r) => r.data),
  listDepartments: (programmeId, universityId) =>
    apiClient
      .get(`/programmes/${programmeId}/departments`, {
        params: universityId ? { university_id: universityId } : {},
      })
      .then((r) => r.data),
  listRegulations: (params = {}) =>
    apiClient.get('/academic-regulations', { params }).then((r) => r.data),
  listSyllabusVersions: (params = {}) =>
    apiClient.get('/syllabus-versions', { params }).then((r) => r.data),
  getSyllabusVersion: (versionId) =>
    apiClient.get(`/syllabus-versions/${versionId}`).then((r) => r.data),
  listSemesters: (versionId) =>
    apiClient.get(`/syllabus-versions/${versionId}/semesters`).then((r) => r.data),
  listSubjects: (semesterId) =>
    apiClient.get(`/semesters/${semesterId}/subjects`).then((r) => r.data),
  getSubject: (subjectId) => apiClient.get(`/subjects/${subjectId}`).then((r) => r.data),
  getUnit: (unitId) => apiClient.get(`/units/${unitId}`).then((r) => r.data),
  getTopic: (topicId) => apiClient.get(`/topics/${topicId}`).then((r) => r.data),
  saveAcademicProfile: (payload) =>
    apiClient.put('/users/me/academic-profile', payload).then((r) => r.data),
};
