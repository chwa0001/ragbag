import { useState } from 'react';
import {
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Divider,
  IconButton,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';
import DeleteIcon from '@mui/icons-material/Delete';
import BookIcon from '@mui/icons-material/Book';
import AutoFixHighIcon from '@mui/icons-material/AutoFixHigh';
import SmartToyIcon from '@mui/icons-material/SmartToy';
import FolderIcon from '@mui/icons-material/Folder';
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import type { Space } from '../types';

interface SidebarProps {
  spaces: Space[];
  selectedId: number | null;
  loading: boolean;
  submitting: boolean;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onSelect: (id: number | null) => void;
  onCreate: (name: string, description: string | null) => Promise<Space | null>;
  onDelete: (id: number) => Promise<boolean>;
  onOpenKnowledgeBase: () => void;
  onOpenSkills: () => void;
  kbCount: number;
  skillCount: number;
}

const RAIL_WIDTH = 72;
const FULL_WIDTH = 260;

export default function Sidebar({
  spaces,
  selectedId,
  loading,
  submitting,
  collapsed,
  onToggleCollapse,
  onSelect,
  onCreate,
  onDelete,
  onOpenKnowledgeBase,
  onOpenSkills,
  kbCount,
  skillCount,
}: SidebarProps) {
  const [spaceOpen, setSpaceOpen] = useState(false);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const selected = spaces.find((s) => s.id === selectedId) ?? null;

  const openSpaceDialog = () => {
    setSpaceOpen(true);
    setName('');
    setDescription('');
    setConfirmDelete(false);
  };

  const create = async () => {
    const created = await onCreate(name.trim(), description.trim() || null);
    if (created) {
      onSelect(created.id);
      setName('');
      setDescription('');
    }
  };

  const doDelete = async () => {
    if (!selected) return;
    setDeleting(true);
    const ok = await onDelete(selected.id);
    setDeleting(false);
    if (ok) setSpaceOpen(false);
  };

  const navButtonSx = (active: boolean) => ({
    display: 'flex',
    alignItems: 'center',
    justifyContent: collapsed ? 'center' : 'flex-start',
    gap: 1.5,
    width: '100%',
    textAlign: 'left',
    borderRadius: 2,
    py: 1,
    px: collapsed ? 0 : 1.5,
    bgcolor: active ? 'action.selected' : 'transparent',
    '&:hover': { bgcolor: active ? 'action.selected' : 'action.hover' },
    border: 'none',
  });

  return (
    <Box
      sx={{
        display: 'flex',
        flexDirection: 'column',
        width: collapsed ? RAIL_WIDTH : FULL_WIDTH,
        flexShrink: 0,
        borderRight: '1px solid',
        borderColor: 'divider',
        bgcolor: 'background.paper',
        p: collapsed ? 1 : 2,
        gap: 1,
        transition: 'width 0.15s ease',
      }}
    >
        <Box
         sx={{
           display: 'flex',
           flexDirection: 'column',
           alignItems: collapsed ? 'center' : 'stretch',
           gap: collapsed ? 0.5 : 0,
          }}
        >
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, width: '100%', justifyContent: collapsed ? 'center' : 'flex-start' }}>
            <Box
             sx={{
               width: 32,
               height: 32,
               borderRadius: '50%',
               display: 'flex',
               alignItems: 'center',
               justifyContent: 'center',
               bgcolor: 'primary.main',
               flexShrink: 0,
              }}
            >
              <SmartToyIcon fontSize="small" sx={{ color: '#fff' }} />
            </Box>
            {!collapsed ? (
              <Typography variant="h6" sx={{ fontWeight: 600, flex: 1 }}>
               My Assistant
              </Typography>
            ) : null}
            <IconButton
             size="small"
             onClick={onToggleCollapse}
             aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
             title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            >
              {collapsed ? <ChevronRightIcon fontSize="small" /> : <ChevronLeftIcon fontSize="small" />}
            </IconButton>
          </Box>
        </Box>

        <Divider sx={{ my: collapsed ? 1 : 1.5 }} />

        <Box sx={{ display: 'flex', flexDirection: 'column' }}>
          <Tooltip title={collapsed ? 'Knowledge base' : undefined} placement="right">
            <Button
             variant="text"
             startIcon={<BookIcon />}
             onClick={onOpenKnowledgeBase}
             disabled={selectedId == null}
             sx={navButtonSx(false)}
            >
              {collapsed ? null : 'Knowledge base'}
              {kbCount ? (collapsed ? null : ` (${kbCount})`) : null}
            </Button>
          </Tooltip>

          <Tooltip title={collapsed ? 'Skills' : undefined} placement="right">
            <Button
             variant="text"
             startIcon={<AutoFixHighIcon />}
             onClick={onOpenSkills}
             disabled={selectedId == null}
             sx={navButtonSx(false)}
            >
              {collapsed ? null : 'Skills'}
              {skillCount ? (collapsed ? null : ` (${skillCount})`) : null}
            </Button>
          </Tooltip>
        </Box>

        <Box sx={{ flex: 1 }} />

        <Divider sx={{ mb: collapsed ? 0.5 : 1 }} />

        <Tooltip
         title={collapsed ? `Space${selected ? `: ${selected.name}` : ''}` : undefined}
         placement="right"
        >
          <Box
           role="button"
           tabIndex={0}
           onClick={openSpaceDialog}
           onKeyDown={(e) => {
             if (e.key === 'Enter' || e.key === ' ') {
               e.preventDefault();
               openSpaceDialog();
              }
            }}
           aria-label="Open space selector"
           sx={{
             display: 'flex',
             flexDirection: 'column',
             textAlign: 'left',
             borderRadius: 2,
             py: 1,
             px: collapsed ? 0 : 1.5,
             gap: collapsed ? 0 : 0.5,
             cursor: 'pointer',
             bgcolor: 'transparent',
             border: 'none',
             width: '100%',
             '&:hover': { bgcolor: 'action.hover' },
            }}
          >
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, justifyContent: collapsed ? 'center' : 'flex-start' }}>
              <FolderIcon fontSize="small" />
              {collapsed ? null : (
                <Typography variant="body2" sx={{ fontWeight: 600 }}>
                 Space
                </Typography>
              )}
            </Box>
            {collapsed ? null : (
              <Typography variant="caption" color="text.secondary" noWrap sx={{ pl: 3.5 }}>
                {loading ? 'Loading…' : selected ? selected.name : 'No space selected'}
              </Typography>
            )}
          </Box>
        </Tooltip>
        {collapsed ? null : (
          <Typography variant="caption" color="text.secondary" sx={{ mt: 0.5, px: 1.5 }}>
            {spaces.length} space{spaces.length === 1 ? '' : 's'}
          </Typography>
        )}

      <SpaceDialog
        open={spaceOpen}
        spaces={spaces}
        selected={selected}
        loading={loading}
        submitting={submitting}
        deleting={deleting}
        confirmDelete={confirmDelete}
        name={name}
        description={description}
        onNameChange={setName}
        onDescriptionChange={setDescription}
        onClose={() => setSpaceOpen(false)}
        onSelect={onSelect}
        onCreate={create}
        onDelete={doDelete}
        onAskDelete={() => setConfirmDelete(true)}
        onCancelDelete={() => setConfirmDelete(false)}
      />
    </Box>
  );
}

