import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from 'react';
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
  const openSpaceRef = useRef<number | null>(null);

  const fetchList = useCallback(async (spaceId: number | null) => {
    if (spaceId == null) return;
    setLoading(true);
    setError(null);
    try {
      const response = await fetch(
          `${API_BASE}/skills?space_id=${encodeURIComponent(spaceId)}`,
         );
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
    if (open) void fetchList(openSpaceRef.current);
   }, [open, fetchList]);

  const openDrawer = useCallback((spaceId: number | null) => {
    openSpaceRef.current = spaceId;
    setViewing(null);
    setOpen(true);
   }, []);
  const closeDrawer = useCallback(() => setOpen(false), []);
  const clearViewing = useCallback(() => setViewing(null), []);
  const refresh = async (spaceId: number | null) => {
    await fetchList(spaceId);
    };

  const viewSkill = useCallback(async (name: string, spaceId: number | null) => {
    if (spaceId == null) return;
    setViewingLoading(true);
    setError(null);
    try {
      const response = await fetch(
          `${API_BASE}/skills/${encodeURIComponent(name)}?space_id=${encodeURIComponent(
                 spaceId,
             )}`,
         );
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
    async (payload: SkillCreate, spaceId: number | null): Promise<boolean> => {
      if (spaceId == null) return false;
      setSubmitting(true);
      setError(null);
      try {
        const response = await fetch(
            `${API_BASE}/skills?space_id=${encodeURIComponent(spaceId)}`,
            {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
             },
           );
        const result = await response.json();
        if (!response.ok) {
          throw new Error(result.detail || 'Failed to save skill.');
         }
        openSpaceRef.current = spaceId;
        void fetchList(spaceId);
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
    refresh,
    setError,
    };
}
