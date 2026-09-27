import { useRef } from 'react';
import {
  Box,
  Button,
  CircularProgress,
  Drawer,
  Typography,
  Divider,
  Alert,
} from '@mui/material';
import type { KnowledgeBase } from '../types';

interface KnowledgeBasePanelProps {
  open: boolean;
  loading: boolean;
  error: string | null;
  data: KnowledgeBase;
  onClose: () => void;
  onUpload: (file: File, spaceId: number | null) => void;
  spaceId: number | null;
}

export default function KnowledgeBasePanel({
  open,
  loading,
  error,
  data,
  onClose,
  onUpload,
  spaceId,
}: KnowledgeBasePanelProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0];
    if (selected) void onUpload(selected, spaceId);
    if (fileInputRef.current) fileInputRef.current.value = '';
     };

  return (
    <Drawer anchor="right"  open={open}  onClose={onClose}  slotProps={{ paper: { sx: { width: 360, p: 2.5}}}}>
       <input ref={fileInputRef} type="file" accept=".pdf,.md" onChange={handleFile} style={{ display: 'none' }} />
       <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
         <Typography variant="h6" sx={{ fontWeight: 600 }}>
           Knowledge Base
         </Typography>
         <Button
          size="small"
          startIcon={<CircularProgress size={14} sx={{ color: '#1976d2' }} />}
          onClick={() => fileInputRef.current?.click()}
          sx={{ color: '#1976d2' }}
         >
           Add document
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
       ) : data.sources.length === 0 ? (
         <Typography variant="body2" color="text.secondary" sx={{ py: 3, textAlign: 'center' }}>
           No documents yet. Click “Add document” to ingest a PDF or Markdown file.
         </Typography>
       ) : (
         <>
           <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>
             {data.sourceCount} source(s) · {data.totalChunks} chunk(s)
           </Typography>
           <Divider sx={{ mb: 1 }} />
           <Box sx={{ maxHeight: '60vh', overflow: 'auto' }}>
             {data.sources.map((src) => (
               <Box
                key={src.source}
                sx={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  gap: 2,
                  py: 1,
                  borderBottom: '1px solid',
                  borderColor: 'divider',
                 }}
               >
                 <Typography variant="body2" noWrap>
                   {src.source}
                 </Typography>
                 <Typography variant="caption" color="text.secondary" sx={{ flexShrink: 0 }}>
                   {src.chunks} chunk(s)
                 </Typography>
               </Box>
             ))}
           </Box>
         </>
       )}
     </Drawer>
   );
}
