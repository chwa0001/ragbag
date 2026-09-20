import { useCallback, useEffect, useState } from 'react';
import {
  API_BASE,
  type SkillCreate,
  type SkillDetail,
  type SkillSummary,
} from '../types';

const EMPTY_SKILLS: SkillSummary[] = [];

export function useSkills() {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [skills, setSkills] = useState<SkillSummary[]>(EMPTY_SKILLS);
  const [submitting, setSubmitting] = useState(false);
  const [viewing, setViewing] = useState<SkillDetail | null>(null);
  const [viewingLoading, setViewingLoading] = useState(false);

  const fetchList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/skills`);
      const respData = await response.json();
      if (!response.ok) throw new Error(respData.detail || 'Failed to load skills.');
      setSkills(Array.isArray(respData.skills) ? respData.skills : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open) void fetchList();
  }, [open, fetchList]);

  const openDrawer = useCallback(() => {
    setViewing(null);
    setOpen(true);
  }, []);
  const closeDrawer = useCallback(() => setOpen(false), []);
  const clearViewing = useCallback(() => setViewing(null), []);

  const viewSkill = useCallback(async (name: string) => {
    setViewingLoading(true);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/skills/${encodeURIComponent(name)}`);
      const respData = await response.json();
      if (!response.ok) throw new Error(respData.detail || 'Skill not found.');
      setViewing(respData as SkillDetail);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
    } finally {
      setViewingLoading(false);
    }
  }, []);

  const addSkill = useCallback(
    async (payload: SkillCreate): Promise<boolean> => {
      setSubmitting(true);
      setError(null);
      try {
        const response = await fetch(`${API_BASE}/skills`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const result = await response.json();
        if (!response.ok) {
          throw new Error(result.detail || 'Failed to save skill.');
        }
        void fetchList();
        return true;
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Unknown error');
        return false;
      } finally {
        setSubmitting(false);
      }
    },
    [fetchList],
  );

  return {
    open,
    loading,
    error,
    skills,
    submitting,
    viewing,
    viewingLoading,
    openDrawer,
    closeDrawer,
    clearViewing,
    viewSkill,
    addSkill,
    setError,
  };
}
