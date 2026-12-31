import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, FileUp, Trash2, UploadCloud } from 'lucide-react';
import { syllabusApi } from '../api/syllabusApi.js';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';
import { ConfirmDialog } from '../components/ui/Modal.jsx';

const MAX_BYTES = 15 * 1024 * 1024;

function statusVariant(status) {
  if (status === 'confirmed') return 'lime';
  if (status === 'needs_review') return 'violet';
  if (status === 'failed') return 'danger';
  return 'dashed';
}

export function SyllabusSelectionUploadPage() {
  const toast = useToast();
  const navigate = useNavigate();
  const inputRef = useRef(null);

  const [uploads, setUploads] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selectedFile, setSelectedFile] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const [deleteTarget, setDeleteTarget] = useState(null);

  const loadUploads = useCallback(async () => {
    try {
      const data = await syllabusApi.listUploads();
      setUploads(data);
    } catch (err) {
      setError(err.message || 'Could not load your syllabus uploads.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadUploads();
  }, [loadUploads]);

  function pickFile(file) {
    setError('');
    if (!file) return;
    if (file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf')) {
      setError('Please select a PDF file (.pdf).');
      return;
    }
    if (file.size <= 0 || file.size > MAX_BYTES) {
      setError('PDF file size must be between 1 byte and 15 MB.');
      return;
    }
    setSelectedFile(file);
  }

  async function handleUpload() {
    if (!selectedFile) return;
    setUploading(true);
    setProgress(0);
    setError('');
    try {
      const init = await syllabusApi.initiateUpload({
        original_filename: selectedFile.name,
        declared_mime_type: 'application/pdf',
        file_size_bytes: selectedFile.size,
      });

      let targetUploadId = init.upload_id;
      if (init.storage_mode === 'r2' && init.presigned_put_url) {
        await syllabusApi.uploadToPresignedUrl(
          init.presigned_put_url,
          selectedFile,
          init.required_headers,
          setProgress
        );
        await syllabusApi.completeUpload(init.upload_id);
      } else {
        // Local dev fallback when R2 credentials are not yet configured: reuse initiated row
        const res = await syllabusApi.directUpload(selectedFile, setProgress, init.upload_id);
        targetUploadId = res.upload_id;
      }

      toast.success('PDF uploaded securely and queued for analysis.');
      setSelectedFile(null);
      setProgress(0);
      navigate(`/syllabi/analysis/${targetUploadId}`);
    } catch (err) {
      setError(err.message || 'Upload failed. Please try again.');
    } finally {
      setUploading(false);
    }
  }

  async function handleConfirmDelete() {
    if (!deleteTarget) return;
    try {
      await syllabusApi.deleteUpload(deleteTarget.id);
      toast.info('Draft upload removed.');
      setDeleteTarget(null);
      await loadUploads();
    } catch (err) {
      toast.error(err.message || 'Could not delete upload.');
    }
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-10 sm:px-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-medium uppercase tracking-[0.16em] text-[#666666]">
              Syllabus Upload
            </p>
            <h1 className="mt-1 font-display text-2xl font-bold tracking-tight text-[#111111] sm:text-3xl">
              Upload Your Syllabus
            </h1>
            <p className="mt-1 text-sm text-[#666666]">
              Upload a digital or scanned PDF (English / Hindi, up to 15 MB and 50 pages) to
              extract subjects, units, and topics automatically.
            </p>
          </div>
        </div>

        <Alert variant="info">
          Privacy notice: Uploaded PDFs are checked for safety and stored privately. Avoid
          uploading documents containing personal contact details or sensitive IDs.
        </Alert>

        <Card>
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              pickFile(e.dataTransfer.files?.[0]);
            }}
            className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-12 text-center transition-all ${
              dragging
                ? 'border-black bg-[#F5F5F5]'
                : 'border-line-strong bg-[#F7F7F7] hover:border-[#999999]'
            }`}
          >
            <span className="flex h-14 w-14 items-center justify-center rounded-2xl border border-line bg-[#F5F5F5] text-[#444444]">
              <UploadCloud className="h-7 w-7" aria-hidden="true" />
            </span>
            <p className="mt-4 text-sm font-semibold text-[#111111]">
              {selectedFile ? selectedFile.name : 'Drag & drop your syllabus PDF here'}
            </p>
            <p className="mt-1 text-xs text-muted">
              {selectedFile
                ? `${(selectedFile.size / (1024 * 1024)).toFixed(2)} MB • PDF`
                : 'PDF only • Max 15 MB • Max 50 pages • OCR fallback (English + Hindi)'}
            </p>
            <input
              ref={inputRef}
              type="file"
              accept="application/pdf,.pdf"
              className="sr-only"
              onChange={(e) => pickFile(e.target.files?.[0])}
            />
            <div className="mt-6 flex flex-wrap justify-center gap-3">
              <Button variant="outline" size="sm" onClick={() => inputRef.current?.click()}>
                <FileUp className="h-4 w-4" aria-hidden="true" />
                Choose PDF
              </Button>
              {selectedFile && (
                <Button variant="lime" size="sm" loading={uploading} onClick={handleUpload}>
                  Upload &amp; Analyse
                </Button>
              )}
            </div>
          </div>

          {uploading && (
            <div className="mt-5 space-y-1.5">
              <div className="flex justify-between text-xs text-muted">
                <span>Uploading securely...</span>
                <span className="font-semibold text-[#111111]">{progress}%</span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-[#E5E5E5]">
                <div
                  className="h-full rounded-full bg-black transition-all"
                  style={{ width: `${progress}%` }}
                />
              </div>
            </div>
          )}

          {error && (
            <Alert variant="error" className="mt-4">
              {error}
            </Alert>
          )}
        </Card>

        <Card className="overflow-hidden p-0">
          <div className="border-b border-[#E5E5E5] px-5 py-4">
            <h2 className="font-display text-base font-bold text-[#111111]">
              Your Uploaded Syllabus
            </h2>
          </div>
          {loading ? (
            <div className="space-y-3 p-5">
              <Skeleton className="h-12" />
              <Skeleton className="h-12" />
            </div>
          ) : uploads.length === 0 ? (
            <p className="px-5 py-6 text-sm text-muted">
              You have not uploaded any syllabus PDFs yet.
            </p>
          ) : (
            <div className="divide-y divide-line">
              {uploads.map((item) => (
                <div
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-4 px-5 py-4 transition-colors hover:bg-[#F7F7F7]"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-[#111111]">
                      {item.original_filename}
                    </p>
                    <p className="mt-0.5 text-xs text-muted">
                      {(item.file_size_bytes / 1024).toFixed(1)} KB
                      {item.page_count ? ` • ${item.page_count} pages` : ''}
                      {item.used_ocr ? ' • OCR used' : ''}
                      {item.detected_language !== 'unknown' ? ` • ${item.detected_language}` : ''}
                    </p>
                  </div>
                  <div className="flex items-center gap-2.5">
                    <Badge variant={statusVariant(item.status)}>
                      {item.status.replace('_', ' ')}
                    </Badge>
                    <Link
                      to={
                        item.status === 'confirmed'
                          ? `/syllabi/analysis/${item.id}#subject-selection`
                          : `/syllabi/analysis/${item.id}`
                      }
                    >
                      <Button variant={item.status === 'confirmed' ? 'lime' : 'outline'} size="sm">
                        {item.status === 'confirmed' ? 'Select Subjects' : 'Open'}
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </Button>
                    </Link>
                    {item.status !== 'confirmed' && (
                      <Button
                        variant="ghost"
                        size="sm"
                        aria-label={`Delete ${item.original_filename}`}
                        onClick={() => setDeleteTarget(item)}
                      >
                        <Trash2 className="h-4 w-4 text-muted hover:text-[#111111]" />
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        <ConfirmDialog
          open={Boolean(deleteTarget)}
          onClose={() => setDeleteTarget(null)}
          onConfirm={handleConfirmDelete}
          title="Delete Draft Upload"
          description={`Remove "${deleteTarget?.original_filename}" and its extraction history? Confirmed syllabus versions cannot be deleted.`}
          confirmLabel="Delete Draft"
        />
      </div>
    </PublicLayout>
  );
}
