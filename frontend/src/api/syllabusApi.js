import axios from 'axios';
import { apiClient } from './client.js';

export const syllabusApi = {
  listUploads: () => apiClient.get('/syllabi/uploads').then((r) => r.data),
  getUpload: (uploadId) => apiClient.get(`/syllabi/uploads/${uploadId}`).then((r) => r.data),
  initiateUpload: (payload) =>
    apiClient.post('/syllabi/uploads/initiate', payload).then((r) => r.data),
  uploadToPresignedUrl: (url, file, headers, onProgress) =>
    axios.put(url, file, {
      headers,
      onUploadProgress: (evt) => {
        if (onProgress && evt.total) {
          onProgress(Math.round((evt.loaded * 100) / evt.total));
        }
      },
    }),
  completeUpload: (uploadId) =>
    apiClient.post(`/syllabi/uploads/${uploadId}/complete`, {}).then((r) => r.data),
  directUpload: (file, onProgress, uploadId = null) => {
    const form = new FormData();
    form.append('file', file);
    if (uploadId) {
      form.append('upload_id', uploadId);
    }
    return apiClient
      .post('/syllabi/uploads', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
        onUploadProgress: (evt) => {
          if (onProgress && evt.total) {
            onProgress(Math.round((evt.loaded * 100) / evt.total));
          }
        },
      })
      .then((r) => r.data);
  },
  analyzeUpload: (uploadId) =>
    apiClient.post(`/syllabi/uploads/${uploadId}/analyze`, {}).then((r) => r.data),
  saveDraft: (uploadId, payload) =>
    apiClient.patch(`/syllabi/uploads/${uploadId}/draft`, { payload }).then((r) => r.data),
  confirmUpload: (uploadId, body) =>
    apiClient.post(`/syllabi/uploads/${uploadId}/confirm`, body).then((r) => r.data),
  deleteUpload: (uploadId) => apiClient.delete(`/syllabi/uploads/${uploadId}`),
  getJob: (jobId) => apiClient.get(`/jobs/${jobId}`).then((r) => r.data),
  cancelJob: (jobId) => apiClient.post(`/jobs/${jobId}/cancel`, {}).then((r) => r.data),
  getSelectedSubjects: (versionId) =>
    apiClient.get(`/syllabus-versions/${versionId}/selected-subjects`).then((r) => r.data),
  updateSelectedSubjects: (versionId, payload) =>
    apiClient
      .put(`/syllabus-versions/${versionId}/selected-subjects`, payload)
      .then((r) => r.data),
};
