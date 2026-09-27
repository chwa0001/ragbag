import { useCallback, useEffect, useRef, useState } from 'react';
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
  const openSpaceRef = useRef<number | null>(null);

  const fetchKb = useCallback(async (spaceId: number | null) => {
    if (spaceId == null) return;
    setLoading(true);
    setError(null);
    try {
      const response = await fetch(
         `${API_BASE}/knowledge-base?space_id=${encodeURIComponent(spaceId)}`,
        );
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

  const openDrawer = useCallback((spaceId: number | null) => {
    openSpaceRef.current = spaceId;
    setOpen(true);
   }, []);
  const closeDrawer = useCallback(() => setOpen(false), []);
  const refresh = async (spaceId: number | null) => {
    await fetchKb(spaceId);
   };

  useEffect(() => {
    if (open) void fetchKb(openSpaceRef.current);
   }, [open, fetchKb]);

  const upload = useCallback(
    async (file: File, spaceId: number | null): Promise<UploadResult> => {
      const allowed = ['.pdf', '.md'];
      const ext = '.' + file.name.toLowerCase().split('.').pop();
      if (!allowed.includes(ext)) {
        setError('Only PDF and Markdown files are supported.');
        return { ok: false };
         }
      if (spaceId == null) {
        setError('Select a space before uploading a document.');
        return { ok: false };
         }

      setUploadFileName(file.name);
      setUploading(true);
      setError(null);

      const form = new FormData();
      form.append('file', file);
      form.append('space_id', String(spaceId));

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

        void fetchKb(spaceId);
        openSpaceRef.current = spaceId;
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
    refresh,
    setError,
    };
}
