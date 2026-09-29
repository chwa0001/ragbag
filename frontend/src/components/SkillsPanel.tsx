import { useState } from 'react';
import {
  Box,
  Button,
  CircularProgress,
  Drawer,
  Typography,
  Divider,
  Alert,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
} from '@mui/material';
import type { SkillCreate, SkillDetail, SkillSummary } from '../types';
import AutoFixHighIcon from '@mui/icons-material/AutoFixHigh';
import MarkdownView from './MarkdownView';

interface SkillsPanelProps {
  open: boolean;
  loading: boolean;
  error: string | null;
  skills: SkillSummary[];
  submitting: boolean;
  viewing: SkillDetail | null;
  viewingLoading: boolean;
  onClose: () => void;
  onView: (name: string) => void;
  onClearViewing: () => void;
  onAdd: (payload: SkillCreate) => Promise<boolean>;
}

interface FormState {
  name: string;
  description: string;
  body: string;
  license: string;
  compatibility: string;
}

const EMPTY_FORM: FormState = {
  name: '',
  description: '',
  body: '',
  license: '',
  compatibility: '',
};

export default function SkillsPanel({
  open,
  loading,
  error,
  skills,
  submitting,
  viewing,
  viewingLoading,
  onClose,
  onView,
  onClearViewing,
  onAdd,
}: SkillsPanelProps) {
  const [addOpen, setAddOpen] = useState(false);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);

  const resetForm = () => setForm(EMPTY_FORM);

  const setField = (key: keyof FormState) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((prev) => ({ ...prev, [key]: e.target.value }));

  const handleAdd = async () => {
    const payload: SkillCreate = {
      name: form.name.trim(),
      description: form.description.trim(),
      body: form.body,
      license: form.license.trim() || null,
      compatibility: form.compatibility.trim() || null,
     };
    const ok = await onAdd(payload);
    if (ok) {
      resetForm();
      setAddOpen(false);
      }
    };

  return (
    <>
     <Drawer anchor="right" open={open} onClose={onClose} slotProps={{ paper: { sx: { width: 360, p: 2.5 } } }}>
        <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
          <Typography variant="h6" sx={{ fontWeight: 600 }}>
            Agent Skills
          </Typography>
          <Button
          size="small"
          onClick={() => {
            resetForm();
            setAddOpen(true);
          }}
          sx={{ color: '#1976d2' }}
          >
            Add skill
          </Button>
        </Box>
        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}>
            <CircularProgress size={28} />
          </Box>
        ) : error ? (
          <Alert severity="error" sx={{ borderRadius: 2 }}>
            {error}
          </Alert>
        ) : skills.length === 0 ? (
          <Typography variant="body2" color="text.secondary" sx={{ py: 3, textAlign: 'center' }}>
            No skills yet. Click "Add skill" to save an Agent Skill.
          </Typography>
        ) : (
          <>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>
              {skills.length} skill(s)
            </Typography>
            <Divider sx={{ mb: 1 }} />
            <Box sx={{ maxHeight: '60vh', overflow: 'auto' }}>
              {skills.map((skill) => (
                <Box
                key={skill.name}
                sx={{
                  py: 1,
                  borderBottom: '1px solid',
                  borderColor: 'divider',
                  cursor: 'pointer',
                  '&:hover': { bgcolor: 'action.hover' },
                 }}
                  onClick={() => onView(skill.name)}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                      <AutoFixHighIcon fontSize="small" sx={{ color: 'text.secondary', flexShrink: 0 }} />
                      <Typography variant="body2" sx={{ fontWeight: 600 }} noWrap>
                        {skill.name}
                      </Typography>
                    </Box>
                    <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.25 }} noWrap>
                      {skill.description || '(no description)'}
                    </Typography>
                  </Box>
              ))}
            </Box>
          </>
        )}
      </Drawer>

     <Dialog
      open={addOpen}
      onClose={() => setAddOpen(false)}
      slotProps={{ paper: { sx: { width: 460, maxWidth: '100%', p: 2.5 } } }}
      >
        <DialogTitle sx={{ fontWeight: 600 }}>Add Agent Skill</DialogTitle>
        <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
          <TextField
          label="Name"
          size="small"
          placeholder="my-skill-name"
          value={form.name}
          onChange={setField('name')}
          fullWidth
          />
          <TextField
          label="Description"
          size="small"
          placeholder="What this skill does"
          value={form.description}
          onChange={setField('description')}
          fullWidth
          />
          <TextField
          label="Body (instructions)"
          size="small"
          multiline
          maxRows={8}
          placeholder="Markdown instructions the agent should follow..."
          value={form.body}
          onChange={setField('body')}
          fullWidth
          sx={{ '& .MuiOutlinedInput-root': { alignItems: 'flex-start' } }}
          />
          <TextField
          label="License (optional)"
          size="small"
          placeholder="MIT"
          value={form.license}
          onChange={setField('license')}
          fullWidth
          />
          <TextField
          label="Compatibility (optional)"
          size="small"
          placeholder="Runtime / platform notes"
          value={form.compatibility}
          onChange={setField('compatibility')}
          fullWidth
          />
        </DialogContent>
        <DialogActions sx={{ px: 2.5, pb: 2.5 }}>
          <Button onClick={() => setAddOpen(false)}>Cancel</Button>
          <Button
          variant="contained"
          onClick={handleAdd}
          disabled={submitting || !form.name.trim() || !form.description.trim()}
          startIcon={submitting ? <CircularProgress size={14} sx={{ color: '#fff' }} /> : undefined}
          sx={{ bgcolor: '#1976d2', '&:hover': { bgcolor: '#1565c0' } }}
          >
            {submitting ? 'Saving...' : 'Save skill'}
          </Button>
        </DialogActions>
      </Dialog>

     <Dialog
      open={!!viewing}
      onClose={onClearViewing}
      slotProps={{ paper: { sx: { width: 520, maxWidth: '100%', p: 2.5 } } }}
      >
        <DialogTitle sx={{ fontWeight: 600 }}>
          {viewing?.name}
        </DialogTitle>
        <DialogContent sx={{ mt: 1, overflow: 'auto', maxHeight: '60vh' }}>
          {viewingLoading || !viewing ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}>
              <CircularProgress size={28} />
            </Box>
          ) : (
            <>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                {viewing.description}
              </Typography>
              <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                {viewing.license ? (
                  <Typography variant="caption" color="text.secondary" sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1, px: 0.5 }}>
                    License: {viewing.license}
                  </Typography>
                ) : null}
                {viewing.compatibility ? (
                  <Typography variant="caption" color="text.secondary" sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1, px: 0.5 }}>
                    {viewing.compatibility}
                  </Typography>
                ) : null}
              </Box>
                <Divider sx={{ mb: 1 }} />
                {viewing.body.trim() ? (
                  <MarkdownView text={viewing.body} />
                ) : (
                  <Typography variant="body2" color="text.secondary" sx={{ whiteSpace: 'pre-wrap' }}>
                    (no instructions)
                  </Typography>
                )}
            </>
          )}
        </DialogContent>
        <DialogActions sx={{ px: 2.5, pb: 2.5 }}>
          <Button variant="contained" onClick={onClearViewing} sx={{ bgcolor: '#1976d2', '&:hover': { bgcolor: '#1565c0' } }}>
            Close
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
