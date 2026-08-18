import { useCallback, useEffect, useState } from 'react';
import { API_BASE, type KnowledgeBase } from '../types';

const EMPTY_KB: KnowledgeBase = { totalChunks: 0, sourceCount: 0, sources: [] };

export interface UploadResult {
  ok: boolean;
  fileName?: string;
  documentsLoaded?: number;
  chunksCreated?: number;
}

export function useKnowledgeBase() {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<KnowledgeBase>(EMPTY_KB);
  const [uploadFileName, setUploadFileName] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  const fetchKb = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/knowledge-base`);
      const respData = await response.json();
      if (!response.ok) throw new Error(respData.detail || 'Failed to load the knowledge base.');
      setData({
        totalChunks: respData.total_chunks ?? 0,
        sourceCount: respData.source_count ?? 0,
        sources: Array.isArray(respData.sources) ? respData.sources : [],
       });
     } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
     } finally {
      setLoading(false);
     }
   }, []);

  useEffect(() => {
    if (open) void fetchKb();
   }, [open, fetchKb]);

  const openDrawer = useCallback(() => setOpen(true), []);
  const closeDrawer = useCallback(() => setOpen(false), []);

  const upload = useCallback(
    async (file: File): Promise<UploadResult> => {
      const allowed = ['.pdf', '.md'];
      const ext = '.' + file.name.toLowerCase().split('.').pop();
      if (!allowed.includes(ext)) {
        setError('Only PDF and Markdown files are supported.');
        return { ok: false };
       }

      setUploadFileName(file.name);
      setUploading(true);
      setError(null);

      const form = new FormData();
      form.append('file', file);

      try {
        const response = await fetch(`${API_BASE}/ingest`, {
          method: 'POST',
          body: form,
         });
        const result = await response.json();

        if (!response.ok) {
          throw new Error(result.detail || 'Upload failed');
         }
        if (result.status === 'error') {
          throw new Error(result.message || 'No documents were ingested.');
         }

        void fetchKb();
        closeDrawer();
        return {
          ok: true,
          fileName: file.name,
          documentsLoaded: result.documents_loaded,
          chunksCreated: result.chunks_created,
         };
       } catch (err) {
        setError(err instanceof Error ? err.message : 'Unknown error');
        return { ok: false };
       } finally {
        setUploading(false);
        setUploadFileName(null);
       }
     },
     [fetchKb, closeDrawer],
   );

  return {
    open,
    loading,
    error,
    data,
    uploadFileName,
    uploading,
    openDrawer,
    closeDrawer,
    upload,
    setError,
   };
}
