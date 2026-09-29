import { useCallback, useEffect, useState } from 'react';
import { API_BASE, type Space, type SpaceCreate } from '../types';

const EMPTY_SPACES: Space[] = [];

export function useSpaces() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [spaces, setSpaces] = useState<Space[]>(EMPTY_SPACES);
  const [submitting, setSubmitting] = useState(false);

  const fetchList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/spaces`);
      const respData = await response.json();
      if (!response.ok) throw new Error(respData.detail || 'Failed to load spaces.');
      setSpaces(Array.isArray(respData.spaces) ? respData.spaces : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchList();
  }, [fetchList]);

  const createSpace = useCallback(
    async (payload: SpaceCreate): Promise<Space | null> => {
      setSubmitting(true);
      setError(null);
      try {
        const response = await fetch(`${API_BASE}/spaces`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const result = await response.json();
        if (!response.ok) {
          throw new Error(result.detail || 'Failed to create space.');
        }
        await fetchList();
        return result as Space;
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Unknown error');
        return null;
      } finally {
        setSubmitting(false);
      }
    },
    [fetchList],
  );

  const deleteSpace = useCallback(
    async (id: number): Promise<boolean> => {
      try {
        const response = await fetch(`${API_BASE}/spaces/${id}`, { method: 'DELETE' });
        if (!response.ok) {
          const err = await response.json().catch(() => null);
          throw new Error(err?.detail || 'Failed to delete space.');
        }
        await fetchList();
        return true;
       } catch (err) {
        setError(err instanceof Error ? err.message : 'Unknown error');
        return false;
        }
      },
      [fetchList],
    );

  return {
    loading,
    error,
    spaces,
    submitting,
    fetchList,
    createSpace,
    deleteSpace,
    setError,
   };
}
