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
   TextField,
   Typography,
 } from '@mui/material';
import type { Space } from '../types';

interface SpaceSelectorProps {
   spaces: Space[];
   selectedId: number | null;
   loading: boolean;
   submitting: boolean;
   onSelect: (id: number) => void;
   onCreate: (name: string, description: string | null) => Promise<Space | null>;
 }

export default function SpaceSelector({
   spaces,
   selectedId,
   loading,
   submitting,
   onSelect,
   onCreate,
 }: SpaceSelectorProps) {
   const [open, setOpen] = useState(false);
   const [name, setName] = useState('');
   const [description, setDescription] = useState('');

   const selected = spaces.find((s) => s.id === selectedId) ?? null;
   const label = loading
     ? 'Loading spaces…'
     : selected
       ? selected.name
       : spaces.length === 0
         ? 'Create a space'
         : 'Select a space';

   const openDialog = () => {
     setOpen(true);
     setName('');
     setDescription('');
    };

   const handleCreate = async () => {
     const created = await onCreate(name.trim(), description.trim() || null);
     if (created) {
       setOpen(false);
       setName('');
       setDescription('');
       onSelect(created.id);
      }
    };

   return (
     <>
        <Button
          variant="outlined"
          size="small"
          onClick={openDialog}
          disabled={loading}
          sx={{ borderRadius: 3, color: 'text.primary', minWidth: 140 }}
        >
          <span style={{ verticalAlign: 'middle' }}>{label}</span>
        </Button>

       <Dialog
         open={open}
         onClose={() => setOpen(false)}
         slotProps={{ paper: { sx: { width: 420, maxWidth: '100%', p: 2.5 } } }}
       >
         <DialogTitle sx={{ fontWeight: 600 }}>Select a space</DialogTitle>
         <DialogContent sx={{ mt: 1 }}>
           <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>
             A space holds your documents and skills.
           </Typography>
           <Box sx={{ maxHeight: '40vh', overflow: 'auto' }}>
             {spaces.map((space) => (
               <Box
                 key={space.id}
                 onClick={() => {
                   onSelect(space.id);
                   setOpen(false);
                 }}
                 sx={{
                   py: 1,
                   px: 1,
                   borderRadius: 1,
                   cursor: 'pointer',
                   borderBottom: '1px solid',
                   borderColor: 'divider',
                   '&:hover': { bgcolor: 'action.hover' },
                   ...(space.id === selectedId ? { bgcolor: 'action.selected' } : null),
                 }}
               >
                 <Typography variant="body2" sx={{ fontWeight: 600 }} noWrap>
                   {space.name}
                 </Typography>
                 {space.description ? (
                   <Typography variant="caption" color="text.secondary" noWrap>
                     {space.description}
                   </Typography>
                 ) : null}
               </Box>
             ))}
           </Box>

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
               onChange={(e) => setName(e.target.value)}
               fullWidth
             />
             <TextField
               label="Description (optional)"
               size="small"
               placeholder="What this space is for"
               value={description}
               onChange={(e) => setDescription(e.target.value)}
               fullWidth
             />
             <DialogActions sx={{ px: 0, pt: 1 }}>
               <Button onClick={() => setOpen(false)}>Cancel</Button>
               <Button
                 variant="contained"
                 onClick={handleCreate}
                 disabled={submitting || !name.trim()}
                 startIcon={
                   submitting ? <CircularProgress size={14} sx={{ color: '#fff' }} /> : undefined
                 }
                 sx={{ bgcolor: '#1976d2', '&:hover': { bgcolor: '#1565c0' } }}
               >
                 {submitting ? 'Creating…' : 'Create space'}
               </Button>
             </DialogActions>
           </Box>
         </DialogContent>
        </Dialog>
      </>
    );
 }

