import { useRef, useState } from 'react';
import {
  Box,
  CircularProgress,
  Drawer,
  Typography,
  Divider,
  Alert,
} from '@mui/material';
import CloudUploadIcon from '@mui/icons-material/CloudUpload';
import DescriptionIcon from '@mui/icons-material/Description';
import type { KnowledgeBase } from '../types';

interface KnowledgeBasePanelProps {
  open: boolean;
  loading: boolean;
  error: string | null;
  data: KnowledgeBase;
  uploading: boolean;
  uploadFileName: string | null;
  onClose: () => void;
  onUpload: (file: File) => void;
}

export default function KnowledgeBasePanel({
  open,
  loading,
  error,
  data,
  uploading,
  uploadFileName,
  onClose,
  onUpload,
}: KnowledgeBasePanelProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [dragActive, setDragActive] = useState(false);

  const handleFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0];
    if (selected) void onUpload(selected);
    if (fileInputRef.current) fileInputRef.current.value = '';
        };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragActive(false);
    const dropped = e.dataTransfer.files?.[0];
    if (dropped) void onUpload(dropped);
       };

  return (
     <Drawer anchor="right" open={open} onClose={onClose} slotProps={{ paper: { sx: { width: 380, p: 2.5 } } }}>
        <input ref={fileInputRef} type="file" accept=".pdf,.md" onChange={handleFile} style={{ display: 'none' }} />
        <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
          <Typography variant="h6" sx={{ fontWeight: 600 }}>
           Knowledge Base
          </Typography>
        </Box>

        <Box
         role="button"
         tabIndex={0}
         onClick={() => fileInputRef.current?.click()}
         onKeyDown={(e) => {
           if (e.key === 'Enter' || e.key === ' ') {
             e.preventDefault();
             fileInputRef.current?.click();
             }
           }}
         onDragOver={(e) => {
           e.preventDefault();
           setDragActive(true);
          }}
         onDragLeave={(e) => {
           e.preventDefault();
           setDragActive(false);
          }}
         onDrop={handleDrop}
         aria-label="Upload a document"
         aria-disabled={uploading}
         sx={{
           display: 'flex',
           flexDirection: 'column',
           alignItems: 'center',
           justifyContent: 'center',
           gap: 1,
           py: 3,
           px: 2,
           borderRadius: 2,
           border: '1.5px dashed',
           borderColor: dragActive ? 'primary.main' : 'divider',
           bgcolor: dragActive ? 'action.hover' : 'transparent',
           cursor: uploading ? 'wait' : 'pointer',
           textAlign: 'center',
           transition: 'border-color 0.15s, background-color 0.15s',
          '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main' },
         }}
        >
          <Box
            sx={{
              width: 40,
              height: 40,
              borderRadius: '50%',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              bgcolor: draggingColor(dragActive),
              color: '#fff',
               transition: 'background-color 0.15s',
             }}
          >
            {uploading ? <CircularProgress size={20} sx={{ color: '#fff' }} /> : <CloudUploadIcon />}
          </Box>
          <Typography variant="body2" sx={{ fontWeight: 600 }}>
            {uploading
              ? `Uploading ${uploadFileName ?? 'file'}…`
              : dragActive
                ? 'Drop to upload'
                : 'Drag & drop or click to upload'}
          </Typography>
          <Typography variant="caption" color="text.secondary">
            PDF or Markdown (.pdf, .md)
          </Typography>
        </Box>

        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}>
            <CircularProgress size={28} />
          </Box>
        ) : error ? (
          <Alert severity="error" sx={{ borderRadius: 2, mt: 2 }}>
            {error}
          </Alert>
        ) : data.sources.length === 0 ? (
          <Typography variant="body2" color="text.secondary" sx={{ py: 3, textAlign: 'center' }}>
            No documents yet.
          </Typography>
        ) : (
          <>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 2, mb: 1 }}>
              {data.sourceCount} source(s) · {data.totalChunks} chunk(s)
            </Typography>
            <Divider sx={{ mb: 1 }} />
            <Box sx={{ maxHeight: '55vh', overflow: 'auto' }}>
              {data.sources.map((src) => (
                <Box
                 key={src.source}
                 sx={{
                   display: 'flex',
                   alignItems: 'center',
                   gap: 1.5,
                   py: 1,
                   borderBottom: '1px solid',
                   borderColor: 'divider',
                  }}
                >
                  <DescriptionIcon
                   fontSize="small"
                   sx={{ flexShrink: 0, color: 'text.secondary' }}
                  />
                  <Typography variant="body2" noWrap sx={{ flex: 1 }}>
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

function draggingColor(active: boolean): string {
  return active ? '#42a5f5' : 'rgba(255,255,255,0.16)';
}