interface SpaceDialogProps {
  open: boolean;
  spaces: Space[];
  selected: Space | null;
  loading: boolean;
  submitting: boolean;
  deleting: boolean;
  confirmDelete: boolean;
  name: string;
  description: string;
  onNameChange: (v: string) => void;
  onDescriptionChange: (v: string) => void;
  onClose: () => void;
  onSelect: (id: number | null) => void;
  onCreate: () => void;
  onDelete: () => void;
  onAskDelete: () => void;
  onCancelDelete: () => void;
}

function SpaceDialog({
  open,
  spaces,
  selected,
  loading,
  submitting,
  deleting,
  confirmDelete,
  name,
  description,
  onNameChange,
  onDescriptionChange,
  onClose,
  onSelect,
  onCreate,
  onDelete,
  onAskDelete,
  onCancelDelete,
}: SpaceDialogProps) {
  return (
    <Dialog
      open={open}
      onClose={() => !deleting && onClose()}
      slotProps={{ paper: { sx: { width: 420, maxWidth: '100%', p: 2.5 } } }}
    >
      <DialogTitle sx={{ fontWeight: 600 }}>Space</DialogTitle>
      <DialogContent sx={{ mt: 1 }}>
        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}>
            <CircularProgress size={28} />
          </Box>
        ) : (
          <>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>
              Choose a space
            </Typography>
            {[
              { id: null as number | null, name: 'No space', description: 'Start a fresh conversation with no documents or skills.' },
              ...spaces,
            ].map((opt, idx) => {
              const active = opt.id === selected?.id;
              return (
                <Box
                  key={opt.id == null ? 'none' : opt.id}
                  onClick={() => onSelect(opt.id)}
                  sx={{
                    py: 1,
                    px: 1,
                    borderRadius: 1,
                    cursor: 'pointer',
                    borderBottom: idx < spaces.length ? '1px solid' : 'none',
                    borderColor: 'divider',
                    '&:hover': { bgcolor: 'action.hover' },
                    ...(active ? { bgcolor: 'action.selected' } : null),
                  }}
                >
                  <Typography variant="body2" sx={{ fontWeight: 600 }} noWrap>
                    {opt.name}
                  </Typography>
                  {opt.description ? (
                    <Typography variant="caption" color="text.secondary" noWrap>
                      {opt.description}
                    </Typography>
                  ) : null}
                </Box>
              );
            })}

            <Divider sx={{ my: 2 }} />

            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>
              Create a new space
            </Typography>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
              <TextField
                label="Name"
                size="small"
                placeholder="e.g. ACME"
                value={name}
                onChange={(e) => onNameChange(e.target.value)}
                fullWidth
              />
              <TextField
                label="Description (optional)"
                size="small"
                placeholder="What this space is for"
                value={description}
                onChange={(e) => onDescriptionChange(e.target.value)}
                fullWidth
              />
              <DialogActions sx={{ px: 0, pt: 1 }}>
                <Button onClick={onClose}>Cancel</Button>
                <Button
                  variant="contained"
                  onClick={onCreate}
                  disabled={submitting || !name.trim()}
                  startIcon={submitting ? <CircularProgress size={14} sx={{ color: '#fff' }} /> : undefined}
                >
                  {submitting ? 'Creating…' : 'Create space'}
                </Button>
              </DialogActions>
            </Box>

            <Divider sx={{ my: 2 }} />

            {selected ? (
              <>
                <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>
                  Delete current space
                </Typography>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
                  <Typography variant="body2" sx={{ flex: 1, fontWeight: 500 }} noWrap>
                    {selected.name}
                  </Typography>
                  <Button
                    color="error"
                    size="small"
                    startIcon={<DeleteIcon fontSize="small" />}
                    onClick={onAskDelete}
                    disabled={deleting}
                  >
                    Delete
                  </Button>
                </Box>
              </>
            ) : (
              <Typography variant="caption" color="text.secondary">
                No space selected to delete.
              </Typography>
            )}

            <Dialog
              open={confirmDelete}
              onClose={() => !deleting && onCancelDelete()}
              slotProps={{ paper: { sx: { width: 360, maxWidth: '100%', p: 2.5 } } }}
            >
              <DialogTitle sx={{ fontWeight: 600 }}>Delete space?</DialogTitle>
              <DialogContent>
                <Typography variant="body2" color="text.secondary">
                  This permanently deletes <strong>{selected?.name}</strong> and all of its
                  documents and skills. This cannot be undone.
                </Typography>
              </DialogContent>
              <DialogActions sx={{ px: 2.5, pb: 2.5 }}>
                <Button onClick={onCancelDelete} disabled={deleting}>
                  Cancel
                </Button>
                <Button
                  variant="contained"
                  color="error"
                  onClick={onDelete}
                  disabled={deleting}
                  startIcon={deleting ? <CircularProgress size={14} sx={{ color: '#fff' }} /> : undefined}
                >
                  {deleting ? 'Deleting…' : 'Delete'}
                </Button>
              </DialogActions>
            </Dialog>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
