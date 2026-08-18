import { useEffect, useState, useRef } from 'react';
import {
  Box,
  TextField,
  Button,
  CircularProgress,
  Snackbar,
  Alert,
  Paper,
  Typography,
  Tooltip,
} from '@mui/material';
import MessageBubble from './MessageBubble';
import KnowledgeBasePanel from './KnowledgeBasePanel';
import { useChat } from '../hooks/useChat';
import { useKnowledgeBase } from '../hooks/useKnowledgeBase';
import type { Message } from '../types';

export default function Chat() {
  const [input, setInput] = useState('');
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const robotAvatarBg = {
    width: 32,
    height: 32,
    borderRadius: '50%',
    backgroundColor: '#e3f2fd',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
    } as const;

  const {
    messages,
    loading,
    error: chatError,
    sendMessage,
    addMessage,
    clearError,
  } = useChat();

  const kb = useKnowledgeBase();

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const handleUpload = (file: File) =>
    kb.upload(file).then((result) => {
      if (result.ok) {
        addMessage({
          role: 'assistant',
          content:
           `Uploaded "${result.fileName}" and ingested it into the knowledge base ` +
           `(documents: ${result.documentsLoaded}, chunks: ${result.chunksCreated}).`,
          });
        }
      });

  const error = chatError || kb.error;
  const clearErrorAll = () => {
    clearError();
    kb.setError(null);
    };

  return (
     <Box sx={{ height: '100vh', display: 'flex', flexDirection: 'column', bgcolor: '#f5f5f5' }}>
        <Paper elevation={0} sx={{ px: 3, py: 2, marginBottom: 1 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <Typography variant="h6" sx={{ fontWeight: 600 }}>
              Scan2Plan Assistant
            </Typography>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Tooltip title="Upload a PDF or Markdown document to the knowledge base">
                <span>
                  <Button
                   variant="outlined"
                   size="small"
                   disabled={kb.uploading}
                   onClick={kb.openDrawer}
                   startIcon={
                     kb.uploading ? (
                       <CircularProgress size={14} sx={{ color: '#fff' }} />
                     ) : (
                       <svg width={18} height={18} fill="#1976d2" viewBox="0 0 24 24">
                         <path d="M19 13v6H5v-6H3v6c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2v-6h-2zM11 3.83l5.49 5.49c.78.78.2 2.05-.88 2.05H7.39c-1.08 0-1.65-1.27-.88-2.05L11 3.83z" />
                       </svg>
                     )
                   }
                   sx={{ borderRadius: 3, color: 'text.primary' }}
                 >
                   {kb.uploadFileName ? `Uploading ${kb.uploadFileName}...` : 'Upload'}
                 </Button>
                </span>
              </Tooltip>
            </Box>
          </Box>
        </Paper>

        <Box sx={{ flex: 1, overflow: 'auto', px: 2, pb: 2 }}>
          {messages.length === 0 && (
            <Box sx={{ display: 'flex', justifyContent: 'center', mt: 8 }}>
              <Typography variant="body1" color="text.secondary">
                Ask me anything about your documents
              </Typography>
            </Box>
        )}
          {messages.map((msg: Message, i) => (
            <MessageBubble key={i} message={msg} />
          ))}
          {loading && (
            <Box sx={{ display: 'flex', justifyContent: 'flex-start', mb: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'flex-start', maxWidth: '80%' }}>
                  <div style={robotAvatarBg}>
                    <svg width={18} height={18} viewBox="0 0 24 24" fill="#1976d2">
                    <path d="M12 2a2 2 0 0 1 2 2c0 .74-.4 1.39-1 1.73V7h3a4 4 0 0 1 4 4v2a2 2 0 0 1-2 2h-1v2h2a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2h2v-2H8a2 2 0 0 1-2-2v-2a4 4 0 0 1 4-4h3V5.73A2 2 0 0 1 12 2zm-4 10a1 1 0 1 0 0 2 1 1 0 0 0 0-2zm8 0a1 1 0 1 0 0 2 1 1 0 0 0 0-2z" />
                  </svg>
                </div>
                <Paper elevation={0} sx={{ p: 2, borderRadius: 2, bgcolor: '#fff' }}>
                  <CircularProgress size={20} />
                </Paper>
              </Box>
            </Box>
          )}
          <div ref={messagesEndRef} />
        </Box>

        <Paper elevation={0} sx={{ px: 2, py: 1, borderTop: '1px solid', borderColor: 'divider' }}>
          <Box sx={{ display: 'flex', gap: 1 }}>
            <TextField
             fullWidth
             multiline
             maxRows={4}
             placeholder="Type your question..."
             value={input}
             onChange={(e) => setInput(e.target.value)}
             onKeyDown={(e) => {
               if (e.key === 'Enter' && !e.shiftKey) {
                 e.preventDefault();
                 void sendMessage(input);
                 setInput('');
               }
             }}
             disabled={loading || kb.uploading}
             sx={{ '& .MuiInputBase-root': { borderRadius: 3, bgcolor: '#fff' } }}
            />
            <Button
             variant="contained"
             onClick={() => {
               void sendMessage(input);
               setInput('');
             }}
             disabled={loading || kb.uploading || !input.trim()}
             sx={{
               borderRadius: 3,
               minWidth: 48,
               bgcolor: '#1976d2',
               '&:hover': { bgcolor: '#1565c0' },
               '&:disabled': { bgcolor: '#ccc' },
             }}
            >
              <svg width={18} height={18} fill="white" viewBox="0 0 24 24">
                <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
              </svg>
            </Button>
          </Box>
        </Paper>

        <KnowledgeBasePanel
          open={kb.open}
          loading={kb.loading}
          error={kb.error}
          data={kb.data}
          onClose={kb.closeDrawer}
          onUpload={handleUpload}
        />

         <Snackbar open={!!error} autoHideDuration={5000} onClose={clearErrorAll}>
           <Alert severity="error" onClose={clearErrorAll}>
             {error}
           </Alert>
         </Snackbar>
      </Box>
    );
}
